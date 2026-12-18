"""Unit tests for muse.turn_policy.

Covers the 15 decision cases from the recovery guide, detect_promise rules,
pick_best validity ranking, Attempt immutability, priority ordering, and
the recovery budget boundary.
"""

from dataclasses import FrozenInstanceError, replace
import pytest

from muse.turn_policy import Attempt, decide, detect_promise, pick_best


def _simulate(*attempts: Attempt) -> list[str]:
    actions: list[str] = []
    for used, attempt in enumerate(attempts):
        action, _reason = decide(attempt, used)
        actions.append(action)
        if action != "recover":
            break
    return actions


def test_guide_15_decision_cases() -> None:
    p = Attempt(text="Vou rodar os testes.", tools_available=True)
    ok = Attempt(text="12 testes passaram.", saw_tool_result=True, tools_available=True)
    chamada = Attempt(tool_calls=1, tools_available=True)
    parcial = Attempt(text="Resultado parcial. " * 40, status="interrupted", tools_available=True)
    longa = Attempt(text="Li o arquivo. " * 40 + "Agora vou testar.", tools_available=True)
    # Guide uses falta_prova=True here; modeled via optional claims_result=True
    # with saw_tool_result=False and tools_available=True.
    falta_prova = Attempt(
        text="12 testes passaram.",
        tools_available=True,
        saw_tool_result=False,
        claims_result=True,
    )

    cases = [
        ((p, p, chamada), ["recover", "recover", "forward"]),
        ((p, p, p), ["recover", "recover", "incomplete"]),
        ((ok,), ["deliver"]),
        ((longa, chamada), ["recover", "forward"]),
        ((p, parcial, ok), ["recover", "recover", "deliver"]),
        ((falta_prova, chamada), ["recover", "forward"]),
        ((Attempt(text="Preciso de acesso.", blocked=True),), ["blocked"]),
        ((Attempt(client_gone=True),), ["cancel"]),
        ((Attempt(writing_uncertain=True),), ["verify_state"]),
        ((Attempt(in_progress=True),), ["wait"]),
        ((Attempt(saw_media=True),), ["deliver"]),
        ((Attempt(tool_calls=2),), ["forward"]),
        ((Attempt(truncated=True),), ["incomplete"]),
        ((Attempt(text="   "), ok), ["recover", "deliver"]),
        ((Attempt(text="Vou viajar amanhã.", tools_available=False),), ["deliver"]),
    ]

    for number, (inputs, expected) in enumerate(cases, 1):
        got = _simulate(*inputs)
        assert got == expected, f"Case {number}: expected {expected}, got {got}"


def test_priority_order_with_overlapping_flags() -> None:
    # client_gone/cancelled beats everything else.
    a = Attempt(
        client_gone=True,
        writing_uncertain=True,
        tool_calls=1,
        in_progress=True,
        blocked=True,
    )
    assert decide(a, 0)[0] == "cancel"
    assert decide(Attempt(status="cancelled", writing_uncertain=True), 0)[0] == "cancel"
    assert decide(Attempt(status="canceled", tool_calls=2), 0)[0] == "cancel"

    # writing_uncertain beats tool_calls/in_progress/blocked.
    b = Attempt(writing_uncertain=True, tool_calls=1, in_progress=True, blocked=True)
    assert decide(b, 0)[0] == "verify_state"

    # tool_calls beats in_progress/blocked/truncated.
    c = Attempt(tool_calls=1, in_progress=True, blocked=True, truncated=True)
    assert decide(c, 0)[0] == "forward"

    # in_progress beats blocked/truncated.
    d = Attempt(in_progress=True, blocked=True, truncated=True)
    assert decide(d, 0)[0] == "wait"

    # blocked beats truncated/failed.
    e = Attempt(blocked=True, truncated=True, status="failed")
    assert decide(e, 0)[0] == "blocked"

    # truncated or non-completed/interrupted status -> incomplete.
    assert decide(Attempt(text="ok", truncated=True), 0)[0] == "incomplete"
    assert decide(Attempt(text="ok", status="failed"), 0)[0] == "incomplete"


