"""Isolamento de evidencias observado no prompt do backend, sem rede."""
import asyncio
import json
import os
import time

import httpx
import pytest

import server
from test_turn_policy_repro import gateway_env, _text_events  # noqa: F401

PROOF = "PROVA_SOMA_4"
VERDICT = '{"verdict":"continue","reason":"Conferir a prova."}'
REVIEW = "You are now the reviewer. Avalie o resultado."


def body(user="pessoa-A", system="Sistema A", first="Pergunta inicial A",
         *, compact=False, stream=False):
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": first}]
    if compact:
        # O resultado da ferramenta nao consta no request compactado.
        messages.append({"role": "user", "content": "Resumo do historico."})
    messages.append({"role": "user", "content": REVIEW})
    return {"model": "muse", "user": user, "messages": messages,
            "stream": stream}


def client():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {server.state['api_key']}"},
        trust_env=False)


async def ask(fake, http, payload, *, expected=True):
    fake.chat_script.append(_text_events(VERDICT))
    response = await http.post("/v1/chat/completions", json=payload)
    assert response.status_code == 200, response.text
    if payload["stream"]:
        fragments = [json.loads(line[6:])["choices"][0]["delta"].get(
            "content", "") for line in response.text.splitlines()
            if line.startswith("data: {")]
        assert "".join(fragments) == VERDICT
    else:
        assert response.json()["choices"][0]["message"]["content"] == VERDICT
    prompt = fake.recorded_chats[-1]["prompt"]
    bloco_ledger = "[evidence ledger] Tool results observed earlier"
    nota_indisponivel = "[evidence ledger unavailable]"
    assert (bloco_ledger in prompt) == expected
    assert (nota_indisponivel in prompt) == (not expected)
    assert (PROOF in prompt) == expected
    return fake.recorded_chats[-1]["session_id"]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("change", ["system", "first", "user"])
def test_prefixo_estavel_retem_mas_mudanca_isola(
        gateway_env, stream, compact, change):
    async def scenario():
        base = body(compact=compact, stream=stream)
        key = server.compute_conv_key(base, "openai")
        async with client() as http:
            await ask(gateway_env, http, base, expected=False)
            server._registrar_evidencias(
                key, [{"id": "tool-A", "text": PROOF + ": 2+2=4"}])
            original_sid = await ask(gateway_env, http, base)
            changed = dict(system="Sistema B", first="Pergunta inicial B",
                           user="pessoa-B")
            variant = body(compact=compact, stream=stream,
                           **{change: changed[change]})
            assert server.compute_conv_key(variant, "openai") != key
            other_sid = await ask(gateway_env, http, variant, expected=False)
            assert other_sid != original_sid
            assert await ask(gateway_env, http, base) == original_sid
    asyncio.run(scenario())


