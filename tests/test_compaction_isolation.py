"""Regressao P1: compactacao explicitamente sinalizada e isolada.

Um resumo com a mesma conv_key de um turno que ainda aguarda tool_result
nao pode orfanar o invoke pendente, reutilizar pool/sessao/trava da
conversa principal nem tocar o ledger de tarefa. A rota isolada so e
ativada por sinal explicito na origem: request_kind="compaction" e/ou
alias de modelo dedicado. Prosa pedindo resumo, sem sinal, continua no
fluxo normal (sem inferencia).
"""
import asyncio
import copy
import json

import pytest

import server
from test_turn_policy_repro import (
    FINAL, _FakeRequest, _continuation_body, _invoke_events, _run_round,
    _text_events, _tool_body, gateway_env,  # noqa: F401  (fixture)
)

FIRST = "Edite o arquivo descartavel e rode os testes."
OTHER_FIRST = "Outra conversa: explique o que e um parser."
RESUMO = ("Resumo do historico: a edicao foi solicitada e o resultado "
          "da ferramenta ainda nao chegou.")
USER = "compactacao-user-1"
INVOKE = "t1"


@pytest.fixture()
def expired_errors(monkeypatch, tmp_path):
    """Ledger isolado + captura do _send_expired_error real."""
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "tasks.json")
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    monkeypatch.delenv("MUSE_COMPACTION_MODELS", raising=False)
    counters = copy.deepcopy(server._TURN_POLICY)
    rescue = dict(server._RESCUE)
    sent = []

    async def fake_send_expired_error(client, inv_id, reason=""):
        sent.append((inv_id, reason))

    monkeypatch.setattr(server, "_send_expired_error",
                        fake_send_expired_error)
    yield sent
    server._TURN_POLICY.clear()
    server._TURN_POLICY.update(counters)
    server._RESCUE.clear()
    server._RESCUE.update(rescue)


def _task(**extra):
    return {"id": "task-compact", "step": "s1",
            "pending_step": "Aplicar a edicao solicitada", **extra}


def _original_body(**extra):
    return _tool_body(FIRST, user=USER, **extra)


def _summary_body(first=FIRST, *, signal="request_kind", **extra):
    """Resumo com mesmo prefixo e fim SEM tool_result."""
    body = _tool_body(first, user=USER)
    body["messages"] = [
        {"role": "user", "content": first},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": INVOKE, "type": "function",
            "function": {"name": "run_tests", "arguments": "{}"}}]},
        {"role": "user", "content": (
            "Resuma o historico acima para compactacao de contexto, "
            "sem executar ferramentas.")},
    ]
    if signal == "request_kind":
        body["request_kind"] = "compaction"
    elif signal == "model":
        body["model"] = "muse-compaction"
    elif signal == "provider_model":
        body["model"] = "muse/muse-compaction"
    elif signal is not None:
        raise AssertionError(f"sinal de teste desconhecido: {signal!r}")
    body.update(extra)
    return body


def _continuation(**extra):
    body = _continuation_body(FIRST)
    body["user"] = USER
    for message in body["messages"]:
        for call in message.get("tool_calls") or []:
            call["id"] = INVOKE
        if message.get("role") == "tool":
            message["tool_call_id"] = INVOKE
    body.update(extra)
    return body


async def _drain_bg():
    for _ in range(5):
        tasks = list(server._BG_TASKS)
        if not tasks:
            return
        await asyncio.gather(*tasks, return_exceptions=True)


def _pending():
    return server.state.get("pending_invokes", {})


def _assert_pending_intact(entry):
    assert INVOKE in _pending()
    assert not _pending()[INVOKE].get("notified")
    assert INVOKE in entry.pending_invoke_ids


def _ledger_bytes():
    path = server.TASK_STATE_FILE
    return path.read_bytes() if path.exists() else b""


def _ledger_records():
    if not server.TASK_STATE_FILE.exists():
        return []
    data = json.loads(server.TASK_STATE_FILE.read_text(encoding="utf-8"))
    return [rec for tasks in data.get("tasks", {}).values()
            for rec in tasks.values()]


def _ledger_pending_calls():
    found = []
    for rec in _ledger_records():
        found.extend(rec.get("pending_calls", []))
    return found


def _ledger_model_requests():
    return sum(rec.get("model_requests", 0) for rec in _ledger_records())


def _pool_entries():
    return server.state["pool"].entries


