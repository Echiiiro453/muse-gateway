"""Falhas combinadas: transporte falso e três APIs em memória."""
import asyncio
import json

import pytest
from muse.client import MuseError
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import route, body_for, deliver, fragments, after_tool
from test_recuperacao_estabilidade import (
    TransportHarness, _resp, _reset, _chunk, _text_ev, _done_ev, _names, _event_text,
)


@pytest.mark.parametrize("status", [401, 429, 502, 503])
@pytest.mark.parametrize("last", ["reset", "partial", "ok", "exhausted"])
@pytest.mark.parametrize("prior", [None, 401, 503])
def test_transporte_combinado(monkeypatch, status, prior, last):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    script = [[_resp(status)]]
    if prior:
        script.append([_resp(prior)])
    if last == "exhausted":
        script += [[_resp(503)]] * (3 - len(script))
    else:
        script.append({
            "reset": [_reset()],
            "partial": [_chunk(_text_ev("único")), _reset()],
            "ok": [_resp(200), _chunk(_text_ev("único"), _done_ev())],
        }[last])
    h = TransportHarness(script + [[_chunk(_text_ev("duplicado"), _done_ev())]])
    if last in ("reset", "exhausted"):
        with pytest.raises(MuseError) as exc:
            asyncio.run(h.collect_chat())
        assert exc.value.kind == ("outcome_unknown" if last == "reset" else "chat_stream")
    else:
        events = asyncio.run(h.collect_chat())
        assert _event_text(events) == "único"
        assert _names(events)[-1] == ("delta.stream_truncated" if last == "partial"
                                      else "delta.message_done")
    assert len(h.sends) == len(script)


OPENINGS = [
    "Auditoria do projeto: vou ler o código e já trago os achados.",
    "Auditoria rápida, dou uma olhada nos arquivos e te conto.",
    "Análise do gateway - vou inspecionar o código e voltar com evidências.",
    "Revisão do parser: vou conferir os testes.",
    "Vou auditar isso — leio, comparo e resumo em seguida.",
    "Analisando o projeto — agora vou ler o arquivo.",
    "Auditoria do parser—vou ler o arquivo.",
    "Revisando o módulo – conferindo os arquivos.",
    "Beleza, vou rodar os testes.",
    "Tá, vou verificar o código.",
    "Bora conferir os testes agora.",
    "Deixa eu rodar os testes rapidinho.",
]


@pytest.mark.parametrize("opening", OPENINGS)
@pytest.mark.parametrize("width", [1, 9, 512])
@pytest.mark.parametrize("action", ["blocked", "resume"])
def test_intencao_composta(p0, route, opening, width, action):
    blocked = action == "blocked"
    prompt = "Audite em modo somente leitura. Não altere nada." if blocked else "Leia e teste."
    body = body_for(route, prompt)
    call = t._invoke_p0([("step", "read_file")])
    p0.chat_script.append(fragments(opening, width) + (call if blocked else t._DONE_ONLY))
    if not blocked:
        p0.chat_script.append(call)
    text, calls, _ = asyncio.run(deliver(route, body))
    assert calls == ([] if blocked else [("step", "read_file")])
    assert text.strip() == (t.server.TURN_READ_ONLY_NOTE if blocked else "")
    assert len(p0.recorded_chats) == (1 if blocked else 2)
    assert set(t.server.state["pending_invokes"]) == (set() if blocked else {"step"})


@pytest.mark.parametrize("text", [
    "Auditoria concluída — li o código e encontrei dois erros.",
    "Auditoria do projeto: não vou ler o código.",
    "Se quiser, vou ler o código.",
    "A expressão “Bora conferir os testes” é informal.",
    "Análise do gateway: a chamada foi bloqueada.",
    "Revisão do parser — vou precisar de autorização?",
    "Auditoria: o log diz “vou conferir”.",
    "```txt\nBeleza, vou rodar os testes.\n```",
    "Bora é o nome do módulo.",
    "Beleza, vou verificar se você autorizar.",
    "Bora conferir: já conferi, 12 testes passaram.",
    "Auditoria: vou ler isso como aprovação, não como pedido de leitura.",
    "Tá, vou conferir se você permitir.",
    "Auditoria do parser — verificando o log, encontrei a falha.",
])
@pytest.mark.parametrize("width", [1, 512])
def test_preservar_prosa(p0, route, text, width):
    p0.chat_script.append(fragments(text, width) + t._DONE_ONLY)
    out, calls, _ = asyncio.run(deliver(route, body_for(route, "Explique o diagnóstico.")))
    assert out == text and not calls and len(p0.recorded_chats) == 1


