"""Ciclo de vida do ledger de evidencias da revisao (R4/P1, auditoria).

A evidencia e vinculada a INSTANCIA da sessao ({"sid", "itens"} +
metadados): expiracao por TTL descarta sessao E ledger, evidencia de
sessao substituida/sumida nao e injetada no prompt de revisao de uma
execucao nova com a mesma conv_key e ledger nao ligado (sid=None)
nunca injeta nem e adotado retroativamente (P1 — o comportamento
escolhido e DESCARTAR, nao ligar na abertura da sessao).
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from server import ConnPool  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    ScriptedMuseClient, _text_events)

PROMPT = "corpo do prompt de revisao"
CONV = "conv-lifecycle"


@pytest.fixture(autouse=True)
def _estado_isolado():
    antes_ev = server.state.get("evidencias")
    antes_sess = server.state.get("sessions")
    antes_rescue = dict(server._RESCUE)
    server.state["evidencias"] = {}
    server.state["sessions"] = {}
    yield
    server._RESCUE.clear()
    server._RESCUE.update(antes_rescue)
    if antes_ev is None:
        server.state.pop("evidencias", None)
    else:
        server.state["evidencias"] = antes_ev
    if antes_sess is None:
        server.state.pop("sessions", None)
    else:
        server.state["sessions"] = antes_sess


def _sessao(sid, last_used=None):
    server.state["sessions"][CONV] = {
        "sid": sid, "created_at": 1.0,
        "last_used": time.time() if last_used is None else last_used}


def test_ttl_remove_sessao_e_evidencia_e_nova_execucao_comeca_limpa():
    _sessao("sid-A",
            last_used=time.time() - server.SESSION_RESUME_TTL_S - 60)
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_VELHA: PASS_OLD"}])
    assert server.state["evidencias"][CONV]["sid"] == "sid-A"
    # expiracao no inicio da rodada da NOVA execucao (mesma conv_key)
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert CONV not in server.state["sessions"]
    assert CONV not in server.state["evidencias"]
    # prompt de revisao nao contem mais a evidencia antiga (A05: nota neutra)
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "PASS_OLD" not in _p
    assert "Evidências anteriores indisponíveis; isso não comprova que " \
        "não houve execução." in _p
    # nova execucao com o mesmo prefixo: sessao nova abre primeiro e
    # so a evidencia registrada ja ligada a ela entra no ledger (P1)
    _sessao("sid-B")
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_NOVA: FAIL_NEW"}])
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_NOVA" in injetado
    assert "EVIDENCIA_VELHA" not in injetado


def test_ttl_sessao_fresca_preserva_sessao_e_evidencia():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "PROVA_SOMA_4: ok."}])
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert server.state["sessions"][CONV]["sid"] == "sid-A"
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "evidence ledger" in injetado and "PROVA_SOMA_4" in injetado


def test_ligacao_por_sid_na_injecao():
    server.state["evidencias"][CONV] = {
        "sid": "sid-A", "itens": ["PROVA_SOMA_4: ok."]}
    # mesma instancia: injeta
    _sessao("sid-A")
    assert "PROVA_SOMA_4" in server._acrescenta_evidencias_ao_prompt(
        PROMPT, CONV)
    # instancia substituida (restart/adocao sem TTL): NAO injeta
    _sessao("sid-B")
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "PROVA_SOMA_4" not in _p
    assert "Evidências anteriores indisponíveis" in _p
    # sessao sumida com ledger ligado: NAO injeta
    server.state["sessions"].pop(CONV)
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "PROVA_SOMA_4" not in _p
    # P1: ledger nao ligado (sid None) NUNCA injeta, com ou sem sessao
    server.state["evidencias"][CONV] = {
        "sid": None, "itens": ["PROVA_SOMA_4: ok."]}
    antes = server._RESCUE["review_evidencia_nao_ligada"]
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "PROVA_SOMA_4" not in _p
    _sessao("sid-B")
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "PROVA_SOMA_4" not in _p
    assert server._RESCUE["review_evidencia_nao_ligada"] == antes + 2


def test_registro_liga_ao_sid_atual_e_substituicao_descarta_itens():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_A"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-A" and reg["itens"] == ["EVIDENCIA_A"]
    # sessao substituida sem TTL: evidencia de A nao injeta em B...
    _sessao("sid-B")
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "EVIDENCIA_A" not in _p
    # ...e registrar evidencia nova em B nao re-liga os itens de A
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_B"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-B" and reg["itens"] == ["EVIDENCIA_B"]
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_B" in injetado and "EVIDENCIA_A" not in injetado


def test_registro_sem_sessao_nao_injeta_nem_e_adotado_depois():
    # P1 (b): tool results antes de haver sessao ficam sid=None; abrir
    # sessao depois NAO adota a evidencia antiga (descartar, nao ligar
    # retroativamente) e o proximo registro contem so o item novo.
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_ANTIGA"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] is None and "ultimo_ts" in reg
    _sessao("sid-A")  # sessao aberta depois do registro
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "EVIDENCIA_ANTIGA" not in _p
    assert "Evidências anteriores indisponíveis" in _p
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_NOVA"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] == "sid-A"
    assert reg["itens"] == ["EVIDENCIA_NOVA"]
    injetado = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert "EVIDENCIA_NOVA" in injetado
    assert "EVIDENCIA_ANTIGA" not in injetado


def test_sessao_sumida_registro_novo_nao_ressuscita_itens_velhos():
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_A"}])
    server.state["sessions"].pop(CONV)  # sumiu sem passar pelo TTL
    server._registrar_evidencias(
        CONV, [{"id": "c2", "text": "EVIDENCIA_NOVA"}])
    reg = server.state["evidencias"][CONV]
    assert reg["sid"] is None and reg["itens"] == ["EVIDENCIA_NOVA"]
    # sem instancia, nem a evidencia nova injeta (P1)
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "EVIDENCIA_NOVA" not in _p


def test_nao_ligado_sem_sessao_expire_nao_injeta():
    # P1 (a): registrar -> _expire_stale_conv sem sessao -> prompt limpo
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "VELHA_NAO_LIGADA"}])
    server._expire_stale_conv(server.state["sessions"], CONV)
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "VELHA_NAO_LIGADA" not in _p
    assert "Evidências anteriores indisponíveis" in _p


def test_nao_ligado_mais_velho_que_ttl_expira_por_idade():
    # P1 (c): idade propria (ultimo_ts) manda, sem depender de sessao
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "VELHA_NAO_LIGADA"}])
    reg = server.state["evidencias"][CONV]
    reg["ultimo_ts"] = time.monotonic() - server.SESSION_RESUME_TTL_S - 1
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert CONV not in server.state["evidencias"]
    _p = server._acrescenta_evidencias_ao_prompt(PROMPT, CONV)
    assert _p.startswith(PROMPT) and "VELHA_NAO_LIGADA" not in _p
    # sem ultimo_ts valido tambem nao prova frescor: descarta
    server.state["evidencias"][CONV] = {
        "sid": None, "itens": ["SEM_TIMESTAMP"]}
    server._expire_stale_conv(server.state["sessions"], CONV)
    assert CONV not in server.state["evidencias"]


def test_save_sessions_nao_persiste_evidencias(tmp_path, monkeypatch):
    # P1 (d): persistencia acidental — sessions.json so leva sessoes
    destino = tmp_path / "sessions.json"
    monkeypatch.setattr(server, "SESSIONS_FILE", destino)
    _sessao("sid-A")
    server._registrar_evidencias(
        CONV, [{"id": "c1", "text": "EVIDENCIA_SO_EM_MEMORIA"}])
    server._save_sessions()
    salvo = json.loads(destino.read_text(encoding="utf-8"))
    assert salvo == server.state["sessions"]
    assert "evidencias" not in salvo
    assert "EVIDENCIA_SO_EM_MEMORIA" not in destino.read_text(
        encoding="utf-8")


class _FakeMetricsHistory:
    mem_cheia = False

    def __init__(self):
        self.records = []

    def append(self, record):
        self.records.append(record)

    def tail(self, limit):
        return list(self.records[-limit:])


def test_integracao_asgi_registro_antes_da_sessao_nao_injeta_depois(
        monkeypatch, tmp_path):
    # P1/A04 (e): request real de revisao com tool result no request atual
    # e sessao AINDA NAO aberta. A evidencia local e registrada somente
    # depois de resolver a instancia nova e entra no prompt final; a
    # revisao seguinte (mesma conv_key/instancia) reutiliza o ledger
    # ligado a ela. O ledger antigo sem vinculo continua sem ser adotado.
    api_key = "k-review-lifecycle-test-1234567890"
    ScriptedMuseClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setattr(server, "MuseClient", ScriptedMuseClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE",
                        tmp_path / "sessions.json")
    monkeypatch.setattr(server, "REVIEW_BUFFER_ENABLED", True)
    saved_state = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": api_key,
        "port": 18081,
        "session": "auto",
        "cookies_file": "dummy-cookies.txt",
        "sessions": {},
        "evidencias": {},
        "pending_invokes": {},
        "command_names": {},
        "conv_locks": {},
        "pool": pool,
        "metrics_history": _FakeMetricsHistory(),
    })
    tarefa = "Rode a suite do projeto lifecycle"
    juiz = ("You are now the reviewer. Decida o veredito do objetivo "
            "com base nas evidencias do executor.")
    tools = [{"type": "function", "function": {
        "name": "run_tests", "description": "Roda os testes",
        "parameters": {"type": "object", "properties": {}}}}]
    corpo_com_tool = {
        "model": "muse", "tools": tools, "messages": [
            {"role": "user", "content": tarefa},
            {"role": "assistant", "content": None, "tool_calls": [{
                "id": "inv-lifecycle-1", "type": "function",
                "function": {"name": "run_tests", "arguments": "{}"}}]},
            {"role": "user", "content": juiz},
            {"role": "tool", "tool_call_id": "inv-lifecycle-1",
             "content": "EVIDENCIA_ATUAL_DA_SESSAO: PASS"},
        ]}
    corpo_revisao = {
        "model": "muse", "tools": tools, "messages": [
            {"role": "user", "content": tarefa},
            {"role": "user", "content": juiz},
        ]}
    done = '{"verdict":"done","reason":"ok"}'
    ScriptedMuseClient.chat_script.append(_text_events(done))
    ScriptedMuseClient.chat_script.append(_text_events(done))

    async def go():
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {api_key}"}) as http:
            r1 = await http.post("/v1/chat/completions",
                                 json=corpo_com_tool)
            r2 = await http.post("/v1/chat/completions",
                                 json=corpo_revisao)
            return r1, r2

    try:
        r1, r2 = asyncio.run(go())
        assert r1.status_code == 200, r1.text
        assert r2.status_code == 200, r2.text
        prompts = [c["prompt"]
                   for c in ScriptedMuseClient.recorded_chats]
        assert len(prompts) == 2
        # rodada 1: sessao aberta e local registrada DEPOIS da resolucao;
        # evidencia atual aparece no bloco ligado a instancia nova
        assert "[evidence ledger]" in prompts[0]
        assert "EVIDENCIA_ATUAL_DA_SESSAO" in prompts[0]
        # revisao subsequente: mesma instancia, ledger retido reutilizado
        assert "[evidence ledger]" in prompts[1]
        assert "EVIDENCIA_ATUAL_DA_SESSAO" in prompts[1]
        sid = server.state["sessions"][server.compute_conv_key(
            corpo_com_tool, "openai")]["sid"]
        regs = [reg for reg in server.state["evidencias"].values()
                if reg.get("sid") == sid]
        assert regs and any(
            "EVIDENCIA_ATUAL_DA_SESSAO" in str(reg) for reg in regs)
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved_state)
