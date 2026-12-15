# -*- coding: utf-8 -*-
"""Purga de invokes orfaos em duas fases (commit pos-fa33ca2).

Fase 1 (110s): erro best-effort ao backend, registro MANTIDO em pending
para aceitar resultado tardio legitimo. Fase 2 (360s): remocao definitiva.
O purge em fase unica criava corrida com cliente legitimo lento — comando
de 115s levava erro aos 110s e o resultado real aos 115s virava "invoke
desconhecido".
"""
import time

from server import _purge_expired_invokes


class _FakeEntry:
    def __init__(self):
        self.pending_invoke_ids = set()
        self.client = type("C", (), {"ws": None, "_closed": True})()


def _rec(age_s: float, entry=None):
    return {"invoke_id": "inv-1", "created_at": time.time() - age_s,
            "entry": entry}


def test_purge_fase1_envia_erro_e_mantem_registro():
    e = _FakeEntry()
    e.pending_invoke_ids.add("inv-1")
    pending = {"inv-1": _rec(115.0, e)}
    _purge_expired_invokes(pending)
    # registro MANTIDO: resultado tardio legitimo ainda casa
    assert "inv-1" in pending
    rec = pending["inv-1"]
    assert rec.get("notified") is True
    # entry liberada contra eviction
    assert "inv-1" not in e.pending_invoke_ids


def test_purge_fase1_nao_renotifica():
    e = _FakeEntry()
    pending = {"inv-1": _rec(115.0)}
    pending["inv-1"]["notified"] = True  # ja notificado antes
    _purge_expired_invokes(pending)
    assert "inv-1" in pending  # dentro do TTL full: continua pendendo


def test_purge_fase2_remove_definitivamente():
    pending = {"inv-1": _rec(400.0)}
    pending["inv-1"]["notified"] = True
    _purge_expired_invokes(pending)
    assert "inv-1" not in pending


def test_purge_nao_mexe_em_invoke_recente():
    pending = {"inv-1": _rec(5.0)}
    _purge_expired_invokes(pending)
    assert "inv-1" in pending
    assert "notified" not in pending["inv-1"]


def test_purge_resultado_tardio_casa_depois_da_fase1():
    # cenario da corrida: cliente legitimo lento — fase 1 notifica aos
    # 110s, resultado real chega aos 115s e AINDA esta em pending
    e = _FakeEntry()
    pending = {"inv-1": _rec(110.5, e)}
    _purge_expired_invokes(pending)  # fase 1
    assert "inv-1" in pending        # pop do run_chat_round vai casar


def test_send_expired_error_nunca_propaga_e_passa_reason():
    # dogfood e2e C3: erro de orphan-por-flatten manda reason custom e
    # NUNCA propaga excecao (best-effort — o turno ja morreu)
    import asyncio
    from server import _send_expired_error

    got = {}

    class _Cli:
        async def invoke_result(self, inv_id, payload):
            got["id"] = inv_id
            got["payload"] = payload
            raise RuntimeError("conn morta")

    asyncio.run(_send_expired_error(_Cli(), "inv-9",
                                    "unroutable: flatten"))  # nao levanta
    assert got["id"] == "inv-9"
    assert got["payload"] == {"error": "unroutable: flatten"}
