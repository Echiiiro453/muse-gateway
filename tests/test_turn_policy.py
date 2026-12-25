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


def test_pt_dev_step_after_completed_edit() -> None:
    for text in (
        "Cliente corrigido. Criando `tests/test_client_open_session.py` "
        "com fake no padrão do `test_commentary.py` "
        "(broadcast simulado para todos os waiters).",
        "Helper de drain inserido. Agora ligando no `open_session`: "
        "waiter antes do stream/cancel, drain após o subscribe, "
        "cleanup em `finally`.",
        "Criando tests/test_api.py.",
        "Adicionando testes para reproduzir as falhas.",
        "Agora, executando a suíte.",
        "Rodando `pytest -q`.",
    ):
        assert detect_promise(text), text
        a = Attempt(text=text, tools_available=True)
        assert decide(a, 0) == ("recover", "pending_promise")
        assert decide(a, 1) == ("recover", "pending_promise")
        assert decide(a, 2)[0] == "incomplete"


def test_pt_dev_step_preserves_results_and_control_flow() -> None:
    for text in (
        "Cliente corrigido. Criei o arquivo.",
        "Criando `a.py`. Pronto, 12 testes passaram.",
        "Rodando a suíte, 12 passaram.",
        "Rodando a suíte, 2 falhas.",
        "Rodando `pytest`: 2 failed.",
        "Criando um arquivo, você resolve o problema.",
        "Criando filhos dá trabalho.",
        "Criando `a.py`?",
        "O log mostra `Criando testes`.",
        'Ele disse "Criando testes."',
        "Exemplo:\n```\nCriando testes.\n```",
    ):
        assert not detect_promise(text), text
    text = "Cliente corrigido. Criando `tests/test_client.py`."
    assert decide(Attempt(text=text), 0)[0] == "deliver"
    for flags, expected in (
        ({"tool_calls": 1}, "forward"),
        ({"in_progress": True}, "wait"),
        ({"writing_uncertain": True}, "verify_state"),
        ({"client_gone": True}, "cancel"),
        ({"status": "cancelled"}, "cancel"),
    ):
        a = Attempt(text=text, tools_available=True, **flags)
        assert decide(a, 0)[0] == expected


def test_pt_dev_step_rejects_final_reports_and_explanations() -> None:
    # Gerund adjunct + main clause, explanatory sentences, colon reports and
    # version numbers are deliveries, not pending announcements.
    for text in (
        "Editando `server.py`, mantive o comportamento anterior.",
        "Criando `test_client.py`, cobri os casos de borda.",
        "Aplicando o patch, corrigi a regressão.",
        "Rodando pytest, confirmei que está verde.",
        "Integrando `helper` ao cliente, o fluxo ficou completo.",
        "Rodando a suíte, o tempo total cai pela metade.",
        "Escrevendo testes, a cobertura aumenta sem custo de manutenção.",
        "Rodando `ls` lista os arquivos do diretório.",
        "Escrevendo `print` sem parênteses gera erro de sintaxe.",
        "Rodando 3.12 em produção, o serviço usa a sintaxe nova.",
        "Editando `server.py`: adicionei a validação.",
        "Rodando `pytest`: lista os testes.",
        "Rodando a suíte de testes demora dois minutos.",
        "Criando testes de integração aumenta a cobertura.",
        "Editando `server.py` com cuidado evita regressões.",
        "Aplicando o patch em produção corrige o bug.",
        "Criando `a.py`, editando `b.py` foi o que fiz.",
        "Editando `x.py`: é assim que funciona.",
        "Editando `x.py`: integrei o helper.",
        "Editando `server.py`: o fluxo cai pela metade.",
    ):
        assert not detect_promise(text), text
        a = Attempt(text=text, tools_available=True)
        assert decide(a, 0)[0] == "deliver"


def test_pt_dev_step_accepts_more_gerunds_and_comma_lists() -> None:
    for text in (
        "Criando `a.py` como você pediu.",
        "Testando a suíte.",
        "Atualizando `docs/PENDENCIAS.md`.",
        "Salvando o arquivo `saida.json`.",
        "Criando `a.py`, editando `b.py` e rodando `pytest -q`.",
        "Criando `a.py` agora.",
        "Agora rodando a suíte completa.",
        "Criando testes novos.",
        "Testando os testes focais.",
        "Rodando pytest novamente.",
        "Criando o arquivo novo.",
        "Rodando os testes unitários.",
        "Criando `a.py` (com fake).",
        "Criando `a.py` — com fake.",
        "Corrigindo `client.py` agora.",
        "Criando `a.py`, depois editando `b.py`.",
        "Criando `a.py`: helper que usa fake.",
        "Rodando `pytest`: o comando passa a rodar em CI.",
        "Criando `a.py`: o cliente tem timeout novo.",
    ):
        assert detect_promise(text), text
        assert decide(Attempt(text=text, tools_available=True), 0) == (
            "recover", "pending_promise")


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


