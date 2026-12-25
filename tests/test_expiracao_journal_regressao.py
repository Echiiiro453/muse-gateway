"""Expiracao com dados persistidos invalidos e ordem do journal no boot."""
import json
import time

import pytest

import server


@pytest.mark.parametrize("ts", [10**400, -(10**400)], ids=["positivo", "negativo"])
def test_timestamp_inteiro_fora_da_faixa_nao_interrompe_expiracao(monkeypatch, tmp_path, ts):
    path = tmp_path / "sessions.json"
    path.write_text(json.dumps({"c": {"sid": "s", "last_used": ts}}), encoding="utf-8")
    monkeypatch.setattr(server, "SESSIONS_FILE", path)
    monkeypatch.setitem(server.state, "pool", None)
    evidencias = {"c": {"sid": "s", "itens": ["v"]}}
    monkeypatch.setitem(server.state, "evidencias", evidencias)
    sessoes = server._load_sessions()
    assert "c" in sessoes
    server._expire_stale_conv(sessoes, "c")
    assert "c" not in sessoes and "c" not in evidencias
    evidencias["d"] = {"sid": None, "ultimo_ts": ts, "itens": ["v"]}
    server._expire_stale_conv(sessoes, "d")
    assert "d" not in evidencias


def test_expirar_entrada_corrompida_preserva_vizinha_valida(monkeypatch, tmp_path):
    """N02.1 (review R8): a fixture precisa de uma vizinha valida — expirar
    a entrada corrompida nao pode limpar a sessao nem o ledger dela."""
    agora = time.time()
    path = tmp_path / "sessions.json"
    path.write_text(json.dumps({
        "c": {"sid": "s", "last_used": 10**400},
        "ok": {"sid": "s2", "last_used": agora},
    }), encoding="utf-8")
    monkeypatch.setattr(server, "SESSIONS_FILE", path)
    monkeypatch.setitem(server.state, "pool", None)
    evidencias = {
        "c": {"sid": "s", "itens": ["v"]},
        "ok": {"sid": "s2", "itens": ["v2"]},
    }
    monkeypatch.setitem(server.state, "evidencias", evidencias)
    sessoes = server._load_sessions()
    assert "c" in sessoes and "ok" in sessoes
    server._expire_stale_conv(sessoes, "c")
    assert "c" not in sessoes and "c" not in evidencias
    assert "ok" in sessoes and "ok" in evidencias, "Vizinha valida apagada"
    server._expire_stale_conv(sessoes, "ok")
    assert "ok" in sessoes and "ok" in evidencias, "Sessao recente expirou"


@pytest.mark.parametrize("atraso,espera_viva", [
    (server.SESSION_RESUME_TTL_S - 1, True),
    (server.SESSION_RESUME_TTL_S, True),
    (server.SESSION_RESUME_TTL_S + 1, False),
], ids=["antes", "limite", "depois"])
def test_ttl_limite_exato_da_sessao(monkeypatch, tmp_path, atraso, espera_viva):
    """N02.1: instantes imediatamente antes, no limite e depois do TTL,
    com relógio congelado — a comparação vigente é estrita (> TTL)."""
    t0 = 1_000_000.0
    monkeypatch.setattr(server.time, "time", lambda: t0)
    path = tmp_path / "sessions.json"
    path.write_text(json.dumps({
        "k": {"sid": "s", "last_used": t0 - atraso},
    }), encoding="utf-8")
    monkeypatch.setattr(server, "SESSIONS_FILE", path)
    monkeypatch.setitem(server.state, "pool", None)
    monkeypatch.setitem(server.state, "evidencias", {})
    sessoes = server._load_sessions()
    server._expire_stale_conv(sessoes, "k")
    assert ("k" in sessoes) is espera_viva


def test_journal_id_reaberto_vai_para_fim_da_fila(tmp_path):
    path = tmp_path / "turns.jsonl"
    eventos = [{"ev": "start", "id": "A"}, {"ev": "end", "id": "A"},
               {"ev": "start", "id": "B"}, {"ev": "start", "id": "A"},
               {"ev": "end"}]
    path.write_text("".join(json.dumps(ev) + "\n" for ev in eventos), encoding="utf-8")
    assert [ev["id"] for ev in server._journal_orphans(path)] == ["A"]