def _http_client():
    try:
        import httpx2 as hx
    except ImportError:
        hx = pytest.importorskip("httpx", reason="httpx/httpx2 nao instalado")
    return hx.AsyncClient(
        transport=hx.ASGITransport(app=server.app),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {server.state['api_key']}"})


def test_resumo_mesma_chave_sem_gateway_task_nao_orfana_invoke_pendente(
        gateway_env, expired_errors):
    assert (server.compute_conv_key(_original_body(), "openai")
            == server.compute_conv_key(_summary_body(), "openai"))

    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [c["id"] for c in first["calls"]] == [INVOKE]
        entry = _pending()[INVOKE]["entry"]
        _assert_pending_intact(entry)

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body())
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert summary["calls"] is None
        assert not summary.get("incomplete")
        assert len(gateway_env.recorded_chats) == 2
        assert (gateway_env.recorded_chats[1]["session_id"]
                != gateway_env.recorded_chats[0]["session_id"])
        assert expired_errors == []
        _assert_pending_intact(entry)

        # O resultado tardio continua sendo aceito exatamente uma vez.
        gateway_env.continue_script.append(_text_events(FINAL))
        late, _ = await _run_round(_continuation())
        await _drain_bg()
        assert late["text"] == FINAL
        assert len(gateway_env.recorded_continues) == 1
        assert gateway_env.recorded_continues[0]["invoke_results"] == [
            (INVOKE, "12 testes passaram")]
        assert INVOKE not in _pending()

        gateway_env.chat_script.append(_text_events(
            "Conferi o historico achatado e os 12 testes passaram."))
        dup, _ = await _run_round(_continuation())
        await _drain_bg()
        assert dup.get("text")
        assert len(gateway_env.recorded_continues) == 1
        assert expired_errors == []

    asyncio.run(scenario())


def test_compactacao_com_tool_result_no_fim_nao_faz_pop_da_pendencia(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]

        body = _summary_body()
        body["messages"] = body["messages"][:2] + [{
            "role": "tool", "tool_call_id": INVOKE,
            "content": "12 testes passaram"}]
        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(body)
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert gateway_env.recorded_continues == []
        assert expired_errors == []
        _assert_pending_intact(entry)

        gateway_env.continue_script.append(_text_events(FINAL))
        late, _ = await _run_round(_continuation())
        assert late["text"] == FINAL
        assert len(gateway_env.recorded_continues) == 1
        assert INVOKE not in _pending()

    asyncio.run(scenario())


def test_resumo_com_tarefa_ativa_nao_toca_ledger_nem_contadores(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body(gateway_task=_task()))
        assert [c["id"] for c in first["calls"]] == [INVOKE]
        entry = _pending()[INVOKE]["entry"]
        assert _ledger_pending_calls() == [INVOKE]
        ledger_before = _ledger_bytes()
        model_requests_before = _ledger_model_requests()
        turn_policy_before = copy.deepcopy(server._TURN_POLICY)
        rescue_before = dict(server._RESCUE)
        registrations_before = len(gateway_env.recorded_registrations)

        # Resumo sinalizado, sem envelope, com tarefa rastreada ativa.
        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body())
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert not summary.get("incomplete")
        assert len(gateway_env.recorded_chats) == 2
        assert len(gateway_env.recorded_registrations) == registrations_before
        assert expired_errors == []
        _assert_pending_intact(entry)
        assert _ledger_bytes() == ledger_before
        assert _ledger_model_requests() == model_requests_before
        assert _ledger_pending_calls() == [INVOKE]
        assert server._TURN_POLICY == turn_policy_before
        assert server._RESCUE == rescue_before

        gateway_env.continue_script.append(_text_events(FINAL))
        late, _ = await _run_round(_continuation(gateway_task=_task(
            pending_step="", last_verified_step="s1",
            verification="executed")))
        await _drain_bg()
        assert late["text"] == FINAL
        assert not late.get("incomplete")
        assert len(gateway_env.recorded_continues) == 1
        assert INVOKE not in _pending()
        assert _ledger_pending_calls() == []
        assert expired_errors == []

    asyncio.run(scenario())


def test_resumo_prefixo_alterado_outra_chave_nao_toca_pendencia(
        gateway_env, expired_errors):
    assert (server.compute_conv_key(_original_body(), "openai")
            != server.compute_conv_key(_summary_body(OTHER_FIRST),
                                       "openai"))

    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [c["id"] for c in first["calls"]] == [INVOKE]
        entry = _pending()[INVOKE]["entry"]

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body(OTHER_FIRST))
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert len(gateway_env.recorded_chats) == 2
        assert (gateway_env.recorded_chats[1]["session_id"]
                != gateway_env.recorded_chats[0]["session_id"])
        assert expired_errors == []
        _assert_pending_intact(entry)

        gateway_env.continue_script.append(_text_events(FINAL))
        late, _ = await _run_round(_continuation())
        await _drain_bg()
        assert late["text"] == FINAL
        assert len(gateway_env.recorded_continues) == 1
        assert INVOKE not in _pending()
        assert expired_errors == []

    asyncio.run(scenario())


