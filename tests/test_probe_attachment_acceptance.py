"""PROBE-78: testes offline do probe de aceitação (scripts/, sem rede)."""

import asyncio
import base64
import importlib.util
import inspect
import json
import math
import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse.client import MuseClient, MuseError  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "probe_attachment_acceptance",
    Path(__file__).resolve().parents[1] / "scripts"
    / "probe_attachment_acceptance.py")
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def test_classify_todos_os_ramos():
    marker = "PROBE-abc123"
    assert probe.classify(MuseError("chat.stream: 400", status=400,
                                    kind="chat_stream"),
                          [], "", None, marker)[0] == "REJECTED_HTTP"
    assert probe.classify(MuseError("x", status=401, kind="chat_stream"),
                          [], "", None, marker)[0] == "AUTH"
    assert probe.classify(
        None, ["delta.text_append", "delta.message_done"],
        "aqui: " + marker, "completed", marker)[0] == "ACCEPTED_INGESTED"
    assert probe.classify(
        None, ["delta.text_append", "delta.message_done"],
        "nao vejo arquivo nenhum", "completed", marker)[0] == \
        "ACCEPTED_IGNORED"
    assert probe.classify(
        None, ["delta.message_done"], "", "failed", marker)[0] == \
        "REJECTED_EVENT"
    assert probe.classify(
        None, ["delta.error"], "", None, marker)[0] == "REJECTED_EVENT"
    assert probe.classify(
        None, ["client.invoke"], "", None, marker)[0] == "INCONCLUSIVE_TOOL"
    assert probe.classify(None, [], "", None, marker)[0] == "TIMEOUT"


def test_build_items_shape_whitelist_sem_path():
    m = "PROBE-deadbeef1234"
    for scen in ("txt", "pdf", "docx", "xlsx", "pptx", "md", "csv",
                 "json", "unsupported", "malformed", "image", "png2"):
        item = probe.build_item(scen, m)
        assert set(item) == {"type", "mime_type", "data_base64", "filename"}
        assert "path" not in item and "file_ref" not in item["type"]
    assert probe.build_item("file_ref", m) is None
    pdf = base64.b64decode(probe.build_item("pdf", m)["data_base64"])
    assert pdf.startswith(b"%PDF-1.4") and m.encode() in pdf
    assert b"startxref" in pdf and b"%%EOF" in pdf
    zip_bytes = base64.b64decode(
        probe.build_item("unsupported", m)["data_base64"])
    assert zip_bytes.startswith(b"PK\x03\x04") and m.encode() in zip_bytes
    png = base64.b64decode(probe.build_item("image", m)["data_base64"])
    assert png.startswith(b"\x89PNG\r\n\x1a\n")


def test_sanitize_excerpt_redige_b64_e_corta():
    blob = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR"
    out = probe._sanitize_excerpt(f"erro com {blob} no meio")
    assert blob not in out and "<redacted-b64>" in out
    # truncamento é POS-redação (nunca vaza cauda de base64)
    assert len(probe._sanitize_excerpt("!" * 500)) == 200
    assert len(probe._sanitize_excerpt("x" * 500)) == \
        len("<redacted-b64>")


class _FakeClient:
    def __init__(self, events=(), error=None):
        self.events = list(events)
        self.error = error
        self.chats = []

    async def open_session(self):
        return "sid-fake-12345678"

    async def chat(self, sid, prompt, items=None, timeout=None,
                   idle_timeout=None, _retries=2):
        self.chats.append({"sid": sid, "prompt": prompt, "items": items,
                           "_retries": _retries})
        if self.error is not None:
            raise self.error
        for ev in self.events:
            yield ev


def _ev(name, payload):
    return {"type": "event", "event": name, "payload": payload}


