"""Cópias, lotes e timeout em continuações. ASGI local, sem Shell ou Muse real."""
import asyncio

import pytest

import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import route, deliver, fragments

TASK = "Organize os arquivos por versão. Copie os lotes e escreva índices e relatórios."
FOUND = "Identifiquei o conjunto 1 v1.0.0/v2.1.1 e o conjunto 2 build 245."
COPY = "Vou copiar para uma estrutura nova `saida/Mobile/` + integrar no `catalogo/` e na biblioteca `dados/`, só cópia."
NEXT = "Agora os índices e relatórios pra você achar tudo depois."
BATCH = "Retomando em lotes menores, só cópia."
LIMIT = "Parei porque a cópia anterior estourou o tempo limite."
TIMEOUT = "partial output\n<bash_metadata>\nbash tool terminated command after exceeding timeout 120000 ms\n</bash_metadata>"


async def setup(p0, route, value="Arquivos identificados.", name="bash", prompt=TASK):
    body = t._request_p0(*route, prompt, ["bash", "read_file", "write_file"])
    p0.chat_script.append(t._invoke_p0([("before", name)]))
    output, calls, rid = await deliver(route, body)
    assert calls == [("before", name)]
    t._return_p0(route[0], body, output, calls, rid, [("before", value)])
    return body


@pytest.mark.parametrize("width", [1, 17, 1024])
@pytest.mark.parametrize("direct", [False, True])
@pytest.mark.parametrize("prefix,announcement,keep", [
    (FOUND, COPY, ""),
    ("", "Vou copiar os arquivos.", ""),
    ("Cópias principais prontas.", NEXT, ""),
    ("", BATCH, ""),
    (LIMIT, "Retomando em lotes menores, só cópia, sem tocar no arquivo que está baixando.",
     "Retomando em lotes menores, só cópia, sem tocar no arquivo que está baixando."),
    ("", "Copiando os arquivos em lotes menores.", ""),
])
def test_apos_ferramenta(p0, route, width, direct, prefix, announcement, keep):
    async def run():
        body = await setup(p0, route)
        act = t._invoke_p0([("next", "read_file")])
        text = (prefix + " " + announcement).strip()
        p0.continue_script.append(fragments(text, width) + (act if direct else t._DONE_ONLY))
        if not direct:
            p0.chat_script.append(act)
        return await deliver(route, body)

    visible, calls, _ = asyncio.run(run())
    assert calls == [("next", "read_file")]
    assert visible.strip() == (prefix + " " + keep).strip()
    assert len(p0.recorded_chats) == (1 if direct else 2)
    assert len(p0.recorded_continues) == 1
    assert set(t.server.state["pending_invokes"]) == {"next"}


@pytest.mark.parametrize("answer", [
    "Cópias principais prontas. Agora os índices e relatórios estão prontos.",
    "Retomando em lotes menores, consegui copiar tudo.",
    "Vou copiar os arquivos se você quiser.",
    "Os arquivos ainda não têm identificação segura. O download está em andamento.",
    "Posso copiar os arquivos?",
    "A frase “Vou copiar os arquivos.” é um exemplo.",
    "O arquivo continua em download. Quando terminar de baixar, me chama.",
    "Não vou copiar os arquivos.",
    "Copiando os arquivos, encontrei uma falha de permissão.",
    "Agora os índices e relatórios estão em `saida/INDEX.txt`.",
    "O log diz:\n```txt\nRetomando em lotes menores.\n```",
    "Retomando a explicação sobre os lotes menores.",
])
def test_relato_ou_bloqueio(p0, route, answer):
    async def run():
        body = await setup(p0, route)
        p0.continue_script.append(fragments(answer, 1) + t._DONE_ONLY)
        return await deliver(route, body)

    visible, calls, _ = asyncio.run(run())
    assert (visible, calls, len(p0.recorded_chats)) == (answer, [], 1)


def test_sem_continuacao(p0, route):
    body = t._request_p0(*route, "Qual é a próxima etapa?", ["read_file"])
    p0.chat_script.append(t._text_events(NEXT))
    visible, calls, _ = asyncio.run(deliver(route, body))
    assert (visible, calls, len(p0.recorded_chats)) == (NEXT, [], 1)


def test_limite_de_retomadas(p0, route):
    async def run():
        body = await setup(p0, route)
        p0.continue_script.append(t._text_events(BATCH))
        p0.chat_script.extend([t._text_events(NEXT), t._text_events(BATCH)])
        return await deliver(route, body)

    visible, calls, _ = asyncio.run(run())
    assert not calls and len(p0.recorded_chats) == 3
    assert visible.strip() == t.server.TURN_INCOMPLETE_NOTE
    assert not t.server.state["pending_invokes"]


@pytest.mark.parametrize("direct", [True, False])
@pytest.mark.parametrize("receipt", [TIMEOUT, "Command timed out after 120 seconds", "Erro: tempo limite excedido"])
def test_nao_repetir_shell_apos_timeout(p0, route, direct, receipt):
    async def run():
        body = await setup(p0, route, value=receipt)
        repeat = t._invoke_p0([("again", "bash")])
        p0.continue_script.append(repeat if direct else t._text_events("Vou verificar."))
        if not direct:
            p0.chat_script.append(repeat)
        return await deliver(route, body)

    visible, calls, _ = asyncio.run(run())
    assert not calls and not t.server.state["pending_invokes"]
    assert "tempo limite" in visible.lower()
    assert "confira" in visible.lower()