def test_deteccao_somente_por_sinal_explicito(monkeypatch):
    assert server._compaction_signal(
        {"request_kind": "compaction", "model": "muse"})
    assert server._compaction_signal({"model": "muse-compaction"})
    assert server._compaction_signal({"model": "muse-compact"})
    assert server._compaction_signal({"model": "muse/muse-compaction"})
    assert server._compaction_signal({"model": "muse"}) is None
    assert server._compaction_signal({"model": "muse/muse"}) is None
    assert server._compaction_signal(
        {"request_kind": "summary", "model": "muse"}) is None
    assert server._compaction_signal(_summary_body(signal=None)) is None

    monkeypatch.setenv("MUSE_COMPACTION_MODELS",
                       "resumo-local, provider/resumo-remoto")
    assert server._compaction_signal({"model": "resumo-local"})
    assert server._compaction_signal({"model": "outro/resumo-remoto"})


def test_alias_de_modelo_usa_rota_isolada_e_loga_sem_conteudo(
        gateway_env, expired_errors, capsys):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body(signal="provider_model"))
        await _drain_bg()
        assert summary["text"] == RESUMO
        assert expired_errors == []
        _assert_pending_intact(entry)

    asyncio.run(scenario())
    captured = capsys.readouterr().out
    assert "[compaction] resumo isolado via model=muse-compaction" in captured
    assert RESUMO not in captured


@pytest.mark.parametrize("terminal", ["completed", "interrupted"])
@pytest.mark.parametrize("return_during_summary", [True, False], ids=["during", "after"])
def test_alias_em_paralelo_com_retorno_de_tool(gateway_env, expired_errors,
                                               monkeypatch, terminal, return_during_summary):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [call["id"] for call in first["calls"]] == [INVOKE]
        main_sid = gateway_env.recorded_chats[0]["session_id"]
        entry = _pending()[INVOKE]["entry"]
        started, release = asyncio.Event(), asyncio.Event()
        summary_body = _summary_body(signal="model")
        key = server.compute_conv_key(_original_body(), "openai")
        assert key == server.compute_conv_key(summary_body, "openai")
        original_chat = gateway_env.chat
        gateway_env.chat_script.append(_text_events(RESUMO, status=terminal))

        async def paused(self, session_id, prompt, items=None):
            async for event in original_chat(self, session_id, prompt, items):
                if not started.is_set():
                    started.set()
                    await release.wait()
                yield event

        monkeypatch.setattr(gateway_env, "chat", paused)
        async with asyncio.timeout(5):
            summary = asyncio.create_task(_run_round(summary_body))
            try:
                await started.wait()
                assert gateway_env.recorded_chats[1]["session_id"] != main_sid
                assert _pool_entries()["conv:" + key] is entry
                assert _pool_entries()["compact:" + key] is not entry
                assert server.state["conv_locks"]["compact:" + key].locked()
                if not return_during_summary:
                    release.set()
                    await summary
                _assert_pending_intact(entry)
                assert not gateway_env.recorded_continues
                gateway_env.continue_script.append(_text_events("Entrega confirmada."))
                late, _ = await _run_round(_continuation())
                assert late["text"] == "Entrega confirmada."
                assert INVOKE not in _pending() and INVOKE not in entry.pending_invoke_ids
                delivery, = gateway_env.recorded_continues
                assert delivery["session_id"] == main_sid
                assert delivery["invoke_results"] == [(INVOKE, "12 testes passaram")]

                # The duplicate uses flattened history, never a second continue_turn.
                gateway_env.chat_script.append(_text_events("Histórico recebido."))
                duplicate, _ = await _run_round(_continuation())
                assert duplicate["text"] == "Histórico recebido."
                assert len(gateway_env.recorded_continues) == 1
                assert summary.done() == (not return_during_summary)
            finally:
                release.set()
                result, _ = await summary
            await _drain_bg()
        assert result["truncated"] == (terminal == "interrupted")
        if terminal == "completed":
            assert result["text"] == RESUMO
        assert len(gateway_env.recorded_chats) == 3
        assert len(gateway_env.recorded_continues) == 1
        assert not server.state["conv_locks"]["compact:" + key].locked()
        assert INVOKE not in _pending() and not expired_errors

    asyncio.run(scenario())