def test_pick_best_overflow_penalized_below_clean_same_level() -> None:
    # P6: antes, empate de score decidia por comprimento e o prefixo
    # longo com overflow vencia a recuperacao limpa curta (fail-closed
    # no review, mas custava a entrega valida). Agora overflow pontua
    # meio ponto abaixo do mesmo nivel limpo.
    clean_short = Attempt(text="12 testes passaram.",
                          saw_tool_result=True, tools_available=True)
    overflow_long = Attempt(text="Parcial longo. " * 40,
                            saw_tool_result=True, tools_available=True,
                            overflow=True)
    # (a) limpa curta vence overflow longa, nas duas ordens.
    assert pick_best(overflow_long, clean_short) is clean_short
    assert pick_best(clean_short, overflow_long) is clean_short
    # Idem no nivel 1: interrompida limpa vence interrompida overflow.
    clean_cut = Attempt(text="Parcial.", status="interrupted")
    overflow_cut = Attempt(text="Parcial. " * 40,
                           status="interrupted", overflow=True)
    assert pick_best(overflow_cut, clean_cut) is clean_cut
    assert pick_best(clean_cut, overflow_cut) is clean_cut
    # (b) sem candidata limpa, overflow continua selecionavel (R1 nao
    # regride: quem barra o veredito e a camada de review, nao o
    # pick_best) — inclusive contra vazia e contra nivel inferior.
    assert pick_best(Attempt(), overflow_long) is overflow_long
    assert pick_best(None, overflow_long) is overflow_long
    promise = Attempt(text="Vou rodar os testes.", tools_available=True)
    assert pick_best(promise, overflow_long) is overflow_long
    # (c) status nao-completed continua penalizado como antes: limpa
    # completa vence interrompida longa mesmo sem overflow envolvido,
    # e interrompida com overflow nao sobe de nivel.
    interrupted_long = Attempt(text="Parcial. " * 40,
                               status="interrupted",
                               tools_available=True)
    assert pick_best(interrupted_long, clean_short) is clean_short
    assert pick_best(overflow_cut, clean_short) is clean_short


def test_attempt_immutability() -> None:
    a = Attempt(text="ok", saw_tool_result=True)
    with pytest.raises(FrozenInstanceError):
        a.text = "mutado"  # type: ignore[misc]

    kept = pick_best(a, Attempt(text="hi", status="interrupted"))
    assert kept is a


def test_tabela_n03_casos_literais() -> None:
    """N03 (review R8): travar a tabela de casos da missão, linha a linha,
    sobre detect_promise/decide — sem depender de um único literal."""
    # Resultados encerram: substantivos femininos, passado e plural não
    # são anúncio de ação pendente.
    for resultado in (
        "Conferência concluída.",
        "Conferência finalizada com 2 avisos.",
        "Verificação concluída.",
        "Verifiquei o arquivo e corrigi 2 erros.",
        "Checagem finalizada.",
        "12 testes passaram.",
        "Vou te explicar o resultado: os 12 testes passaram.",
    ):
        assert detect_promise(resultado) is False, resultado

    # Promessa pendente e ação em andamento continuam pendentes; a
    # segunda sentença manda em texto de duas frases.
    for pendente in (
        "Vou conferir se os testes passaram.",
        "Conferindo os arquivos agora.",
        "Vou verificar.",
        "Verificação concluída. Agora vou testar a instalação.",
        "I'll check the file.",
    ):
        assert detect_promise(pendente) is True, pendente

    # Pergunta não autoriza; fala citada não é intenção do assistente;
    # passado em inglês é evidência, não promessa.
    assert detect_promise("Quer que eu confira?") is False
    assert detect_promise('O log disse "Vou conferir os arquivos."') is False
    assert detect_promise("I checked the file.") is False

    # Fluxo: entrega concluída após os dois pontos com tool result
    # continua deliver — a frase de promessa não consome geração extra.
    ok = Attempt(text="Vou te explicar o resultado: os 12 testes passaram.",
                 saw_tool_result=True, tools_available=True)
    assert _simulate(ok) == ["deliver"]
    # Fluxo: resultado com avisos preservados entrega do mesmo jeito.
    avisos = Attempt(text="Conferência finalizada com 2 avisos.",
                     saw_tool_result=True, tools_available=True)
    assert _simulate(avisos) == ["deliver"]