def test_run_scenario_ingested_e_sem_vazamento():
    marker = probe.new_marker()
    client = _FakeClient([
        _ev("delta.text_append", {"text": "token: " + marker}),
        _ev("delta.message_done", {"status": "completed"}),
    ])
    rec = asyncio.run(probe.run_scenario(client, "txt", marker, 10, 5))
    assert rec["classification"] == "ACCEPTED_INGESTED"
    assert rec["marker_found"] is True and rec["message_done_status"] == \
        "completed"
    assert rec["session_id"] == "sid-fake"
    # probe manda _retries=0: rejeição do item não pode se mascarar
    assert client.chats[0]["_retries"] == 0
    # item vaio schema whitelist e o marcador só dentro do arquivo
    sent = client.chats[0]["items"][0]
    assert set(sent) == {"type", "mime_type", "data_base64", "filename"}
    prompt = client.chats[0]["prompt"]
    assert "PROBE-" in prompt and marker not in prompt
    # registro NÃO carrega marcador/base64/cookie
    flat = json.dumps(rec, ensure_ascii=False)
    assert marker not in flat and "data_base64" not in flat
    # P09: contadores de transporte presentes no registro; fake sem
    # _send => nenhum POST contado, retries inconclusivo (None)
    assert rec["chat_stream_posts"] == 0
    assert rec["transport_retries"] is None


def test_p09_contador_chat_stream_posts_com_send():
    # wrapper do probe conta POST /chat/stream do client real (cada
    # reconnect reenvia o POST); fake com _send de assinatura real
    class FakeComSend(_FakeClient):
        def __init__(self, events):
            super().__init__(events)
            self.sends = 0

        async def _send(self, method, path, body=b""):
            self.sends += 1
            return 200

        async def chat(self, sid, prompt, items=None, timeout=None,
                       idle_timeout=None, _retries=2):
            self.chats.append({"items": items})
            # 2 posts = 1 reconnect de transporte (antes de qualquer
            # emissao, sem eventos reemitidos aqui — unidade do CONTADOR)
            await self._send("POST", "/chat/stream", b"x")
            await self._send("POST", "/chat/stream", b"x")
            for ev in self.events:
                yield ev

    marker = probe.new_marker()
    client = FakeComSend([
        _ev("delta.text_append", {"text": "token: " + marker}),
        _ev("delta.message_done", {"status": "completed"}),
    ])
    rec = asyncio.run(probe.run_scenario(client, "txt", marker, 10, 5))
    assert client.sends == 2  # _send original restaurado e contado
    assert rec["chat_stream_posts"] == 2
    assert rec["transport_retries"] == 1


def test_run_scenario_rejeicao_http_e_not_tested():
    client = _FakeClient(error=MuseError("chat.stream: 400 'bad item'",
                                         status=400, kind="chat_stream"))
    rec = asyncio.run(probe.run_scenario(client, "pdf", probe.new_marker(),
                                         10, 5))
    assert rec["classification"] == "REJECTED_HTTP"
    assert rec["http_status"] == 400
    assert rec["marker_found"] is False and rec["session_id"] == "sid-fake"
    rec2 = asyncio.run(probe.run_scenario(client, "file_ref",
                                          probe.new_marker(), 10, 5))
    assert rec2["classification"] == "NOT_TESTED"
    assert rec2["size_bytes"] == 0 and rec2["session_id"] is None


def test_chat_retries_default_preserva_producao():
    # _retries é interno: default TEM que ser 2 (comportamento idêntico
    # ao literal anterior) — probe é quem passa 0
    sig = inspect.signature(MuseClient.chat)
    assert sig.parameters["_retries"].default == 2
    assert sig.parameters["_retries"].kind == \
        inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_malformed_envia_controle_negativo():
    client = _FakeClient(error=MuseError("bad base64", status=400,
                                         kind="chat_stream"))
    rec = asyncio.run(probe.run_scenario(client, "malformed",
                                         probe.new_marker(), 10, 5))
    assert rec["classification"] == "REJECTED_HTTP"
    assert rec["size_bytes"] is None
    assert len(client.chats) == 1
    assert client.chats[0]["items"][0]["data_base64"] == "!!!not-base64!!!"


@pytest.mark.parametrize("events,status,expected", [
    (["delta.error", "delta.message_done"], "completed", "REJECTED_EVENT"),
    (["delta.message_done"], "failed", "REJECTED_EVENT"),
    (["client.invoke", "delta.message_done"], "completed", "INCONCLUSIVE_TOOL"),
    (["delta.message_done"], None, "INCONCLUSIVE"),
])
def test_classificacao_nao_promete_sucesso_com_erro(events, status, expected):
    assert probe.classify(None, events, "PROBE-test", status,
                          "PROBE-test")[0] == expected
    assert probe.classify(MuseError("network"), [], "", None,
                          "PROBE-test")[0] == "NETWORK"