def test_budget_boundary_and_short_valid_delivery() -> None:
    promise = Attempt(text="Vou rodar os testes.", tools_available=True)
    assert decide(promise, 0)[0] == "recover"
    assert decide(promise, 1)[0] == "recover"
    action, reason = decide(promise, 2)
    assert action == "incomplete"
    assert "orcamento" in reason

    short_ok = Attempt(text="12 testes passaram.", saw_tool_result=True, tools_available=True)
    assert decide(short_ok, 0)[0] == "deliver"
    assert decide(short_ok, 2)[0] == "deliver"

    # With saw_tool_result=True, a promise phrase is not pending.
    after_tool = Attempt(
        text="Vou conferir o log agora.",
        tools_available=True,
        saw_tool_result=True,
    )
    assert decide(after_tool, 0)[0] == "deliver"

    # Without tools_available, a promise phrase delivers normally.
    no_tools = Attempt(text="Vou rodar os testes.", tools_available=False)
    assert decide(no_tools, 0)[0] == "deliver"


def test_detect_promise_cases() -> None:
    # Long text (548+ chars) ending with a promise.
    long_text = ("Li o arquivo de configuracao e revisei os logs. " * 11) + "Agora vou executar os testes."
    assert len(long_text) >= 548
    assert detect_promise(long_text) is True

    # Result claim -> False.
    assert detect_promise("12 testes passaram.") is False
    assert detect_promise("Tudo pronto, erros: 0.") is False
    assert detect_promise("Aplicado com sucesso.") is False
    assert detect_promise("Concluído.") is False
    assert detect_promise("Corrigido.") is False

    # Code fences and quoted spans stripped before analysis.
    assert detect_promise("Exemplo:\n```\nVou rodar os testes.\n```") is False
    assert detect_promise('O log disse "Vou rodar os testes."') is False
    assert detect_promise("Use o comando `vou rodar`.") is False
    assert detect_promise("Ele disse 'Vou conferir tudo.'") is False

    # Interrogative -> False.
    assert detect_promise("Vou rodar os testes?") is False
    assert detect_promise("Quer que eu verifique?") is False

    # Explicit promises (PT/EN, including accents).
    assert detect_promise("Primeiro vou ler o arquivo.") is True
    assert detect_promise("First, let me check the logs.") is True
    assert detect_promise("I'll inspect the file.") is True
    assert detect_promise("Começando a análise agora.") is True
    assert detect_promise("Verificando o status do servidor.") is True
    assert detect_promise("Deixa eu conferir isso.") is True

    # Promise followed by verified result -> last sentence wins -> False.
    assert detect_promise("Vou conferir. Conferi e os 12 testes passaram.") is False

    # Everyday verbs excluded.
    assert detect_promise("Vou viajar amanhã.") is False
    assert detect_promise("Vou dormir agora.") is False


def test_pick_best_validity_and_length_tiebreak() -> None:
    empty = Attempt(text="")
    interrupted_long = Attempt(text="Parcial. " * 40, status="interrupted", tools_available=True)
    truncated_long = Attempt(text="Trunc. " * 40, truncated=True, tools_available=True)
    promise_long = Attempt(text="Vou rodar os testes. " * 10, tools_available=True)
    ok_short = Attempt(text="12 testes passaram.", saw_tool_result=True, tools_available=True)
    ok_longer = Attempt(
        text="Todos os 12 testes passaram sem erros.",
        saw_tool_result=True,
        tools_available=True,
    )

    # cur=None returns new.
    assert pick_best(None, empty) is empty

    # Valid complete beats longer interrupted/truncated/promise.
    assert pick_best(interrupted_long, ok_short) is ok_short
    assert pick_best(ok_short, interrupted_long) is ok_short
    assert pick_best(truncated_long, ok_short) is ok_short
    assert pick_best(promise_long, ok_short) is ok_short

    # Complete with promise beats longer interrupted/empty.
    assert pick_best(interrupted_long, Attempt(text="Vou testar.", tools_available=True)) != interrupted_long
    assert pick_best(empty, interrupted_long) is interrupted_long

    # Same validity: replaces only when strictly longer.
    assert pick_best(ok_short, ok_longer) is ok_longer
    assert pick_best(ok_longer, ok_short) is ok_longer
    ok_same_len = replace(ok_short, text="12 testes ok mesmo!")
    assert pick_best(ok_short, ok_same_len) is ok_short

    # Atomic attempt preservation (never mixes status and text).
    chosen = pick_best(interrupted_long, ok_short)
    assert chosen.status == "completed"
    assert chosen.text == ok_short.text


def test_attempt_immutability() -> None:
    a = Attempt(text="ok", saw_tool_result=True)
    with pytest.raises(FrozenInstanceError):
        a.text = "mutado"  # type: ignore[misc]

    kept = pick_best(a, Attempt(text="hi", status="interrupted"))
    assert kept is a
