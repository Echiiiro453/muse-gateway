"""Regressao P0 sintetica: lote de copias, achado e promessa.

ASGI em memoria nas 6 rotas (fixtures p0/route como em
test_resiliencia_fase2.py). Nenhuma conta ou arquivo real: cliente
roteirizado, ferramenta shell apenas declarada/invocada no roteiro.
"""
import asyncio

import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0  # noqa: F401  (fixtures)
from test_matriz_resiliencia import route, deliver, fragments  # noqa: F401

FINDING = ("Identifiquei: pacote v1.0.0/v2.1.1 e pacote 2 "
           "build 245.")
PROMISE = ("Vou copiar para uma estrutura nova `org-rsdk/Mobile/` "
           "+ integrar no `play-rsdk/` e na biblioteca `RSDK/`, "
           "s\u00f3 c\u00f3pia.")


@pytest.mark.parametrize("width", [1, 17, 4096])
def test_lote_dez_shell_achado_uma_vez_e_next(p0, route, width):
    async def scenario():
        body = t._request_p0(
            *route, "Organize e copie os arquivos para a pasta nova.",
            ["shell"])
        batch = [("inv-%d" % i, "shell") for i in range(1, 11)]
        assert len({ident for ident, _ in batch}) == 10
        p0.chat_script.append(t._invoke_p0(batch))
        text, calls, rid = await deliver(route, body)
        assert calls == batch
        assert not text.strip()
        assert set(t.server.state["pending_invokes"]) == {
            ident for ident, _ in batch}
        t._return_p0(route[0], body, text, calls, rid,
                     [(ident, "invent\u00e1rio conclu\u00eddo")
                      for ident, _ in batch])
        # Continuacao: achado + promessa de copia, fragmentada.
        p0.continue_script.append(
            fragments(FINDING + " " + PROMISE, width) + t._DONE_ONLY)
        # Resgate: a promessa tem que virar a chamada seguinte.
        p0.chat_script.append(t._invoke_p0([("next", "shell")]))
        return await deliver(route, body)

    text, calls, _ = asyncio.run(scenario())
    assert calls == [("next", "shell")]
    assert text.strip() == FINDING
    assert text.count(FINDING) == 1
    assert PROMISE not in text
    assert "org-rsdk/Mobile/" not in text
    assert "play-rsdk/" not in text
    assert set(t.server.state["pending_invokes"]) == {"next"}
    assert len(p0.recorded_chats) == 2
    assert len(p0.recorded_continues) == 1