def test_corte_preserva_contrato_inteiro_ou_rejeita():
    system = "Use headings ## Findings then ## Next, without translation."
    request = "Wrap the entire summary in <handoff> and </handoff>."
    required = [{"role": "system", "text": system}, {"role": "user", "text": request}]
    expected = server.bridge.flatten(required, summary=True)
    history = [required[0], {"role": "assistant", "text": "## Obsolete" * 100}, required[1]]
    assert server.bridge.flatten(history, max_chars=len(expected), summary=True) == expected
    with pytest.raises(ValueError, match="summary instructions exceed context"):
        server.bridge.flatten(history, max_chars=len(expected) - 1, summary=True)


def test_alias_preserva_contrato_em_historicos_grandes(gateway_env, monkeypatch):
    async def scenario():
        facts = {"Secret-A": "Aprovado lote 713 em norte.py",
                 "Secret-B": "Cancelado lote 829 em sul.py"}
        active = {}
        both_started, release = asyncio.Event(), asyncio.Event()
        original_chat = gateway_env.chat

        async def paused(self, session_id, prompt, items=None):
            first = True
            async for event in original_chat(self, session_id, prompt, items):
                if first:
                    first = False
                    assert session_id not in active
                    active[session_id] = prompt
                    try:
                        if len(active) == 2:
                            both_started.set()
                        await release.wait()
                    finally:
                        del active[session_id]
                yield event

        monkeypatch.setattr(gateway_env, "chat", paused)
        tasks = {}
        for marker, fact in facts.items():
            body = _summary_body(signal="model", user=marker)
            body["messages"].insert(0, {"role": "system", "content":
                f"Keep headings ## {marker} then ## Next"})
            body["messages"][1]["content"] = f"Objetivo inicial {marker}"
            body["messages"][2:2] = [
                {"role": "assistant", "content": "## Fake template\n" + "x" * 510_000},
                {"role": "user", "content": "Qual foi a decisão registrada?"},
                {"role": "assistant", "content": fact},
            ]
            body["messages"][-1]["content"] = "Return <summary> only."
            gateway_env.chat_script.append(_text_events(RESUMO))
            tasks[marker] = asyncio.create_task(_run_round(body))

        try:
            await asyncio.wait_for(both_started.wait(), timeout=5)
            assert len(active) == 2 and all(not t.done() for t in tasks.values())
            assert active == {c["session_id"]: c["prompt"] for c in gateway_env.recorded_chats}
            for marker, fact in facts.items():
                prompt, = [p for p in active.values() if marker in p]
                assert prompt.index(f"Objetivo inicial {marker}") < prompt.index("omitted in part")
                assert prompt.index("omitted in part") < prompt.index(fact)
                assert prompt.index(fact) < prompt.index(INVOKE) < prompt.index("Return <summary>")
                assert prompt.count(fact) == 1
                assert prompt.index(fact) < prompt.index("Return <summary> only.")
                for other, foreign in facts.items():
                    if other != marker:
                        assert foreign not in prompt and other not in prompt
        finally:
            release.set()
            await asyncio.gather(*tasks.values())
        assert not active
        chats = gateway_env.recorded_chats
        assert len(chats) == 2
        assert chats[0]["session_id"] != chats[1]["session_id"]
        prompt_a, = [c["prompt"] for c in chats if "Secret-A" in c["prompt"]]
        prompt_b, = [c["prompt"] for c in chats if "Secret-B" in c["prompt"]]
        assert prompt_a != prompt_b
        assert "Secret-B" not in prompt_a
        assert "Secret-A" not in prompt_b
        for marker, prompt in (("Secret-A", prompt_a), ("Secret-B", prompt_b)):
            assert f"## {marker} then ## Next" in prompt
            assert "Return <summary> only." in prompt
            assert "Fake template" not in prompt
            assert "Estruture o resumo" not in prompt

    asyncio.run(scenario())


def test_guia_do_resumo_so_na_rota_compaction(gateway_env, expired_errors):
    """P2/§6.2 do guia: o resumo precisa carregar estado real verificado
    e o proximo passo NAO concluido — a falha de campo foi o agente crer
    que a etapa corrente terminou apos o resumo. O guia anexado pelo
    gateway so entra no prompt da rota isolada; o fluxo normal segue sem
    injecao (disciplina tem propria via)."""
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]
        prompt_normal = gateway_env.recorded_chats[0]["prompt"]
        assert "[instrucao do gateway sobre o resumo]" not in prompt_normal
        assert "PROXIMO PASSO NAO CONCLUIDO" not in prompt_normal

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body())
        await _drain_bg()
        assert summary["text"] == RESUMO
        prompt = gateway_env.recorded_chats[1]["prompt"]
        assert "[instrucao do gateway sobre o resumo]" in prompt
        assert "PROXIMO PASSO NAO CONCLUIDO" in prompt
        assert "Estado REAL verificado" in prompt
        _assert_pending_intact(entry)

    asyncio.run(scenario())