def test_timeout_conferir_destino(p0, route):
    async def run():
        body = await setup(p0, route, value=TIMEOUT)
        p0.continue_script.append(t._text_events(LIMIT + " " + BATCH))
        p0.chat_script.append(t._invoke_p0([("check", "read_file")]))
        return await deliver(route, body)

    visible, calls, _ = asyncio.run(run())
    assert calls == [("check", "read_file")]
    assert visible.strip() == LIMIT
    assert "tempo limite" in p0.recorded_chats[-1]["prompt"].lower()
    assert len(p0.recorded_chats) == 2


@pytest.mark.parametrize("name,value", [
    ("read_file", "Timeout"),
    ("bash", "timeout=30\n12 passed"),
    ("bash", "Arquivo gerado."),
])
def test_sem_timeout_confirmado_de_escrita(p0, route, name, value):
    async def run():
        body = await setup(p0, route, value=value, name=name)
        p0.continue_script.append(t._invoke_p0([("next", name)]))
        return await deliver(route, body)

    _, calls, _ = asyncio.run(run())
    assert calls == [("next", name)]


@pytest.mark.parametrize("same", [False, True])
def test_bash_com_argumentos(p0, route, same):
    from test_auditoria_final_muse import invoke, step

    async def run():
        body = t._request_p0(*route, TASK, ["bash"])
        args = {"command": "simulated-copy", "workdir": "work", "timeout": 1000,
                "description": "Primeiro lote"}
        p0.chat_script.append(invoke("first", "bash", args))
        text, calls, rid = await step(route, body, args)
        assert calls == [("first", "bash")]
        t._return_p0(route[0], body, text, calls, rid, [("first", TIMEOUT)],
                     expected_args=args)
        new = dict(args, timeout=2000, description="Outra descrição")
        if not same:
            new["command"] = "simulated-inspection"
        p0.continue_script.append(invoke("next", "bash", new))
        return await step(route, body, new)

    out, calls, _ = asyncio.run(run())
    if same:
        assert not calls and "tempo limite" in out.lower()
        assert t.server._TURN_POLICY["timeout_replays_blocked"] == 1
        assert not t.server.state["pending_invokes"]
    else:
        assert calls == [("next", "bash")]


def test_retomada_em_lotes_ate_entrega(p0, route):
    async def run():
        body = await setup(p0, route)
        p0.continue_script.append(fragments("Cópias prontas. " + NEXT, 1) + t._DONE_ONLY)
        p0.chat_script.append(t._invoke_p0([("index", "write_file")]))
        text, calls, rid = await deliver(route, body)
        assert calls == [("index", "write_file")] and text.strip() == "Cópias prontas."
        t._return_p0(route[0], body, text, calls, rid, [("index", "Índice escrito.")])
        p0.continue_script.append(t._text_events("Índice escrito."))
        return await deliver(route, body)

    out, calls, _ = asyncio.run(run())
    assert out == "Índice escrito." and not calls
    assert not t.server.state["pending_invokes"]
    assert len(p0.recorded_chats) == len(p0.recorded_continues) == 2
    assert t.server._TURN_POLICY["file_step_recoveries"] == 1


@pytest.mark.parametrize("mode", ["observe", "legacy"])
@pytest.mark.parametrize("prefix", ["", (FOUND + " ") * 10], ids=["curto", "longo"])
def test_modos_antigos(p0, route, mode, prefix, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", mode)
    original = prefix + NEXT

    async def run():
        body = await setup(p0, route)
        p0.continue_script.append(t._text_events(original))
        # A regra antiga retoma textos abaixo de 250 caracteres.
        p0.chat_script.append(t._text_events(original))
        return await deliver(route, body)

    out, calls, _ = asyncio.run(run())
    assert out == original and not calls
    assert len(p0.recorded_chats) == (1 if prefix else 2)
    assert not t.server._TURN_POLICY.get("file_step_recoveries")


@pytest.mark.parametrize("prompt", ["Não use ferramentas.", "Apenas leitura."])
def test_pedido_restrito(p0, route, prompt):
    body = t._request_p0(*route, prompt, ["write_file"])
    p0.chat_script.append(t._text_events("Vou copiar os arquivos."))
    out, calls, _ = asyncio.run(deliver(route, body))
    assert not calls and out in (t.server.TURN_PERMISSION_NOTE, t.server.TURN_READ_ONLY_NOTE)
    assert len(p0.recorded_chats) == 1


def test_consulta_nao_autoriza_proximo_lote(p0, route):
    async def run():
        body = await setup(p0, route, name="read_file", prompt="Qual é a próxima etapa?")
        p0.continue_script.append(t._text_events("Agora os índices e relatórios."))
        return await deliver(route, body)

    out, calls, _ = asyncio.run(run())
    assert out == "Agora os índices e relatórios." and not calls
    assert len(p0.recorded_chats) == 1


def test_dez_resultados_nao_comprovam_copia_futura(p0, route):
    async def run():
        body = t._request_p0(*route, TASK, ["bash", "read_file"])
        batch = [(f"file-{i}", "bash") for i in range(10)]
        p0.chat_script.append(t._invoke_p0(batch))
        out, calls, rid = await deliver(route, body)
        assert calls == batch
        t._return_p0(route[0], body, out, calls, rid,
                     [(i, "Arquivo identificado.") for i, _ in batch])
        p0.continue_script.append(fragments(FOUND + " " + COPY, 3) + t._DONE_ONLY)
        p0.chat_script.append(t._invoke_p0([("inspect", "read_file")]))
        return await deliver(route, body)

    out, calls, _ = asyncio.run(run())
    assert out.strip() == FOUND and calls == [("inspect", "read_file")]
    assert len(p0.recorded_continues) == 1 and len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues[0]["invoke_results"]) == 10
    assert set(t.server.state["pending_invokes"]) == {"inspect"}