def test_setup_falha_e_timeout_viram_registro():
    class Broken(_FakeClient):
        async def open_session(self):
            raise MuseError("auth_token=segredo", status=401, kind="open_session")
    rec = asyncio.run(probe.run_scenario(Broken(), "txt", probe.new_marker(), 1, 1))
    assert rec["classification"] == "AUTH" and rec["session_id"] is None
    assert "segredo" not in json.dumps(rec)

    class Slow(_FakeClient):
        async def open_session(self):
            await asyncio.Event().wait()
    rec = asyncio.run(probe.run_scenario(Slow(), "txt", probe.new_marker(), .01, 1))
    assert rec["classification"] == "TIMEOUT"


def test_pdf_xref_offsets():
    pdf = probe._minimal_pdf("PROBE-test")
    xref = int(pdf.split(b"startxref\n")[1].splitlines()[0])
    rows = pdf[xref:].splitlines()
    assert rows[0] == b"xref"
    for i, row in enumerate(rows[3:8], 1):
        offset = int(row.split()[0])
        assert pdf[offset:].startswith(f"{i} 0 obj\n".encode())


def test_chat_retries_zero_envio_unico_http():
    async def run():
        client = MuseClient("dummy")
        sent = []
        holder = {}
        register = client._register

        def spy(pred):
            holder["waiter"] = register(pred)
            return holder["waiter"]

        async def noop(*args, **kwargs):
            pass

        async def send(method, path, body):
            sent.append(path)
            holder["waiter"].queue.put_nowait(types.SimpleNamespace(
                stream_id=7, kind="response", status=400, body=b"bad item"))
            return 7

        client._register = spy
        client._connect_restored = noop
        client.subscribe = noop
        client._send = send
        client._cancel_chat = noop
        with pytest.raises(MuseError) as exc:
            async for _ in client.chat("probe-sid", "test", _retries=0):
                pass
        assert exc.value.status == 400
        assert sent == ["/chat/stream"]
        await asyncio.sleep(0)  # drena cancel task local, sem rede
    asyncio.run(run())


def _args(**overrides):
    values = dict(cookies="dummy", only="txt", repeat=1, timeout=1,
                  idle_timeout=1, json_out=None)
    values.update(overrides)
    return types.SimpleNamespace(**values)


def test_main_async_json_limpo_e_file_ref_offline(monkeypatch, capsys):
    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__([_ev("delta.message_done", {"status": "completed"})])

        async def open_session(self):
            print("auth_token=segredo-curto")
            return await super().open_session()

        async def close(self):
            print("cookie=segredo")

    monkeypatch.setattr(probe, "MuseClient", Fake)
    assert asyncio.run(probe.main_async(_args())) == 0
    output = capsys.readouterr()
    assert "segredo" not in output.out + output.err
    assert json.loads(output.out)["classification"] == "ACCEPTED_IGNORED"
    assert asyncio.run(probe.main_async(_args(only="file_ref"))) == 0
    assert json.loads(capsys.readouterr().out)["classification"] == "NOT_TESTED"


def test_main_captura_contexto_sem_token(monkeypatch, capsys):
    async def broken(args):
        try:
            raise RuntimeError("auth_token=segredo-curto")
        except RuntimeError:
            raise ValueError("cookie=segredo-curto")
    monkeypatch.setattr(probe, "main_async", broken)
    monkeypatch.setattr(sys, "argv", ["probe"])
    assert probe.main() == 2
    output = capsys.readouterr()
    assert "ValueError" in output.err
    assert "segredo" not in output.out + output.err
    assert "Traceback" not in output.err


def test_json_out_nao_sobrescreve_cookie_ou_existente(tmp_path):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("sessao", encoding="utf8")
    assert asyncio.run(probe.main_async(_args(
        cookies=str(cookie), json_out=str(cookie)))) == 2
    assert cookie.read_text() == "sessao"
    with pytest.raises(FileExistsError):
        asyncio.run(probe.main_async(_args(json_out=str(cookie))))


# --- TEST-04: regressões do probe -------------------------------------------