def test_prosa_sem_sinal_nao_e_compactacao(gateway_env, expired_errors):
    """Sem sinal, model=muse + 'resuma o historico' e fluxo normal."""
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body(signal=None))
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert (gateway_env.recorded_chats[1]["session_id"]
                == gateway_env.recorded_chats[0]["session_id"])
        assert len(expired_errors) == 1
        assert expired_errors[0][0] == INVOKE
        assert _pending()[INVOKE]["notified"] is True
        assert INVOKE not in entry.pending_invoke_ids

    asyncio.run(scenario())


def test_compactacao_com_gateway_task_retorna_400_sem_tocar_ledger(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body(gateway_task=_task()))
        entry = _pending()[INVOKE]["entry"]
        ledger_before = _ledger_bytes()
        chats_before = len(gateway_env.recorded_chats)

        bodies = [
            ("/v1/chat/completions",
             _summary_body(gateway_task=_task())),
            ("/v1/messages", {
                "model": "muse-compaction",
                "max_tokens": 1024,
                "metadata": {"user_id": USER},
                "messages": [{"role": "user",
                              "content": "Resuma o historico."}],
                "gateway_task": _task(),
            }),
            ("/v1/responses", {
                "model": "muse-compaction",
                "user": USER,
                "input": "Resuma o historico.",
                "gateway_task": _task(),
            }),
        ]
        async with _http_client() as http:
            for path, body in bodies:
                response = await http.post(path, json=body)
                assert response.status_code == 400, response.text
                assert response.json()["error"]["type"] == (
                    "invalid_request_error")

        assert len(gateway_env.recorded_chats) == chats_before
        assert _ledger_bytes() == ledger_before
        assert expired_errors == []
        _assert_pending_intact(entry)

    asyncio.run(scenario())


def test_pool_sessao_e_trava_de_compactacao_sao_separados(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        conv_key = server.compute_conv_key(_original_body(), "openai")
        main_key = f"conv:{conv_key}"
        compact_key = f"compact:{conv_key}"
        main_entry = _pool_entries()[main_key]

        gateway_env.chat_script.append(_text_events(RESUMO))
        await _run_round(_summary_body())
        compact_entry = _pool_entries()[compact_key]
        assert compact_entry is not main_entry
        assert compact_entry.client is not main_entry.client
        assert compact_key in server.state["conv_locks"]
        assert not server.state["conv_locks"][compact_key].locked()
        assert (gateway_env.recorded_chats[1]["session_id"]
                != gateway_env.recorded_chats[0]["session_id"])
        # Sessao do resumo e nova e nao substitui a sessao persistida
        # da conversa principal.
        assert set(server.state["sessions"]) == {conv_key}
        assert gateway_env.recorded_chats[1]["session_id"] not in {
            rec.get("sid") for rec in server.state["sessions"].values()}

        # Outro resumo reusa a conexao compact:, mas abre outra sessao.
        gateway_env.chat_script.append(_text_events(RESUMO))
        await _run_round(_summary_body())
        assert _pool_entries()[compact_key] is compact_entry
        assert (gateway_env.recorded_chats[2]["session_id"]
                != gateway_env.recorded_chats[1]["session_id"])
        assert expired_errors == []

    asyncio.run(scenario())


def test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]
        registrations_before = len(gateway_env.recorded_registrations)
        rescue_before = {key: server._RESCUE[key] for key in (
            "nudges", "retry_vazio", "json_rescue", "nudge_calls")}

        gateway_env.chat_script.append(_text_events("", status="interrupted"))
        summary, _ = await _run_round(_summary_body(
            tool_choice="required",
            response_format={"type": "json_object"}))
        await _drain_bg()

        assert summary["text"] == ""
        assert summary["calls"] is None
        assert summary["truncated"] is True
        assert not summary.get("incomplete")
        assert len(gateway_env.recorded_chats) == 2  # uma unica passada
        assert gateway_env.recorded_continues == []
        assert len(gateway_env.recorded_registrations) == registrations_before
        assert {key: server._RESCUE[key] for key in rescue_before} == (
            rescue_before)
        prompt = gateway_env.recorded_chats[1]["prompt"]
        assert "Resuma o historico" in prompt
        assert "DISCIPLINA DE AGENTE" not in prompt
        assert "LEMBRETE FINAL DE TURNO" not in prompt
        assert "formato de resposta OBRIGATORIO" not in prompt
        assert server.COMPACTAO_GUIA in prompt
        assert "O JSON deve ser um unico objeto." not in prompt
        assert expired_errors == []
        _assert_pending_intact(entry)

    asyncio.run(scenario())


