"""Regressoes da vistoria (itens 8-13, 16-18 e SSRF). Sem rede real."""

import asyncio
import base64
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from muse import bridge, metrics, presence, responses_bridge as rb  # noqa: E402
from muse.bridge import (  # noqa: E402
    _remote_item, commands_from_tools, flatten,
    openai_messages_to_norm, openai_schema_to_command, parse_tool_calls)
from muse.presence import (  # noqa: E402
    PresenceDenied, dispatch_invokes, zip_list_capped)
from muse.response_store import ResponseStore  # noqa: E402


def _png_part(nbytes=108):
    raw = b"\x89PNG\r\n\x1a\n" + b"x" * (nbytes - 8)
    url = "data:image/png;base64," + base64.b64encode(raw).decode()
    return {"type": "image_url", "image_url": {"url": url}}


class _FakeExecutor:
    def execute(self, command, params):
        return {"ok": True, "command": command}


# MEDIO 8
def test_dispatch_fila_cheia_rejeita_excedente(monkeypatch):
    monkeypatch.setenv("MUSE_INVOKE_QUEUE_MAX", "5")
    results = []

    class Client:
        async def client_invokes(self):
            for i in range(12):
                yield {"invoke_id": f"inv{i}", "command_id": "stat",
                       "params_json": '{"path": "x"}'}

        async def invoke_result(self, invoke_id, result):
            results.append((invoke_id, result))

    asyncio.run(dispatch_invokes(Client(), _FakeExecutor()))
    ok = [r for _i, r in results if r.get("ok")]
    rejeitados = [r for _i, r in results if not r.get("ok")]
    assert len(ok) == 5 and len(rejeitados) == 7
    assert all("fila" in r["error"] for r in rejeitados)


def test_dispatch_excecao_do_gerador_cancela_tasks():
    estado = {"started": False, "cancelled": False}

    class Client:
        async def client_invokes(self):
            yield {"invoke_id": "inv1", "command_id": "stat",
                   "params_json": '{"path": "x"}'}
            await asyncio.sleep(0.05)
            raise RuntimeError("gerador caiu")

        async def invoke_result(self, invoke_id, result):
            estado["started"] = True
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                estado["cancelled"] = True
                raise

    async def run():
        with pytest.raises(RuntimeError, match="gerador caiu"):
            await asyncio.wait_for(
                dispatch_invokes(Client(), _FakeExecutor()), timeout=2)

    asyncio.run(run())
    assert estado == {"started": True, "cancelled": True}

# MEDIO 9
def test_zip_infos_para_no_cap_sem_materializar_tudo():
    consumidos = []

    class Info:
        file_size = 10
        compress_size = 10

    class FakeZip:
        def infolist(self):
            for _ in range(100):
                consumidos.append(1)
                yield Info()

    with pytest.raises(PresenceDenied, match="membros demais"):
        presence._zip_infos(FakeZip(), max_members=3)
    assert len(consumidos) <= 4


def test_zip_acima_do_cap_de_membros_rejeitado(tmp_path):
    z = tmp_path / "muitos.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for i in range(presence.MAX_ZIP_MEMBERS + 1):
            zf.writestr(f"f{i}.txt", "x")
    with pytest.raises(PresenceDenied):
        zip_list_capped(z)


# MEDIO 10
def test_anexos_param_em_20_sem_decodificar_resto():
    content = [_png_part() for _ in range(25)]
    content.append({"type": "text", "text": "fim"})
    norm = openai_messages_to_norm([{"role": "user", "content": content}])
    assert len(norm[0]["attachments"]) == 20
    assert "attachment limit" in norm[0]["text"]
    assert "fim" in norm[0]["text"]


def test_anexos_teto_agregado_descarta_com_aviso(monkeypatch):
    monkeypatch.setenv("MUSE_ATTACH_TOTAL_MAX", "150")
    norm = openai_messages_to_norm([{"role": "user", "content": [
        _png_part(108), _png_part(108)]}])
    assert len(norm[0]["attachments"]) == 1
    assert "unavailable" in norm[0]["text"]