def test_queda_apos_texto_parcial_preserva_marker_sem_sucesso():
    marker = probe.new_marker()
    # RETRY-01: reset pós-emissão fecha o turno com o parcial — o stream
    # termina limpo, sem delta.message_done e sem exceção
    client = _FakeClient([
        _ev("delta.text_append", {"text": "token: " + marker}),
    ])
    rec = asyncio.run(probe.run_scenario(client, "txt", marker, 10, 5))
    assert rec["marker_found"] is True
    assert rec["classification"] == "INCONCLUSIVE_PARTIAL"
    assert rec["classification"] not in ("ACCEPTED_INGESTED",
                                          "ACCEPTED_IGNORED")
    assert rec["message_done_status"] is None
    # parcial sem marcador também não vira conclusão
    assert probe.classify(None, ["delta.text_append"], "parci", None,
                          marker)[0] == "INCONCLUSIVE_PARTIAL"

    # queda levantando exceção depois do delta: marker fica, sucesso não
    class CaiDepoisDoDelta(_FakeClient):
        async def chat(self, sid, prompt, items=None, timeout=None,
                       idle_timeout=None, _retries=2):
            yield _ev("delta.text_append", {"text": marker})
            raise MuseError("chat: falhou apos reconexoes")
    rec = asyncio.run(probe.run_scenario(CaiDepoisDoDelta(), "txt", marker,
                                         10, 5))
    assert rec["marker_found"] is True
    assert rec["classification"] == "NETWORK"


def test_json_out_hardlink_do_cookie_nao_altera_bytes(
        tmp_path, monkeypatch):
    def explode(cookies):
        raise AssertionError("client nao deveria ser criado")
    monkeypatch.setattr(probe, "MuseClient", explode)
    cookie = tmp_path / "cookies.txt"
    original = b"sessao=valor-original\n"
    cookie.write_bytes(original)

    hardlink = tmp_path / "saida-hardlink.jsonl"
    try:
        os.link(cookie, hardlink)
    except (OSError, NotImplementedError):
        pytest.skip("sem suporte a hardlink neste FS (FAT/rede)")
    assert asyncio.run(probe.main_async(_args(
        cookies=str(cookie), json_out=str(hardlink)))) == 2
    assert cookie.read_bytes() == original
    assert hardlink.read_bytes() == original


def test_json_out_symlink_do_cookie_nao_altera_bytes(tmp_path, monkeypatch):
    def explode(cookies):
        raise AssertionError("client nao deveria ser criado")
    monkeypatch.setattr(probe, "MuseClient", explode)
    cookie = tmp_path / "cookies.txt"
    original = b"sessao=valor-original\n"
    cookie.write_bytes(original)
    symlink = tmp_path / "saida-symlink.jsonl"
    try:
        os.symlink(cookie, symlink)
    except (OSError, NotImplementedError):
        pytest.skip("sem permissao para symlink neste ambiente")
    assert asyncio.run(probe.main_async(_args(
        cookies=str(cookie), json_out=str(symlink)))) == 2
    assert cookie.read_bytes() == original


@pytest.mark.parametrize("overrides", [
    {"timeout": math.nan}, {"timeout": math.inf}, {"timeout": -math.inf},
    {"timeout": 0}, {"timeout": -1}, {"timeout": 601},
    {"idle_timeout": math.nan}, {"idle_timeout": math.inf},
    {"idle_timeout": 0}, {"idle_timeout": -0.5}, {"idle_timeout": 10**9},
    {"repeat": 0}, {"repeat": -1}, {"repeat": 6}, {"repeat": 2.5},
    {"repeat": math.nan}, {"only": "bogus"}, {"only": ""}, {"only": None},
])
def test_args_invalidos_rejeitados_sem_chamar_client(overrides, monkeypatch,
                                                      capsys):
    def explode(cookies):
        raise AssertionError("client nao deveria ser criado")
    monkeypatch.setattr(probe, "MuseClient", explode)
    assert asyncio.run(probe.main_async(_args(**overrides))) == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "Traceback" not in output.err
    output.err.encode("ascii")  # erro claro e ASCII