def test_compactacao_nao_chama_nudge_nem_continuation(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        nudges_before = server._RESCUE["nudges"]

        promise = "Vou resumir o historico agora."
        gateway_env.chat_script.append(_text_events(promise))
        summary, _ = await _run_round(_summary_body())
        await _drain_bg()

        assert summary["text"] == promise
        assert not summary.get("incomplete")
        assert server.TURN_INCOMPLETE_NOTE not in summary["text"]
        assert len(gateway_env.recorded_chats) == 2
        assert gateway_env.recorded_continues == []
        assert server._RESCUE["nudges"] == nudges_before
        assert expired_errors == []

    asyncio.run(scenario())


def test_invoke_residual_na_compactacao_nao_vira_pendencia(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        entry = _pending()[INVOKE]["entry"]

        gateway_env.chat_script.append(
            _text_events(RESUMO) + _invoke_events("t-compact"))
        summary, _ = await _run_round(_summary_body())
        await _drain_bg()

        assert summary["text"] == RESUMO
        assert summary["calls"] is None
        assert set(_pending()) == {INVOKE}
        assert expired_errors == []
        _assert_pending_intact(entry)

    asyncio.run(scenario())


def test_responses_alias_e_request_kind_usam_rota_isolada(
        gateway_env, expired_errors):
    async def scenario():
        summary = json.dumps({"summary": RESUMO}, ensure_ascii=False)
        gateway_env.chat_script.append(_text_events(summary))
        async with _http_client() as http:
            response = await http.post("/v1/responses", json={
                "model": "muse/muse-compaction",
                "request_kind": "compaction",
                "user": USER,
                "input": "Resuma o historico acima.",
                "tools": [{"type": "web_search"}],
                "tool_choice": "required",
                "text": {"format": {"type": "json_object"}},
            })
        assert response.status_code == 200, response.text
        assert response.json()["output_text"] == summary
        assert "O JSON deve ser um unico objeto." in gateway_env.recorded_chats[0]["prompt"]
        assert len(gateway_env.recorded_chats) == 1
        assert gateway_env.recorded_registrations == []
        prompt = gateway_env.recorded_chats[0]["prompt"]
        assert "DISCIPLINA DE AGENTE" not in prompt
        assert "LEMBRETE FINAL DE TURNO" not in prompt
        assert any(key.startswith("compact:")
                   for key in _pool_entries())
        assert expired_errors == []

    asyncio.run(scenario())


def test_anthropic_alias_usa_rota_isolada(gateway_env, expired_errors):
    async def scenario():
        body = {
            "model": "muse-compaction",
            "max_tokens": 1024,
            "system": "Voce resume historicos.",
            "metadata": {"user_id": USER},
            "messages": [{"role": "user",
                          "content": "Resuma o historico acima."}],
            "tools": [{"name": "run_tests", "description": "Roda testes",
                       "input_schema": {"type": "object",
                                        "properties": {}}}],
            "tool_choice": {"type": "tool", "name": "run_tests"},
        }
        gateway_env.chat_script.append(_text_events(RESUMO))
        result = {}
        async for _item in server._run_chat_round_impl(
                _FakeRequest(), body, "anthropic", result):
            pass
        assert result["text"] == RESUMO
        assert result["calls"] is None
        assert gateway_env.recorded_registrations == []
        prompt = gateway_env.recorded_chats[0]["prompt"]
        assert "DISCIPLINA DE AGENTE" not in prompt
        assert "LEMBRETE FINAL DE TURNO" not in prompt
        assert any(key.startswith("compact:")
                   for key in _pool_entries())
        assert expired_errors == []

    asyncio.run(scenario())


def test_modo_sessao_fixa_nao_reusa_sessao_principal_na_compactacao(
        gateway_env, expired_errors):
    async def scenario():
        server.state["session"] = "sessao-fixa-principal"
        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body())
        assert summary["text"] == RESUMO
        assert gateway_env.recorded_chats[0]["session_id"] != (
            "sessao-fixa-principal")
        assert set(_pool_entries()) == {
            f"compact:{server.compute_conv_key(_summary_body(), 'openai')}"}
        assert expired_errors == []

    asyncio.run(scenario())


def test_sweeper_preserva_trava_compact_com_entry_viva(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())
        gateway_env.chat_script.append(_text_events(RESUMO))
        await _run_round(_summary_body())
        conv_key = server.compute_conv_key(_summary_body(), "openai")
        compact_key = f"compact:{conv_key}"
        locks = server.state["conv_locks"]
        compact_lock = locks[compact_key]
        assert not compact_lock.locked()
        assert compact_key in _pool_entries()
        # Trava orfa sem entry nenhuma: essa a limpeza deve remover.
        locks["conversa-morta-sem-entry"] = asyncio.Lock()

        await server.state["pool"]._close_idle()

        # Entry compact: viva => trava viva preservada (mesmo objeto);
        # trava da conversa normal (entry conv:<k>) tambem; orfa some.
        assert locks.get(compact_key) is compact_lock
        assert conv_key in locks
        assert "conversa-morta-sem-entry" not in locks

        # Sem a entry, a trava de compactacao volta a ser coletavel.
        del _pool_entries()[compact_key]
        await server.state["pool"]._close_idle()
        assert compact_key not in locks
        assert expired_errors == []

    asyncio.run(scenario())


def test_forget_session_ao_fim_da_compactacao_e_em_erro(
        gateway_env, expired_errors):
    async def scenario():
        gateway_env.chat_script.append(_text_events(RESUMO))
        await _run_round(_summary_body())
        conv_key = server.compute_conv_key(_summary_body(), "openai")
        client = _pool_entries()[f"compact:{conv_key}"].client
        forgotten = []
        client.forget_session = forgotten.append

        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body())
        assert summary["text"] == RESUMO
        assert forgotten == [gateway_env.recorded_chats[-1]["session_id"]]

        seen = []

        async def failing_chat(session_id, prompt, items=None):
            seen.append(session_id)
            raise RuntimeError("boom resumo")
            yield  # pragma: no cover - torna failing_chat async gen

        client.chat = failing_chat
        with pytest.raises(RuntimeError, match="boom resumo"):
            await _run_round(_summary_body())
        assert len(seen) == 1
        assert forgotten == [gateway_env.recorded_chats[-1]["session_id"],
                             seen[0]]
        assert seen[0] != forgotten[0]
        assert expired_errors == []

    asyncio.run(scenario())