def test_promessa_apos_achado(p0, route):
    finding = "O parser falha na linha 7."
    p0.chat_script.extend([fragments(finding + " Bora conferir os testes agora.", 1)
                           + t._DONE_ONLY, t._invoke_p0([("run", "run_tests")])])
    text, calls, _ = asyncio.run(deliver(route, body_for(route, "Rode os testes.")))
    assert text.strip() == finding and calls == [("run", "run_tests")]


@pytest.mark.parametrize("size", [1, 63, 64, 65, 256, 513])
@pytest.mark.parametrize("kind", ["same", "suffix", "replace"])
def test_retomada(p0, route, size, kind):
    prefix = ("Dado útil. " * 50)[:size].rstrip()
    final = {"same": prefix, "suffix": prefix + " Fim.", "replace": "Outro resultado."}[kind]
    p0.chat_script.extend([t._text_events(prefix, "interrupted"), t._text_events(final)])
    text, calls, _ = asyncio.run(deliver(route, body_for(route, "Analise o parser.")))
    assert not calls and len(p0.recorded_chats) == 2
    if kind == "replace" and len(prefix) > 64 and route[1]:
        assert text.startswith(prefix) and text.endswith(final)
        assert text.count("Resposta interrompida") == 1
    else:
        assert text == final


@pytest.mark.parametrize("width", [2, 512])
@pytest.mark.parametrize("tool,receipt,report,valid", [
    ("read_file", "12 passed", "12 testes passaram.", False),
    ("edit_file", "Edição feita.", "Rodei os testes.", False),
    ("read_file", "ok", "Suíte verde.", False),
    ("read_file", "ok", "12/12 testes passaram.", False),
    ("read_file", "ok", "Deu tudo certo: os 12 testes passaram.", False),
    ("run_tests", "1 failed, 11 passed", "Todos os 12 testes passaram.", False),
    ("run_tests", "12 passed, 1 failed", "Suíte verde.", False),
    ("run_tests", "exit code: 1", "12 testes passaram.", False),
    ("run_tests", "timeout", "Todos os testes passaram.", False),
    ("run_tests", "3 passed", "12 testes passaram.", False),
    ("run_tests", "12 passed\nexit code: 1", "12 testes passaram.", False),
    ("run_tests", '{"passed":11,"failed":1,"exit_code":1}', "Suíte verde.", False),
    ("run_tests", '{"passed":11,"failed":0,"exit_code":0}', "12 testes passaram.", False),
    ("run_tests", '{"passed":12,"failed":0,"exit_code":0}', "12 testes passaram.", True),
    ("run_tests", "0 passed, 12 skipped", "12 tests passed.", False),
    ("run_tests", "12 passed", "12 testes passaram.", True),
    ("run_tests", "12 passed", "Rodei os testes.", True),
    ("run_tests", "11 passed, 1 failed", "Rodei os testes. Um falhou.", True),
    ("run_tests", "11 passed, 1 failed", "Rodei os testes. Todos os testes passaram.", False),
    ("run_tests", "timeout", "Não consegui confirmar a execução.", True),
    ("run_tests", "11 passed, 1 failed", "11 testes passaram. Um falhou.", True),
    ("run_tests", "11 passed, 1 failed", "Todos os 11 testes passaram.", False),
    ("run_tests", "11 passed, 1 failed", "11/12 testes passaram.", True),
    ("run_tests", "11 passed, 1 failed", "11/30 testes passaram.", False),
    ("run_tests", "12 passed", "12/24 testes passaram.", False),
    ("run_tests", "12 passed", "12/12 testes passaram.", True),
    ("run_tests", "12 passed, 2 skipped", "Todos os 12 testes passaram.", False),
    ("run_tests", "12 passed, 2 skipped", "12 testes passaram. Dois foram ignorados.", True),
    ("run_tests", "12 passed", "Rodei 70 testes.", False),
    ("run_tests", "timeout", "Tentei rodar os testes, mas parou em `ModuleNotFoundError: requests`.", True),
    ("run_tests", "Permission denied", "Não rodei os testes: a permissão foi negada antes da coleta.", True),
    ("read_file", "ok", "Log que você enviou: ‘12 testes passaram.’ Não confirmei essa execução.", True),
    ("read_file", "ok", "No relatório: 12/12 testes passaram.", True),
    ("read_file", "ok", "Se a suíte ficar verde, aviso.", True),
    ("read_file", "ok", "O log diz: “Suíte verde.”", True),
    ("read_file", "ok", "Não executei os testes.", True),
    ("read_file", "ok", "```txt\nSuíte verde.\n```", True),
])
def test_comprovacao(p0, route, tool, receipt, report, valid, width):
    async def scenario():
        events = fragments(report, width) + t._DONE_ONLY
        body = await after_tool(p0, route, events, tool, receipt)
        return await deliver(route, body)
    out, calls, _ = asyncio.run(scenario())
    assert not calls
    if valid:
        assert out == report
    else:
        assert report not in out and "[gateway]" in out
        if report.startswith("Rodei os testes. Todos"):
            assert out.startswith("Rodei os testes.") and "Todos os testes passaram" not in out


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("other,receipt,expected", [
    ("read_file", "1 failed", True),
    ("run_tests", "1 failed", False),
    ("run_tests", "Erro: permissão negada.", False),
    ("run_tests", "2 passed", True),
])
def test_lote_correlacionado(p0, route, reverse, other, receipt, expected):
    async def scenario():
        body = body_for(route, "Leia e rode os testes.")
        pair = [("a", "run_tests"), ("b", other)]
        p0.chat_script.append(t._invoke_p0(pair))
        text, calls, rid = await deliver(route, body)
        assert calls == pair
        results = [("a", "3 passed"), ("b", receipt)]
        if reverse:
            results.reverse()
        t._return_p0(route[0], body, text, calls, rid, results)
        p0.continue_script.append(t._text_events("Todos os testes passaram."))
        return await deliver(route, body)
    out, calls, _ = asyncio.run(scenario())
    assert not calls
    if expected:
        assert out == "Todos os testes passaram."
    else:
        assert "[gateway]" in out and "Todos os testes passaram" not in out