@pytest.mark.parametrize("argv", [
    ["probe", "--timeout", "nan"], ["probe", "--timeout", "inf"],
    ["probe", "--idle-timeout", "0"], ["probe", "--timeout", "-1"],
    ["probe", "--repeat", "0"], ["probe", "--repeat", "6"],
    ["probe", "--repeat", "-2"],
])
def test_cli_args_invalidos_exit_sem_traceback(argv, monkeypatch, capsys):
    async def explode(args):
        raise AssertionError("main_async nao deveria rodar")
    monkeypatch.setattr(probe, "main_async", explode)
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:
        probe.main()
    assert exc.value.code != 0
    output = capsys.readouterr()
    assert "Traceback" not in output.out + output.err
    (output.out + output.err).encode("ascii")


def test_falha_no_fechamento_do_client_saida_limpa(monkeypatch, capsys):
    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__([
                _ev("delta.message_done", {"status": "completed"})])

        async def close(self):
            print("cookie=segredo-fechamento")
            raise RuntimeError("auth_token=segredo-fechamento")
    monkeypatch.setattr(probe, "MuseClient", Fake)
    assert asyncio.run(probe.main_async(_args())) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["classification"] == "ACCEPTED_IGNORED"
    assert "segredo" not in output.out + output.err
    assert "Traceback" not in output.out + output.err
    assert "RuntimeError" in output.err  # só o tipo, sem mensagem bruta


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_http_transitorio_status_separado_sem_concluir_suporte(status):
    marker = probe.new_marker()
    erro = MuseError(f"chat.stream: {status}", status=status,
                     kind="chat_stream")
    cls, extras = probe.classify(erro, [], "", None, marker)
    assert cls == "INCONCLUSIVE_HTTP"
    assert extras == {"http_status": status}
    client = _FakeClient(error=erro)
    rec = asyncio.run(probe.run_scenario(client, "txt", marker, 10, 5))
    assert rec["classification"] == "INCONCLUSIVE_HTTP"
    assert rec["http_status"] == status  # status observado, campo próprio
    assert rec["marker_found"] is False
    # 4xx de item continua sendo rejeição, não transitório
    assert probe.classify(MuseError("x", status=400, kind="chat_stream"),
                          [], "", None, marker)[0] == "REJECTED_HTTP"


def test_args_fronteira_valida_passa():
    assert probe._erro_de_args(_args(
        timeout=600, idle_timeout=600, repeat=5, only="all")) is None
    for only in probe._SCENARIOS:
        assert probe._erro_de_args(_args(only=only)) is None
    # TEST-03: cenários novos aceitos no --only, desconhecido segue fora
    for only in ("docx", "xlsx", "pptx", "md", "csv", "json", "png2"):
        assert only in probe._SCENARIOS
        assert probe._erro_de_args(_args(only=only)) is None
    assert probe._erro_de_args(_args(only="jpeg")) is not None


def test_malformed_500_rejeicao_esperada_nao_aborta(monkeypatch, capsys):
    marker = probe.new_marker()
    erro500 = MuseError("chat.stream: 500", status=500, kind="chat_stream")
    # classify ciente do cenário: 5xx só é rejeição esperada no malformed;
    # 429 continua inconclusivo até nele
    assert probe.classify(erro500, [], "", None, marker,
                          scenario="malformed") == (
        "REJECTED_HTTP", {"http_status": 500})
    assert probe.classify(erro500, [], "", None, marker,
                          scenario="txt")[0] == "INCONCLUSIVE_HTTP"
    assert probe.classify(
        MuseError("x", status=429, kind="chat_stream"), [], "", None,
        marker, scenario="malformed")[0] == "INCONCLUSIVE_HTTP"

    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__()

        async def chat(self, sid, prompt, items=None, timeout=None,
                       idle_timeout=None, _retries=2):
            self.chats.append({"items": items})
            if items[0]["filename"] == "probe_bad.pdf":
                raise MuseError("chat.stream: 500", status=500,
                                kind="chat_stream")
            yield _ev("delta.message_done", {"status": "completed"})

        async def close(self):
            pass
    monkeypatch.setattr(probe, "MuseClient", Fake)
    assert asyncio.run(probe.main_async(_args(only="all"))) == 0
    recs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["scenario"] for r in recs] == list(probe._SCENARIOS)
    by_name = {r["scenario"]: r for r in recs}
    assert by_name["malformed"]["classification"] == "REJECTED_HTTP"
    assert by_name["malformed"]["http_status"] == 500
    # cenários seguintes ao malformed rodaram
    assert by_name["image"]["classification"] == "ACCEPTED_IGNORED"
    assert by_name["file_ref"]["classification"] == "NOT_TESTED"


