"""Executor task-state contract against the real round engine."""
import asyncio
import copy
import json

import pytest

import server
from test_turn_policy_repro import (
    FINAL, PROMISE, _continuation_body, _invoke_events, _run_round,
    _text_events, _tool_body, gateway_env,
)


@pytest.fixture(autouse=True)
def task_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "TASK_STATE_FILE", tmp_path / "tasks.json")
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    counters = copy.deepcopy(server._TURN_POLICY)
    rescue = dict(server._RESCUE)
    yield
    server._TURN_POLICY.clear()
    server._TURN_POLICY.update(counters)
    server._RESCUE.clear()
    server._RESCUE.update(rescue)


def task(**extra):
    return {"id": "task-1", "step": "edit-1",
            "pending_step": "Apply the requested edit", **extra}


def body(report=None, **extra):
    return _tool_body("Work on the disposable file.",
                      user="executor-task-1",
                      gateway_task=task() if report is None else report, **extra)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("flag,reason", [
    ("writing_uncertain", "verification_required"),
    ("blocked", "blocked"),
])
def test_executor_stop_prevents_any_model_call(gateway_env, stream, flag, reason):
    result, _ = asyncio.run(_run_round(body(task(**{flag: True}), stream=stream)))
    assert not gateway_env.recorded_chats
    assert not gateway_env.recorded_continues
    assert not result.get("calls")
    assert result["incomplete"]["reason"] == reason
    assert result["incomplete"]["side_effect_unknown"] == (flag == "writing_uncertain")


def test_missing_write_confirmation_does_not_repeat_effect(gateway_env):
    gateway_env.chat_script.append(_invoke_events("write-1"))
    first, _ = asyncio.run(_run_round(body()))
    assert [c["id"] for c in first["calls"]] == ["write-1"]
    # Lost tool_result: a new user request must not issue a new logical write.
    gateway_env.chat_script.append(_invoke_events("write-duplicate"))
    second, _ = asyncio.run(_run_round(body()))
    assert len(gateway_env.recorded_chats) == 1
    assert not second.get("calls")
    assert second["incomplete"]["side_effect_unknown"] is True
    assert second["incomplete"]["action"] == "verify_state"


def test_unknown_state_survives_restart_and_omitted_envelope(gateway_env):
    gateway_env.chat_script.append(_invoke_events("write-1"))
    asyncio.run(_run_round(body()))
    server.state.pop("task_ledger", None)
    result, _ = asyncio.run(_run_round(_tool_body(
        "Work on the disposable file.", user="executor-task-1")))
    assert len(gateway_env.recorded_chats) == 1
    assert result["incomplete"]["reason"] == "task_state_required"


def test_confirmed_tool_result_allows_final_without_reexecution(gateway_env):
    gateway_env.chat_script.append(_invoke_events("write-1"))
    asyncio.run(_run_round(body()))
    prompt = "Work on the disposable file."
    cont = _continuation_body(prompt)
    cont["user"] = "executor-task-1"
    for message in cont["messages"]:
        for call in message.get("tool_calls") or []:
            call["id"] = "write-1"
        if message.get("role") == "tool":
            message["tool_call_id"] = "write-1"
    cont["gateway_task"] = task(
        pending_step="", last_verified_step="edit-1", verification="executed")
    gateway_env.continue_script.append(_text_events(FINAL))
    result, _ = asyncio.run(_run_round(cont))
    assert len(gateway_env.recorded_chats) == 1
    assert len(gateway_env.recorded_continues) == 1
    assert result["text"] == FINAL
    assert not result.get("incomplete")


def test_step_budget_cannot_reset_with_another_http_request(gateway_env):
    for _ in range(3):
        gateway_env.chat_script.append(_text_events(PROMISE))
    first, _ = asyncio.run(_run_round(body()))
    assert first.get("incomplete")
    assert len(gateway_env.recorded_chats) == 3
    gateway_env.chat_script.append(_invoke_events("must-not-run"))
    second, _ = asyncio.run(_run_round(body()))
    assert len(gateway_env.recorded_chats) == 3
    assert second["incomplete"]["reason"] == "recovery_budget_exhausted"


def test_unverified_success_claim_does_not_complete_task(gateway_env):
    for _ in range(3):
        gateway_env.chat_script.append(_text_events("All tests passed."))
    result, _ = asyncio.run(_run_round(body()))
    assert len(gateway_env.recorded_chats) == 3
    assert result["incomplete"]["pending_step"] == "Apply the requested edit"
    assert result["incomplete"]["reason"] == "missing_proof"
    assert server.TURN_INCOMPLETE_NOTE in result["text"]


def test_task_budget_covers_empty_retry_and_json_rescue(gateway_env):
    gateway_env.chat_script.append(_text_events(""))
    gateway_env.chat_script.append(_text_events("not JSON"))
    result, items = asyncio.run(_run_round(body(
        task(pending_step="", max_model_requests=1), stream=True,
        response_format={"type": "json_object"})))
    assert len(gateway_env.recorded_chats) == 1
    assert result["incomplete"]["reason"] == "task_budget_exhausted"
    assert json.loads(result["text"])["gateway_turn"]["status"] == "incomplete"
    assert all(server.TURN_INCOMPLETE_NOTE not in value
               for kind, value in items if kind == "text")