@pytest.mark.parametrize("second", ["3 passed", "2 passed", "sem resumo"])
@pytest.mark.parametrize("report", ["6 testes passaram.", "Rodei 6 testes.", "Todos os 99 testes passaram."])
def test_total_inventado(p0, route, second, report):
    async def scenario():
        body = body_for(route, "Rode as duas suítes.")
        pair = [("a", "run_tests"), ("b", "run_tests")]
        p0.chat_script.append(t._invoke_p0(pair))
        text, calls, rid = await deliver(route, body)
        assert calls == pair
        t._return_p0(route[0], body, text, calls, rid, [("b", second), ("a", "3 passed")])
        p0.continue_script.append(fragments(report, 1) + t._DONE_ONLY)
        return await deliver(route, body)
    out, calls, _ = asyncio.run(scenario())
    assert not calls and "[gateway]" in out and report not in out


def invoke(ident, name, args):
    events = t._invoke_p0([(ident, name)])
    events[0]["payload"]["params_json"] = json.dumps(args)
    return events


@pytest.mark.parametrize("tool", ["read_file", "edit_file", "run_tests"])
@pytest.mark.parametrize("case", ["same_error", "different_error", "success",
                                   "changed_args", "changed_tool", "same_error_nudge"])
def test_progresso(p0, route, tool, case):
    async def scenario():
        body = body_for(route, "Leia, corrija e rode os testes.")
        args = {"path": "x.py", "line": 1}

        async def step():
            chunks = await t._post_p0(route[0], body)
            parts, calls, _, rid = t._public_p0(*route, chunks, expected_args=args)
            return "".join(parts), calls, rid

        p0.chat_script.append(invoke("a", tool, args))
        for i, ident in enumerate(("a", "b")):
            text, calls, rid = await step()
            assert calls == [(ident, tool)]
            receipt = "Erro: permissão negada."
            if i and case == "success":
                receipt = "Concluído."
            if i and case == "different_error":
                receipt = "Erro: arquivo não encontrado."
            t._return_p0(route[0], body, text, calls, rid, [(ident, receipt)], expected_args=args)
            if not i:
                p0.continue_script.append(invoke("b", tool, dict(reversed(list(args.items())))))
        target = ("read_file" if tool != "read_file" else "run_tests") if case == "changed_tool" else tool
        if case == "changed_args":
            args["line"] = 2
        events = invoke("c", target, args)
        if case == "same_error_nudge":
            p0.continue_script.append(t._text_events("Vou verificar."))
            p0.chat_script.append(events)
        else:
            p0.continue_script.append(events)
        out, calls, _ = await step()
        if case.startswith("same_error"):
            assert not calls and "sem progresso" in out.lower()
            assert not t.server.state["pending_invokes"]
        else:
            assert calls == [("c", target)]
    asyncio.run(scenario())