def test_journal_metricas_e_consumo_usam_sessao_compact(
        gateway_env, expired_errors, monkeypatch):
    journal, metrics, consumption = [], [], []
    monkeypatch.setattr(server, "_journal_append",
                        lambda ev, path=None: journal.append(ev))
    monkeypatch.setattr(server, "_metrics_turn",
                        lambda *a, **k: metrics.append((a, k)))
    monkeypatch.setattr(server, "_record_consumption",
                        lambda *a, **k: consumption.append((a, k)))
    conv_key = server.compute_conv_key(_summary_body(), "openai")
    expected = f"compact:{conv_key}"

    async def scenario():
        gateway_env.chat_script.append(_text_events(RESUMO))
        result = {}
        async for _item in server.run_chat_round(
                _FakeRequest(), _summary_body(), "openai", result):
            pass
        assert result["text"] == RESUMO

        # Fluxo normal continua atribuido a conv_key crua.
        gateway_env.chat_script.append(_text_events(FINAL))
        normal = {"model": "muse", "user": USER, "messages": [
            {"role": "user", "content": FIRST}]}
        result = {}
        async for _item in server.run_chat_round(
                _FakeRequest(), normal, "openai", result):
            pass
        assert result["text"] == FINAL

    asyncio.run(scenario())

    starts = [ev for ev in journal if ev.get("ev") == "start"]
    assert [ev["session"] for ev in starts] == [expected, conv_key]
    assert [a[4] for a, _k in metrics] == [expected, conv_key]
    assert [k["session_id"] for _a, k in consumption] == [
        expected, conv_key]
    assert expired_errors == []


def test_metricas_preservam_prefixo_compact_e_hash_curto(
        gateway_env, expired_errors):
    conv_key = server.compute_conv_key(_summary_body(), "openai")
    server.state["metrics_history"] = []
    server._metrics_turn("tid-compact", 0.0, True, "openai",
                         f"compact:{conv_key}", USER)
    server._metrics_turn("tid-normal", 0.0, True, "openai", conv_key, USER)
    hist = server.state["metrics_history"]
    assert hist[0]["session"] == f"compact:{conv_key[:8]}"
    assert hist[1]["session"] == conv_key[:8]


def test_gateway_task_null_permitido_e_request_kind_estranho_nao_classifica(
        gateway_env, expired_errors):
    for weird in (True, 1, "COMPACTION", "Compaction", None, ["compaction"]):
        assert server._compaction_signal(
            {"request_kind": weird, "model": "muse"}) is None
    assert server._compaction_request_error(
        _summary_body(gateway_task=None)) is None
    assert server._task_request_error(
        _summary_body(gateway_task=None)) is None

    async def scenario():
        gateway_env.chat_script.append(_text_events(RESUMO))
        summary, _ = await _run_round(_summary_body(gateway_task=None))
        await _drain_bg()
        assert summary["text"] == RESUMO
        assert not summary.get("incomplete")
        assert any(key.startswith("compact:")
                   for key in _pool_entries())
        assert expired_errors == []

    asyncio.run(scenario())


