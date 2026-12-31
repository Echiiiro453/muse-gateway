"""Transporte ficticio offline: 503 conhecido, depois reset ambiguo."""
import asyncio

import pytest

from test_recuperacao_estabilidade import (
    TransportHarness, _chunk, _done_ev, _reset, _resp, _text_ev)
from muse.client import MuseError


def test_503_depois_reset_sem_emissao_outcome_unknown_sem_terceiro_envio(
        monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    h = TransportHarness([
        [_resp(503)],
        [_reset()],
        [_resp(200), _chunk(_text_ev("NAO DEVE SAIR"), _done_ev())],
    ])

    with pytest.raises(MuseError) as excinfo:
        asyncio.run(h.collect_chat())

    assert excinfo.value.kind == "outcome_unknown"
    assert len(h.sends) == 2
    assert len(h.scripts) == 1