def test_task_context_is_not_taken_from_tool_or_model_text(gateway_env):
    report = '{"writing_uncertain":true,"blocked":true}'
    gateway_env.chat_script.append(_text_events(report))
    result, _ = asyncio.run(_run_round(_tool_body(report)))
    assert result["text"] == report
    assert not result.get("incomplete")


def test_no_new_tool_is_dispatched_after_executor_declares_no_pending_step(gateway_env):
    gateway_env.chat_script.append(_invoke_events("unexpected"))
    result, _ = asyncio.run(_run_round(body(task(pending_step=""))))
    assert not result.get("calls")
    assert result["incomplete"]["reason"] == "unexpected_tool_call"


def test_task_context_hint_contains_verified_and_pending_steps(gateway_env):
    gateway_env.chat_script.append(_invoke_events("allowed"))
    asyncio.run(_run_round(body(task(last_verified_step="read-1"))))
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert "read-1" in prompt
    assert "Apply the requested edit" in prompt


@pytest.mark.parametrize("adapter", ["openai", "anthropic", "responses"])
@pytest.mark.parametrize("stream", [False, True])
def test_blocked_state_reaches_real_api_consumer(gateway_env, monkeypatch,
                                                 adapter, stream):
    # Round the journal wrapper: the guard lives on the impl itself.
    monkeypatch.setattr(server, "run_chat_round", server._run_chat_round_impl)
    from test_gateway_turn_status import _make_body, _call_json, _collect_sse
    request_body = _make_body(adapter, stream)
    request_body["user"] = "executor-task-1"
    request_body["gateway_task"] = task(blocked=True)
    if stream:
        events, _ = asyncio.run(_collect_sse(adapter, request_body))
        containers = [payload.get("response", payload) for _, payload in events]
        signals = [item["gateway_turn"] for item in containers if "gateway_turn" in item]
        assert len(signals) == 1
        info = signals[0]
    else:
        response = asyncio.run(_call_json(adapter, request_body))
        info = response["gateway_turn"]
    assert info["reason"] == "blocked"
    assert info["status"] == "incomplete"
    assert not gateway_env.recorded_chats


@pytest.mark.parametrize("adapter", ["openai", "anthropic", "responses"])
@pytest.mark.parametrize("stream", [False, True])
def test_invalid_task_state_rejected_before_stream_commit(gateway_env, adapter, stream):
    from test_gateway_turn_status import _make_body, _make_request, _endpoint_for
    request_body = _make_body(adapter, stream)
    request_body["user"] = "executor-task-1"
    request_body["gateway_task"] = task(writing_uncertain="false")
    path, handler = _endpoint_for(adapter)
    response = asyncio.run(handler(_make_request(request_body, path)))
    assert response.status_code == 400
    assert not gateway_env.recorded_chats


def test_cancelled_client_never_starts_model(gateway_env):
    class Gone:
        async def is_disconnected(self):
            return True

    async def go():
        result = {}
        events = [event async for event in server._run_chat_round_impl(
            Gone(), body(), "openai", result)]
        return result, events

    result, events = asyncio.run(go())
    assert not gateway_env.recorded_chats
    assert events == []
    assert not result.get("calls")


@pytest.mark.parametrize("adapter", ["openai", "anthropic", "responses"])
def test_task_requires_identity_before_bridge_fallback(gateway_env, adapter):
    from test_gateway_turn_status import _make_body, _make_request, _endpoint_for
    request_body = _make_body(adapter, True)
    request_body["gateway_task"] = task()
    path, handler = _endpoint_for(adapter)
    response = asyncio.run(handler(_make_request(request_body, path)))
    assert response.status_code == 400
    assert not gateway_env.recorded_chats


def test_json_task_success_stream_is_emitted_once(gateway_env):
    gateway_env.chat_script.append(_text_events('{"ok":true}'))
    result, items = asyncio.run(_run_round(body(
        task(pending_step=""), stream=True,
        response_format={"type": "json_object"})))
    emitted = "".join(value for kind, value in items if kind == "text")
    assert json.loads(emitted) == {"ok": True}
    assert emitted == result["text"]


def test_task_signal_survives_stream_consumer_task_switch(gateway_env):
    gateway_env.chat_script.append(_text_events(FINAL))
    from test_turn_policy_repro import _FakeRequest

    async def go():
        result = {}
        gen = server._run_chat_round_impl(
            _FakeRequest(), body(task(pending_step="")), "openai", result)
        events = []
        while True:
            try:
                # Models deferred HTTP commit then StreamingResponse's
                # different task. No ContextVar token crosses these tasks.
                events.append(await asyncio.create_task(gen.__anext__()))
            except StopAsyncIteration:
                break
        await gen.aclose()
        assert server._TASK_RUN.get() is None
        return result

    assert asyncio.run(go())["text"] == FINAL


