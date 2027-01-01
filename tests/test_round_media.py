"""Round-level: supressao de nudge/rescue em turno de media (muse A1/M2).

Harness com pool/entry/client FAKES e client.chat() programavel por
chamada (script de listas de eventos). Conta os prompts enviados ao
client pra provar que TURN_NUDGE/TOOL_NUDGE/retry nunca e enviado no
cenario errado — e exatamente quando deve (force_call).

Cobre o que muse pediu na validacao de 04c5595: os dois loops de round
eram o unico caminho de A1 sem teste; aqui e o loop do TURNO NOVO (o de
continuacao segue o mesmo padrao e compartilha as guardas).
"""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402


SID = "sid-roundtest123"


class FakeReq:
    async def is_disconnected(self):
        return False


class FakeEntry:
    def __init__(self, client):
        self.client = client
        self.pending_invoke_ids = set()


class FakePool:
    def __init__(self, client):
        self._entry = FakeEntry(client)

    def acquire(self, key, drop_on_session_error=False):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return pool._entry

            async def __aexit__(self, *a):
                return False

        return _Ctx()


class FakeClient:
    """chat() consome uma entrada do script por chamada; registra prompts."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    async def open_session(self):
        return SID

    async def chat(self, session_id, prompt, items=None):
        self.calls.append((prompt, session_id))
        evs = self.script.pop(0) if self.script else []
        for ev in evs:
            yield ev


def _ta(text, mid="m1"):
    return {"type": "event", "event": "delta.text_append",
            "payload": {"session_id": SID, "text": text,
                        "message_id": mid}}


def _done(status="completed"):
    return {"type": "event", "event": "delta.message_done",
            "payload": {"session_id": SID, "status": status}}


def _marker():
    return {"type": "event", "event": "media.commentary",
            "payload": {"session_id": SID}}


def _pres(url="https://v/x.webp"):
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "image", "data": {"images": [{
                "label": "img", "variants": {"original": url}}]}}}


_TOOLS = [{"type": "function", "function": {
    "name": "get_weather", "description": "clima",
    "parameters": {"type": "object", "properties": {
        "c": {"type": "string"}}}}}]


def _body(**extra):
    b = {"model": "muse",
         "messages": [{"role": "user", "content": "gere uma imagem"}],
         "tools": _TOOLS}
    b.update(extra)
    return b


async def _drive(request, body):
    result = {}
    out = []
    async for kind, ev in server._run_chat_round_impl(
            request, body, "openai", result):
        out.append((kind, ev))
    return out, result


@pytest.fixture
def round_env(monkeypatch):
    async def _noop_reg(entry, tools):
        return None

    monkeypatch.setattr(server, "ensure_tools_registered", _noop_reg)
    monkeypatch.setattr(server, "_RESCUE", server._RESCUE.copy())
    monkeypatch.setattr(server, "_save_sessions", lambda: None)
    monkeypatch.setitem(server.state, "session", "auto")
    monkeypatch.setitem(server.state, "sessions", {})
    monkeypatch.setitem(server.state, "pending_invokes", {})


def _install(monkeypatch, client):
    monkeypatch.setitem(server.state, "pool", FakePool(client))
    return client


def test_round_media_entregue_sem_nudge(round_env, monkeypatch):
    # muse A1: media entregue (markdown curto < 250) e resposta curta —
    # sem as guardas o TURN_NUDGE dispararia DEPOIS do anexo
    c = _install(monkeypatch, FakeClient(script=[[
        _ta("oi"),
        _marker(),
        _pres(),
        _done("completed"),
    ]]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 1  # turno original apenas
    text = result.get("text") or ""
    assert "https://v/x.webp" in text


def test_round_commentary_sem_done_sem_nudge(round_env, monkeypatch):
    # muse M1: commentary engolido, tail fechou sem done final — geracao
    # pode estar viva; nudge competiria com ela
    c = _install(monkeypatch, FakeClient(script=[[
        _ta("oi"),
        _marker(),
        # generator termina sem done final (tail esgotou)
    ]]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 1
    assert result.get("calls") is None


def test_round_retry_vazio_respeita_commentary(round_env, monkeypatch):
    # muse M1/gemini media 1: resposta vazia + commentary visto NAO cai
    # no retry 1/1 — reenviar o prompt duplicaria a geracao
    c = _install(monkeypatch, FakeClient(script=[[
        _marker(),
        # nada mais: attempt 0 vazio com geracao pendente
    ]]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 1  # sem retry do prompt


def test_round_commentary_com_invoke_sem_nudge(round_env, monkeypatch):
    # muse: turno de ferramenta legitimo — invoke durante o tail e
    # capturado; calls presente ja barra o nudge por si
    c = _install(monkeypatch, FakeClient(script=[[
        _ta("oi"),
        _marker(),
        {"type": "event", "event": "client.invoke",
         "payload": {"invoke_id": "inv-1", "command_id": "GET_WEATHER",
                     "session_id": SID}},
    ]]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 1
    assert result.get("calls") and result["calls"][0]["id"] == "inv-1"
    assert result["calls"][0]["name"] == "get_weather"


def test_round_nudge_normal_dispara_sem_media(round_env, monkeypatch):
    # controle: promessa SEM media -> politica (MUSE_TURN_POLICY=on,
    # padrao) aciona o nudge; resposta curta valida sem promessa hoje
    # entrega direto (caso (c) do guia) e NAO resgata
    c = _install(monkeypatch, FakeClient(script=[
        [_ta("Vou verificar o clima agora."), _done("completed")],
        [_ta("relatorio completo do nudge com conteudo suficiente."),
         _done("completed")],
    ]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 2
    assert c.calls[1][0] == server.TURN_NUDGE


def test_round_nudge_media_barram_tentativa2(round_env, monkeypatch):
    # muse M2 (validacao): nudge dispara (promessa sem media); na
    # tentativa 1 o nudge gera o anexo mas o done vem interrupted —
    # presentation entregue BARRA a tentativa 2 (regerar = duplicar)
    c = _install(monkeypatch, FakeClient(script=[
        [_ta("Vou gerar o grafico agora."), _done("completed")],
        [_pres(), _done("interrupted")],
    ]))
    out, result = asyncio.run(_drive(FakeReq(), _body()))
    assert len(c.calls) == 2  # sem tentativa 2 de nudge
    text = result.get("text") or ""
    assert "https://v/x.webp" in text  # anexo entregue


@pytest.mark.parametrize("mode", ["legacy", "observe"])
def test_round_force_call_mantem_nudge_apesar_de_media(round_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    # muse: force_call (tool_choice required) — cliente EXIGIU chamada;
    # regerar e custo consciente dele, nao acidente
    c = _install(monkeypatch, FakeClient(script=[
        [_ta("oi"), _marker()],
        [_ta("vou chamar a ferramenta"), _done("completed")],
        [_ta("chamando de novo"), _done("completed")],
    ]))
    out, result = asyncio.run(_drive(
        FakeReq(), _body(tool_choice="required")))
    assert len(c.calls) == 3  # nudge rodou as 2 tentativas
    assert c.calls[1][0] == server.TOOL_NUDGE
    assert c.calls[2][0] == server.TOOL_NUDGE
    assert result["text"].count(server.REQUIRED_FAIL_WARNING) == 1


@pytest.mark.parametrize("mode", ["legacy", "observe"])
def test_round_required_media_durante_nudge_compatibilidade(round_env, monkeypatch, mode):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    c = _install(monkeypatch, FakeClient(script=[
        [_ta("oi"), _done()], [_pres(), _done()], [_ta("oi"), _done()]]))
    _, result = asyncio.run(_drive(FakeReq(), _body(tool_choice="required")))
    assert [prompt for prompt, _ in c.calls[1:]] == [server.TOOL_NUDGE] * 2
    assert result["text"].count(server.REQUIRED_FAIL_WARNING) == 1


def test_round_required_commentary_on_preserva_geracao(round_env, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    c = _install(monkeypatch, FakeClient(script=[[_ta("oi"), _marker()]]))
    out, result = asyncio.run(_drive(FakeReq(), _body(tool_choice="required")))
    assert len(c.calls) == 1
    assert result["required_call_missing"] and not result.get("calls")
    assert result["text"].startswith("oi")
    assert result["text"].count("tool_choice=required") == 1
    assert "".join(v for k, v in out if k == "text") == result["text"]