# MEDIO 11
def test_toolcall_citado_no_meio_do_texto_nao_vira_call():
    texto = ('O formato e assim: TOOLCALL: {"name": "read", '
             '"arguments": {}} - entendeu?')
    assert parse_tool_calls(texto) is None


def test_toolcall_real_continua_virando_call():
    assert parse_tool_calls(
        'TOOLCALL: {"name": "read", "arguments": {"path": "a"}}'
    ) == [{"name": "read", "arguments": {"path": "a"}}]
    assert parse_tool_calls(
        'vou ler\nTOOLCALL: [{"name": "read", "arguments": {}}, '
        '{"name": "stat", "arguments": {}}]'
    ) == [{"name": "read", "arguments": {}},
          {"name": "stat", "arguments": {}}]


def test_toolcall_muitas_chaves_nao_trava_nem_crasha():
    assert parse_tool_calls("TOOLCALL: " + "{" * 10000) is None
    assert parse_tool_calls("TOOLCALL: " + "[{" * 5000) is None

# MEDIO 12
def test_responses_type_lista_nao_da_500(tmp_path):
    store = ResponseStore(tmp_path / "s.db")
    old = rb._set_store(store)
    try:
        chat = rb.responses_request_to_openai({"input": [
            {"type": ["message"], "role": "user", "content": "x"},
            {"type": "message", "role": "user", "content": "oi"}]})
    finally:
        rb._set_store(old)
        store.close()
    assert chat["messages"] == [{"role": "user", "content": "oi"}]


def test_prev_id_history_user_reenviado_nao_duplica(tmp_path):
    store = ResponseStore(tmp_path / "s.db")
    old = rb._set_store(store)
    try:
        rb.remember_response("resp_1", [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "primeira"},
            {"role": "assistant", "content": "resposta"},
            {"role": "tool", "tool_call_id": "c1", "content": "saida"}])
        chat = rb.responses_request_to_openai({
            "previous_response_id": "resp_1",
            "input": [
                {"type": "message", "role": "user",
                 "content": "primeira"},
                {"type": "function_call_output", "call_id": "c1",
                 "output": "saida"},
                {"type": "message", "role": "user",
                 "content": "segunda"}]})
    finally:
        rb._set_store(old)
        store.close()
    contents = [m.get("content") for m in chat["messages"]]
    assert contents.count("primeira") == 1
    assert contents.count("saida") == 1
    assert contents[-1] == "segunda"
    assert len(chat["messages"]) == 5


# MEDIO 13
def test_store_connect_falhando_duas_vezes_nao_levanta(tmp_path,
                                                       monkeypatch):
    def boom(self):
        raise sqlite3.DatabaseError("file is not a database")
    monkeypatch.setattr(ResponseStore, "_connect", boom)
    store = ResponseStore(tmp_path / "s.db")
    assert store._conn is None
    assert store.put("r1", [{"role": "user", "content": "oi"}]) is False
    assert store.get("r1") is None


def test_store_schema_incompativel_recria_no_put(tmp_path):
    path = tmp_path / "s.db"
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE responses (seq INTEGER PRIMARY KEY "
                 "AUTOINCREMENT, response_id TEXT NOT NULL UNIQUE, "
                 "ts REAL NOT NULL, size INTEGER NOT NULL)")
    conn.execute("CREATE INDEX idx_responses_ts ON responses(ts)")
    conn.commit()
    conn.close()
    store = ResponseStore(path)
    try:
        assert store.put("r1", [{"role": "user", "content": "oi"}])
        assert store.get("r1") == [{"role": "user", "content": "oi"}]
    finally:
        store.close()


def test_store_db_corrompido_recria_e_funciona(tmp_path):
    path = tmp_path / "s.db"
    path.write_bytes(b"isto nao e sqlite" * 100)
    store = ResponseStore(path)
    try:
        assert store.put("r1", [{"role": "user", "content": "oi"}])
        assert store.get("r1") == [{"role": "user", "content": "oi"}]
    finally:
        store.close()