# ---------- P07 (lacunas do mapeamento 21/12): compactacoes
# concorrentes, pool cheio durante resumo e resumo truncado ----------

def test_duas_compactacoes_mesma_conversa_serializadas_pela_trava(
        gateway_env, expired_errors):
    # A trava `compact:<conv_key>` serializa resumos CONCORRENTES da
    # mesma conversa: enquanto o 1o resumo segura a trava, o 2o espera
    # SEM gerar modelo nem consumir slot do pool.
    conv_key = server.compute_conv_key(_summary_body(), "openai")
    compact_key = f"compact:{conv_key}"

    async def scenario():
        lock = server.state.setdefault("conv_locks", {}).setdefault(
            compact_key, asyncio.Lock())
        await lock.acquire()
        try:
            gateway_env.chat_script.append(_text_events(RESUMO))
            tarefa = asyncio.create_task(_run_round(_summary_body()))
            await asyncio.sleep(0.05)
            # presa na trava: nenhuma geracao, nenhum slot consumido
            assert gateway_env.recorded_chats == []
            assert compact_key not in _pool_entries()
            lock.release()
            result, _ = await asyncio.wait_for(tarefa, timeout=10)
            assert result["text"] == RESUMO
            assert not server.state["conv_locks"][compact_key].locked()
        finally:
            if lock.locked():
                lock.release()
        # escopo de compactacao voltou a ser utilizavel
        gateway_env.chat_script.append(_text_events(RESUMO + " 2"))
        result2, _ = await _run_round(_summary_body())
        assert result2["text"] == RESUMO + " 2"

    asyncio.run(scenario())


def test_pool_cheio_durante_resumo_erro_sem_tocar_pendencia(
        gateway_env, expired_errors):
    # Pool saturado durante o resumo: PoolBusyError (429) propaga SEM
    # dropar a entry principal, SEM tocar a pendencia de invoke da
    # conversa e SEM deixar a trava compact:<k> presa.
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [c["id"] for c in first["calls"]] == [INVOKE]
        entry = _pending()[INVOKE]["entry"]
        _assert_pending_intact(entry)

        pool = server.state["pool"]
        conv_key = server.compute_conv_key(_summary_body(), "openai")
        compact_key = f"compact:{conv_key}"

        class _PoolCheio:
            def __init__(self, exc):
                self.exc = exc

            async def __aenter__(self):
                raise self.exc

            async def __aexit__(self, *exc_info):
                return False

        def acquire_cheio(key, drop_on_session_error=False):
            # o pool em si ja tem fail-fast coberto (test_keepalive);
            # aqui a unidade e a REACAO da rota de compactacao
            return _PoolCheio(server.PoolBusyError(
                "pool ocupado (4/4 conexoes em uso) — tente de novo"))

        saved_acquire = pool.acquire
        pool.acquire = acquire_cheio
        try:
            with pytest.raises(server.PoolBusyError):
                await _run_round(_summary_body())
        finally:
            pool.acquire = saved_acquire

        _assert_pending_intact(_pending()[INVOKE]["entry"])
        assert not server.state["conv_locks"][compact_key].locked()
        assert entry in _pool_entries().values()  # main NAO foi dropada

    asyncio.run(scenario())


def test_resumo_truncado_entregue_como_veio_sem_retry(
        gateway_env, expired_errors):
    # Resumo incompleto (queda de conexao apos texto parcial): o marcador
    # delta.stream_truncated vira truncated=True na rota isolada, o
    # parcial e entregue COMO VEIO e NAO existe nova tentativa (sem
    # reenvio que duplicaria geracao de resumo).
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        await _run_round(_original_body())

        parcial = RESUMO[:20]
        gateway_env.chat_script.append([
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": parcial}},
            {"type": "event", "event": "delta.stream_truncated",
             "payload": {"reason": "connection_lost"}},
        ])
        result, _ = await _run_round(_summary_body())
        assert result["truncated"] is True
        assert result["text"] == parcial
        assert result["calls"] is None
        # sem nova geracao: setup + 1 unico chat de resumo
        assert len(gateway_env.recorded_chats) == 2
        # pendencia da conversa principal intocada pelo resumo
        _assert_pending_intact(_pending()[INVOKE]["entry"])

    asyncio.run(scenario())