def test_500_fora_do_malformed_inconclusivo_e_aborta(monkeypatch, capsys):
    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__(error=MuseError(
                "chat.stream: 500", status=500, kind="chat_stream"))

        async def close(self):
            pass
    monkeypatch.setattr(probe, "MuseClient", Fake)
    assert asyncio.run(probe.main_async(_args(only="all"))) == 2
    recs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(recs) == 1  # abortou no primeiro cenário (txt)
    assert recs[0]["scenario"] == "txt"
    assert recs[0]["classification"] == "INCONCLUSIVE_HTTP"
    assert recs[0]["http_status"] == 500


def test_falha_no_close_do_json_out_exit_2(tmp_path, monkeypatch, capsys):
    import builtins
    real_open = builtins.open
    out_path = tmp_path / "saida.jsonl"

    class HostileClose:
        def __init__(self, fh):
            self._fh = fh

        def write(self, data):
            return self._fh.write(data)

        def flush(self):
            return self._fh.flush()

        def close(self):
            self._fh.close()
            raise OSError("close hostil segredo")

    def fake_open(path, *a, **kw):
        fh = real_open(path, *a, **kw)
        return HostileClose(fh) if str(path) == str(out_path) else fh

    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__([
                _ev("delta.message_done", {"status": "completed"})])

        async def close(self):
            pass
    monkeypatch.setattr(probe, "MuseClient", Fake)
    monkeypatch.setattr(builtins, "open", fake_open)
    assert asyncio.run(probe.main_async(
        _args(json_out=str(out_path)))) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)["classification"] == "ACCEPTED_IGNORED"
    assert "OSError" in output.err
    assert "segredo" not in output.out + output.err
    assert "Traceback" not in output.err


# ---------- semantica INCONCLUSIVE: parada vs continuacao (TEST-04) ----------
# INCONCLUSIVE_HTTP aborta: coberto por
# test_500_fora_do_malformed_inconclusivo_e_aborta. Abaixo, PARTIAL
# aborta e TOOL/INCONCLUSIVE puros continuam com exit 2.

def _fake_primeiro_cenario(monkeypatch, eventos_primeiro):
    class Fake(_FakeClient):
        def __init__(self, cookies):
            super().__init__()
            self.n = 0

        async def chat(self, sid, prompt, items=None, timeout=None,
                       idle_timeout=None, _retries=2):
            self.n += 1
            self.chats.append({"items": items})
            eventos = eventos_primeiro if self.n == 1 else [
                _ev("delta.message_done", {"status": "completed"})]
            for ev in eventos:
                yield ev

        async def close(self):
            pass
    monkeypatch.setattr(probe, "MuseClient", Fake)


def test_inconclusive_partial_aborta_cenarios_seguintes(monkeypatch, capsys):
    _fake_primeiro_cenario(monkeypatch, [
        _ev("delta.text_append", {"text": "parcial sem done"})])
    assert asyncio.run(probe.main_async(_args(only="all"))) == 2
    recs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(recs) == 1  # abortou no primeiro cenario (txt)
    assert recs[0]["scenario"] == "txt"
    assert recs[0]["classification"] == "INCONCLUSIVE_PARTIAL"


@pytest.mark.parametrize("eventos_primeiro,esperado", [
    ([_ev("client.invoke", {}),
      _ev("delta.message_done", {"status": "completed"})],
     "INCONCLUSIVE_TOOL"),
    ([_ev("delta.message_done", {"status": None})], "INCONCLUSIVE"),
])
def test_inconclusive_isolado_continua_mas_exit_2(
        monkeypatch, capsys, eventos_primeiro, esperado):
    _fake_primeiro_cenario(monkeypatch, eventos_primeiro)
    # cenarios seguintes rodam (sessao nova por cenario), mas a rodada
    # nao e conclusiva: exit 2, nao 0
    assert asyncio.run(probe.main_async(_args(only="all"))) == 2
    recs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["scenario"] for r in recs] == list(probe._SCENARIOS)
    assert recs[0]["classification"] == esperado
    assert recs[1]["classification"] == "ACCEPTED_IGNORED"