# ---------- P05 (lacunas do mapeamento 21/12): identidade trocada,
# revisao paralela e deadline enquanto espera o lock do escopo ----------

def _scope_of(identity: str) -> str:
    import hashlib
    return hashlib.sha256(
        ("gateway-task:" + identity).encode()).hexdigest()


def test_identidade_trocada_nao_bypassa_hold_nao_vaza_estado(gateway_env):
    # Mesmo id de tarefa sob OUTRA identidade = escopo novo: begin
    # proprio (orcamento/recibos zerados). Nao herda o hold de A e
    # NAO limpa o hold de A — o executor original continua travado
    # ate receita explicita.
    held, _ = asyncio.run(_run_round(body(task(writing_uncertain=True))))
    assert held["incomplete"]["reason"] == "verification_required"
    assert held["incomplete"]["side_effect_unknown"] is True

    ledger = server._task_ledger()
    scope_a = _scope_of("executor-task-1")
    assert ledger.has_active(scope_a)

    # executor B com o MESMO task id: escopo isolado, rodada completa
    gateway_env.chat_script.append(_text_events(FINAL))
    other, _ = asyncio.run(_run_round(_tool_body(
        "Work on the disposable file.", user="executor-outro",
        gateway_task=task(pending_step=""))))
    assert not other.get("incomplete"), other.get("incomplete")
    assert len(gateway_env.recorded_chats) == 1
    scope_b = _scope_of("executor-outro")
    assert not ledger.has_active(scope_b)  # B fechou a propria tarefa
    assert ledger.has_active(scope_a)  # hold de A intacto

    # A volta a pedir a MESMA tarefa: hold persiste, nenhuma geracao
    gateway_env.chat_script.append(_text_events(FINAL))
    again, _ = asyncio.run(_run_round(body()))
    assert again["incomplete"]["reason"] == "verification_required"
    assert len(gateway_env.recorded_chats) == 1  # so B chamou o modelo


def test_judge_paralelo_sem_envelope_nao_corrompe_tarefa_ativa(gateway_env):
    # Revisao paralela: o juiz do goal-review chega no MESMO escopo
    # (mesma identidade) SEM envelope enquanto a tarefa tem invoke
    # pendente. O guard para o pedido ANTES de qualquer geracao — o
    # veredito do juiz nao pode passar por cima do estado do executor.
    gateway_env.chat_script.append(_invoke_events("write-1"))
    first, _ = asyncio.run(_run_round(body()))
    assert [c["id"] for c in first["calls"]] == ["write-1"]

    judge = _tool_body("You are now the reviewer. Report the verdict.",
                       user="executor-task-1")
    judge_result, _ = asyncio.run(_run_round(judge))
    assert len(gateway_env.recorded_chats) == 1  # juiz NAO gerou modelo
    assert judge_result["incomplete"]["reason"] == "task_state_required"
    assert judge_result["incomplete"]["task_id"] is None

    # estado intacto: a continuacao legitima com recibo completa
    cont = _continuation_body("Continue the task.")
    cont["user"] = "executor-task-1"
    for message in cont["messages"]:
        for call in message.get("tool_calls") or []:
            call["id"] = "write-1"
        if message.get("role") == "tool":
            message["tool_call_id"] = "write-1"
    cont["gateway_task"] = task(
        pending_step="", last_verified_step="edit-1", verification="executed")
    gateway_env.continue_script.append(_text_events(FINAL))
    final, _ = asyncio.run(_run_round(cont))
    assert final["text"] == FINAL
    assert not final.get("incomplete")


def test_deadline_enquanto_espera_lock_para_sem_gerar(gateway_env):
    # Outro request do MESMO escopo segura o lock; o deadline do relatorio
    # limita a ESPERA na fila (nao a tarefa em si). Estourou: halt alto,
    # zero geracoes, lock do escopo removido e escopo reutilizavel.
    ident = "executor-task-1"
    scope = _scope_of(ident)

    async def hold():
        locks = server.state.setdefault("task_scope_locks", {})
        rec = locks.setdefault(scope, [asyncio.Lock(), 0])
        await rec[0].acquire()
        return rec

    rec = asyncio.run(hold())
    try:
        gateway_env.chat_script.append(_text_events(FINAL))
        result, _ = asyncio.run(_run_round(body(task(deadline_seconds=1))))
        assert len(gateway_env.recorded_chats) == 0
        assert result["incomplete"]["reason"] == "task_lock_timeout"
        assert result["incomplete"]["task_id"] == "task-1"
        assert result["incomplete"]["action"] == "incomplete"
        assert scope not in server.state.get("task_scope_locks", {})
    finally:
        if rec[0].locked():
            rec[0].release()

    # escopo voltou a ser utilizavel: lock novo, tarefa roda ate o fim
    gateway_env.chat_script.append(_text_events(FINAL))
    ok, _ = asyncio.run(_run_round(body(task(pending_step=""))))
    assert ok["text"] == FINAL
    assert not ok.get("incomplete")
