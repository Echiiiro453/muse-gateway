"""Parse de MUSE_REVIEW_BUFFER (GOAL-REVIEW kill-switch).

Checado em campo 21/12: "0 " com espaco sobrando deixava o buffer
ligado (sem .strip()) e "disabled" tambem nao desligava. O kill-switch
e a rede de seguranca do review_buffer - precisa funcionar com qualquer
escrita razoavel do operador.

G11: o parse acontece na importacao de server.py (constante de modulo),
entao cada valor e testado num subprocesso com ambiente isolado
(monkeypatch + TemporaryDirectory) — sem recarregar `server` no
processo compartilhado do pytest e sem vazar ambiente/estado para
outros testes, em qualquer ordem de execucao.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _flag_em_subprocesso(monkeypatch, valor):
    """Importa `server` num processo filho e devolve REVIEW_BUFFER_ENABLED."""
    with tempfile.TemporaryDirectory(prefix="review-flag-") as td:
        monkeypatch.setenv("MUSE_STATE_DIR", td)
        monkeypatch.setenv("MUSE_KEEPALIVE_S", "0")
        monkeypatch.setenv("MUSE_WATCHDOG_S", "0")
        # nao tocar no estado real do operador ao importar o server
        monkeypatch.setenv("MUSE_TURNS_JOURNAL", "off")
        monkeypatch.setenv("MUSE_RESPONSES_DB",
                           str(Path(td) / "responses_store.db"))
        if valor is None:
            monkeypatch.delenv("MUSE_REVIEW_BUFFER", raising=False)
        else:
            monkeypatch.setenv("MUSE_REVIEW_BUFFER", valor)
        r = subprocess.run(
            [sys.executable, "-c",
             "import server; print(server.REVIEW_BUFFER_ENABLED)"],
            cwd=ROOT, env=dict(os.environ),
            capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (
        f"import de server falhou com MUSE_REVIEW_BUFFER={valor!r}: "
        + r.stderr[-1500:])
    linhas = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    assert linhas and linhas[-1] in ("True", "False"), r.stdout[-1500:]
    return linhas[-1] == "True"


@pytest.mark.parametrize(
    "valor", ["0", " 0 ", "0\t", "false", "no", "off", "disabled"])
def test_valores_que_desligam(monkeypatch, valor):
    assert _flag_em_subprocesso(monkeypatch, valor) is False, (
        f"MUSE_REVIEW_BUFFER={valor!r} deveria desligar")


@pytest.mark.parametrize(
    "valor", [None, "1", "true", "yes", "on", "enabled"])
def test_valores_que_ligam(monkeypatch, valor):
    assert _flag_em_subprocesso(monkeypatch, valor) is True, (
        f"MUSE_REVIEW_BUFFER={valor!r} deveria ligar")
