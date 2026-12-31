"""Lote misto apos timeout: replay de bash bloqueado, leitura entregue.

ASGI local nas 6 rotas, cliente roteirizado, sem rede nem shell real.
Referencia: test_preambulo_arquivos.py do Mitigar-Preambulos.patch.
"""
import asyncio
import pytest

import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0  # noqa: F401  (fixtures)
from test_matriz_resiliencia import route, deliver  # noqa: F401


def test_lote_timeout_bloqueia_replay_e_entrega_read_file(p0, route):
    async def run():
        body = t._request_p0(
            *route, "Copie os arquivos e confira o destino.",
            ["bash", "read_file"])
        first = [("bash-1", "bash"), ("read-1", "read_file")]
        p0.chat_script.append(t._invoke_p0(first))
        text, calls, rid = await deliver(route, body)
        assert calls == first
        assert set(t.server.state["pending_invokes"]) == {
            "bash-1", "read-1"}
        # Resultados em ordem invertida; so o bash estourou o timeout.
        t._return_p0(route[0], body, text, calls, rid, [
            ("read-1", "Arquivo lido."),
            ("bash-1", "Command timed out after 120 seconds"),
        ])
        # Proximo lote: repete o bash com ID novo e pede leitura nova.
        p0.continue_script.append(t._invoke_p0([
            ("bash-2", "bash"), ("read-2", "read_file")]))
        return await deliver(route, body)

    _visible, calls, _ = asyncio.run(run())
    assert calls == [("read-2", "read_file")]
    assert set(t.server.state["pending_invokes"]) == {"read-2"}
    assert t.server._TURN_POLICY["timeout_replays_blocked"] == 1
    assert len(p0.recorded_chats) == 1
    assert len(p0.recorded_continues) == 1


@pytest.mark.parametrize("step", ["Vou copiar os arquivos.", "Retomando em lotes menores."])
@pytest.mark.parametrize("name", ["read_file", "bash", "write_file"])
def test_verificacao_apos_timeout(p0, route, step, name):
    from test_preambulo_arquivos import setup, TIMEOUT

    async def run():
        body = await setup(p0, route, value=TIMEOUT)
        p0.continue_script.append(t._text_events(step))
        p0.chat_script.append(t._invoke_p0([("after", name)]))
        return await deliver(route, body)

    text, calls, _ = asyncio.run(run())
    assert len(p0.recorded_chats) == 2
    assert "tempo limite" in p0.recorded_chats[-1]["prompt"].lower()
    if name == "read_file":
        assert not text.strip() and calls == [("after", name)]
    else:
        assert not calls and "destino" in text and not t.server.state["pending_invokes"]