@pytest.mark.parametrize("stream", [False, True])
def test_compactacao_completa_muda_chave_e_isola_ledger(gateway_env, stream):
    """Compactacao completa do cliente troca system/primeira pergunta.

    O prefixo estavel some, compute_conv_key muda e o ledger da conversa
    original nao pode aparecer no prompt do juiz da conversa compactada.
    A conversa original continua retendo a propria prova.
    """
    def compacted_body():
        # Historico completo substituido pelo resumo: sem system nem a
        # primeira pergunta originais.
        return {"model": "muse", "user": "pessoa-A", "stream": stream,
                "messages": [
                    {"role": "user",
                     "content": "Resumo completo da conversa A."},
                    {"role": "user", "content": REVIEW}]}

    async def scenario():
        base = body()
        key = server.compute_conv_key(base, "openai")
        compacted = compacted_body()
        assert server.compute_conv_key(compacted, "openai") != key
        async with client() as http:
            await ask(gateway_env, http, base, expected=False)
            server._registrar_evidencias(
                key, [{"id": "tool-A", "text": PROOF + ": 2+2=4"}])
            original_sid = await ask(gateway_env, http, base)
            compacted_sid = await ask(
                gateway_env, http, compacted, expected=False)
            assert compacted_sid != original_sid
            assert await ask(gateway_env, http, base) == original_sid
    asyncio.run(scenario())


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("mode", ["ttl", "sid", "unbound", "restart", "lru"])
def test_ciclo_de_vida_nao_transfere_prova(
        gateway_env, monkeypatch, stream, mode):
    async def scenario():
        payload = body(stream=stream, compact=True)
        key = server.compute_conv_key(payload, "openai")
        async with client() as http:
            await ask(gateway_env, http, payload, expected=False)
            server._registrar_evidencias(
                key, [{"id": "tool-A", "text": PROOF + ": ok"}])
            original_sid = await ask(gateway_env, http, payload)
            if mode == "ttl":
                server.state["sessions"][key]["last_used"] = (
                    time.time() - server.SESSION_RESUME_TTL_S - 1)
            elif mode == "sid":
                server.state["sessions"][key]["sid"] = "sid-substituido"
            elif mode == "unbound":
                server.state["evidencias"][key]["sid"] = None
            elif mode == "restart":
                # Novo processo preserva somente sessions.json, nao ledger RAM.
                server._save_sessions()
                server.state["sessions"] = server._load_sessions()
                server.state["evidencias"] = {}
            else:
                monkeypatch.setattr(server, "_EVIDENCIA_MAX_CONVERSAS", 1)
                other = "outra-conversa-lru"
                server.state["sessions"][other] = {
                    "sid": "sid-lru", "created_at": time.time(),
                    "last_used": time.time()}
                server._registrar_evidencias(
                    other, [{"id": "tool-B", "text": "PROVA_OUTRA"}])
                assert key not in server.state["evidencias"]
            after_sid = await ask(
                gateway_env, http, payload, expected=False)
            # Prova a perda/isolamento e o efeito de cada ciclo de vida:
            # TTL e troca de sid descartam a sessao/vinculo antigos; nos
            # demais a sessao sobrevive, mas o ledger nao injeta a prova.
            if mode in ("ttl", "sid"):
                assert after_sid != original_sid
            else:
                assert after_sid == original_sid
            if mode == "sid":
                assert after_sid == "sid-substituido"
            if mode != "restart":
                assert key not in server.state["evidencias"]
    asyncio.run(scenario())


@pytest.mark.parametrize("route", [
    "/v1/chat/completions", "/v1/responses", "/v1/messages"])
def test_adaptadores_controle_e_rejeicao(gateway_env, route):
    async def scenario():
        if route.endswith("completions"):
            good = {"model": "muse", "messages": [
                {"role": "user", "content": "Diga ola."}]}
        elif route.endswith("responses"):
            good = {"model": "muse", "input": "Diga ola."}
        else:
            good = {"model": "muse", "max_tokens": 100, "messages": [
                {"role": "user", "content": "Diga ola."}]}
        async with client() as http:
            before = len(gateway_env.recorded_chats)
            gateway_env.chat_script.append(_text_events("Ola normal."))
            ok = await http.post(route, json=good)
            assert ok.status_code == 200, ok.text
            assert "Ola normal." in ok.text
            assert len(gateway_env.recorded_chats) == before + 1
            prompt = gateway_env.recorded_chats[-1]["prompt"]
            assert "Diga ola." in prompt
            assert "You are now the reviewer" not in prompt
            assert "[evidence ledger" not in prompt
            assert len(gateway_env.recorded_chats) == before + 1
            # gateway_task malformado e rejeitado antes de chamar backend.
            bad = {**good, "gateway_task": {"id": []}}
            reject = await http.post(route, json=bad)
            assert 400 <= reject.status_code < 500, reject.text
            assert "gateway_task" in reject.text.lower()
            assert len(gateway_env.recorded_chats) == before + 1
    asyncio.run(scenario())


def test_flag_review_desativada_preserva_texto_comum(
        gateway_env, monkeypatch):
    # A flag e lida no import; patch do valor importado equivale a reimport
    # para este teste sem recarregar server e invalidar fixtures de outros.
    # monkeypatch.setenv isola o ambiente e e revertido ao fim do teste.
    monkeypatch.setenv("MUSE_REVIEW_BUFFER", "0")
    monkeypatch.setattr(server, "REVIEW_BUFFER_ENABLED", False)

    async def scenario():
        assert os.environ["MUSE_REVIEW_BUFFER"] == "0"
        payload = body()
        assert "You are now the reviewer" in payload["messages"][-1]["content"]
        assert not server._review_request(payload, "openai")
        assert not server._review_request(payload, "anthropic")
        async with client() as http:
            gateway_env.chat_script.append(_text_events("Texto livre normal."))
            response = await http.post("/v1/chat/completions", json=payload)
            assert response.status_code == 200, response.text
            assert "Texto livre normal." in response.text
            assert response.json()["choices"][0]["message"]["content"] == \
                "Texto livre normal."
            assert "Texto livre normal." not in VERDICT
    asyncio.run(scenario())
