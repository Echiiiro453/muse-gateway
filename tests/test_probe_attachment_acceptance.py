"""PROBE-78: testes offline do probe de aceitação (scripts/, sem rede)."""

import asyncio
import base64
import importlib.util
import inspect
import json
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
    for scen in ("txt", "pdf", "unsupported", "malformed", "image"):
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
