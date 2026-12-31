import asyncio
import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import route, deliver, fragments


FINDING = ("Identifiquei: Sonic 1 v1.0.0/v2.1.1/v4.0.6(build 254)/v5.0.0(build 257), "
           "Sonic 2 build 245, Sonic CD build 132 e mod v3.8.1, Mania Android Files, "
           "Sonic 4 I/II com OBB, Advance e Mania PSP.")
COPY = "Vou copiar para uma estrutura nova `org-rsdk/Mobile/` + integrar no `play-rsdk/` e na biblioteca `RSDK/`, só cópia."
RESUME = "Retomando em lotes menores, só cópia, sem tocar no iOS da Sega que está baixando."


async def run(p0, route, answer, width, more, receipt="Inventário concluído."):
    body = t._request_p0(*route, "Organize os arquivos. Faça só cópias sem alterar originais.", ["shell"])
    p0.chat_script.append(t._invoke_p0([("scan", "shell")]))
    text, calls, rid = await deliver(route, body)
    assert calls == [("scan", "shell")]
    t._return_p0(route[0], body, text, calls, rid, [("scan", receipt)])
    p0.continue_script.append(fragments(answer, width) + t._DONE_ONLY)
    p0.chat_script.extend(more)
    text, calls, _ = await deliver(route, body)
    return text, calls


@pytest.mark.parametrize("width", [1, 17, 4096])
@pytest.mark.parametrize("promise", [COPY, RESUME, "Vou copiar `dados.zip` para `nova/`.",
                                    "Copiando os arquivos em lotes menores.",
                                    "Agora vou organizar os arquivos por versão."])
def test_recuperar(p0, route, promise, width):
    answer = FINDING + " " + promise
    text, calls = asyncio.run(run(p0, route, answer, width, [t._invoke_p0([("next", "shell")])]))
    assert calls == [("next", "shell")]
    assert text.strip() == FINDING


@pytest.mark.parametrize("tail", ["Copiei os arquivos em lotes menores.",
                                  "Retomando em lotes menores, concluí a cópia.",
                                  "Quando terminar de baixar, me chama que faço a etapa iOS.",
                                  "Não vou copiar os arquivos.",
                                  "Vou copiar os arquivos se você autorizar.",
                                  "“Vou copiar os arquivos.”",
                                  "Se aprovar, vou copiar os arquivos.",
                                  "Copiando `a.py` para `b.py`, validei 12 hashes; nenhum divergiu.",
                                  "Copiando `a.py`, terminei e conferi.",
                                  "Copiando os arquivos, encontrei dois erros."])
def test_preservar(p0, route, tail):
    answer = FINDING + " " + tail
    text, calls = asyncio.run(run(p0, route, answer, 1, []))
    assert not calls and text == answer and len(p0.recorded_chats) == 1


@pytest.mark.parametrize("retry", [COPY, RESUME, "Vou copiar `dados.zip` para `nova/`."])
def test_esgotamento(p0, route, retry):
    text, calls = asyncio.run(run(p0, route, FINDING + " " + COPY, 1,
                                  [t._text_events(retry), t._text_events(retry)]))
    assert not calls and len(p0.recorded_chats) == 3
    assert text.count(FINDING) == 1 and text.count(t.server.TURN_INCOMPLETE_NOTE) == 1
    assert COPY not in text and retry not in text


@pytest.mark.parametrize("receipt", ["Timeout: comando interrompido", "Command timed out after 120 seconds",
                                     "Erro: tempo limite excedido", "outcome_unknown"])
def test_sem_reenvio(p0, route, receipt):
    text, calls = asyncio.run(run(p0, route, FINDING + " " + COPY, 1,
                                  [t._invoke_p0([("retry", "shell")])], receipt))
    assert not calls and len(p0.recorded_chats) == 1
    assert text.count(FINDING) == 1 and COPY not in text
    assert "[gateway]" in text and "destino" in text


@pytest.mark.parametrize("retry", [FINDING, FINDING + " " + COPY,
                                    "**Identifiquei:** " + FINDING.split(": ", 1)[1].replace(", ", ",\n")])
@pytest.mark.parametrize("finish", ["tool", "exhaust"])
def test_achado_repetido_nao_resolve_promessa(p0, route, retry, finish):
    last = t._invoke_p0([("next", "shell")]) if finish == "tool" else t._text_events(retry)
    text, calls = asyncio.run(run(p0, route, FINDING + " " + COPY, 1,
                                  [t._text_events(retry), last]))
    assert len(p0.recorded_chats) == 3
    assert text.count(FINDING) == 1 and COPY not in text
    if finish == "tool":
        assert calls == [("next", "shell")]
    else:
        assert not calls and text.count(t.server.TURN_INCOMPLETE_NOTE) == 1


@pytest.mark.parametrize("retry", [COPY, FINDING + " " + COPY, RESUME])
def test_nudge_com_texto_e_chamada(p0, route, retry):
    events = fragments(retry, 1) + t._invoke_p0([("next", "shell")])
    text, calls = asyncio.run(run(p0, route, FINDING + " " + COPY, 1, [events]))
    assert calls == [("next", "shell")] and text.strip() == FINDING


@pytest.mark.parametrize("claim", ["Cópias principais prontas.", "Copiei os arquivos para a pasta nova.",
                                   "Cópia concluída.", "Já copiei tudo."])
def test_sucesso_sem_chamada(p0, route, claim):
    text, calls = asyncio.run(run(p0, route, FINDING + " " + COPY, 1,
                                  [t._text_events(claim), t._invoke_p0([("retry", "shell")])]))
    assert not calls and len(p0.recorded_chats) == 2
    assert text.count(FINDING) == 1 and COPY not in text and claim not in text
    assert "[gateway]" in text and "destino" in text