# MENOR 16
@pytest.mark.parametrize("valor", ["abc", "inf", "-5", "0", "nan"])
def test_watchdog_env_invalida_usa_default(valor, monkeypatch):
    monkeypatch.setenv("MUSE_WATCHDOG_S", valor)
    intervalos = []

    async def fake_sleep(segundos):
        intervalos.append(segundos)
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    async def probe():
        return True

    async def run():
        with pytest.raises(asyncio.CancelledError):
            await metrics.watchdog_loop(probe, None)

    asyncio.run(run())
    assert intervalos == [120.0]


# MENOR 17
def test_schema_number_permanece_float():
    cmd = openai_schema_to_command({
        "name": "f", "description": "d",
        "parameters": {"type": "object", "properties": {
            "preco": {"type": "number", "description": "valor"}},
            "required": ["preco"]}})
    assert cmd["required"]["preco"]["type"] == 3
    assert "- preco (number, required)" in cmd["description"]


def test_schema_required_string_vira_um_nome():
    cmd = openai_schema_to_command({
        "name": "f", "description": "d",
        "parameters": {"type": "object", "properties": {
            "x": {"type": "string"}, "y": {"type": "string"}},
            "required": "x"}})
    assert list(cmd["required"]) == ["x"]
    assert list(cmd["optional"]) == ["y"]


def test_commands_colisao_primeira_vence_com_warning(capsys):
    cmds = commands_from_tools([
        {"name": "a/b", "description": "primeira", "parameters": {}},
        {"name": "a b", "description": "segunda", "parameters": {}}])
    assert list(cmds) == ["a_b"]
    assert cmds["a_b"]["description"] == "primeira"
    assert "colisao" in capsys.readouterr().out


# MENOR 18
def test_flatten_system_gigante_respeita_teto_total():
    out = flatten([{"role": "system", "text": "S" * 100000},
                   {"role": "user", "text": "pergunta recente"}],
                  max_chars=1000)
    assert len(out) <= 1000
    assert out.startswith("[system instructions]")
    assert "pergunta recente" in out


def test_flatten_developer_vira_system():
    out = flatten([{"role": "developer", "text": "regra do dev"},
                   {"role": "user", "text": "oi"}])
    assert "[system instructions]" in out and "regra do dev" in out


def test_flatten_truncado_nao_sobra_so_instrucao_final():
    out = flatten([{"role": "user", "text": "x" * 5000}], max_chars=200)
    assert len(out) <= 200 and "x" in out


# SSRF
def test_remote_item_rejeita_ip_privado_e_loopback(monkeypatch):
    monkeypatch.delenv("MUSE_ALLOW_PRIVATE_MEDIA", raising=False)
    assert _remote_item("image", "http://127.0.0.1/x.png") is None
    assert _remote_item("image", "http://192.168.1.10/x.png") is None
    assert _remote_item("image", "http://[::1]/x.png") is None
    assert _remote_item("image", "http://localhost/x.png") is None
    assert _remote_item("image", "https://8.8.8.8/x.png") is not None


def test_remote_item_opt_in_permite_privado(monkeypatch):
    monkeypatch.setenv("MUSE_ALLOW_PRIVATE_MEDIA", "1")
    assert _remote_item("image", "http://127.0.0.1/x.png") is not None


def test_remote_item_hostname_resolvendo_privado_rejeita(monkeypatch):
    monkeypatch.delenv("MUSE_ALLOW_PRIVATE_MEDIA", raising=False)
    monkeypatch.setattr(bridge.socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 443))])
    assert _remote_item("image", "https://interno.exemplo/x.png") is None
    monkeypatch.setattr(bridge.socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("8.8.4.4", 443))])
    assert _remote_item("image", "https://publico.exemplo/x.png") is not None
