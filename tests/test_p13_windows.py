"""P13 — Windows real: boot em estado novo e porta ocupada.

Exercita o server.py REAL em subprocesso (nao o app in-process dos
demais testes): instalação/restauração em diretorio de estado NOVO e
segundo bind em porta ocupada. Ambos os cenarios foram reprovados no
Windows real antes dos fixes:

1. Estado fresh crashava no lifespan (gateway-nodes.json em dir
   inexistente) — "Application startup failed" ANTES do bind.
2. Porta ocupada NAO dava erro nenhum no Windows: uvicorn pede
   SO_REUSEADDR e no Windows isso permite segundo bind sobre porta
   em uso (holder vivo durante o boot; comprovado com "Uvicorn
   running" e dois processos). Pre-flight de bind exclusivo fecha
   isso com mensagem clara e exit 1.

Hermetico: MUSE_PREWARM=0 / MUSE_WATCHDOG_S=0 / MUSE_KEEPALIVE_S=0 /
MUSE_MEDIA_PROXY=0 — nenhuma conexao de saida no boot curto; /healthz
so responde o guard 401 (mesma prova do smoke do Docker).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PY = sys.executable

COOKIES_DUMMY = (
    "# Netscape HTTP Cookie File\n"
    ".metaservices.apple.com\tTRUE\t/\tTRUE\t0\tdummy\tdummy\n"
)


def _porta_livre() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    porta = s.getsockname()[1]
    s.close()
    return porta


def _env_servidor(tmp_path: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update({
        "MUSE_STATE_DIR": str(tmp_path / "estado"),
        "MUSE_COOKIES": str(tmp_path / "dummy-cookies.txt"),
        "MUSE_PREWARM": "0",
        "MUSE_WATCHDOG_S": "0",
        "MUSE_KEEPALIVE_S": "0",
        "MUSE_MEDIA_PROXY": "0",
        "MUSE_TURNS_JOURNAL": "0",
        "PYTHONIOENCODING": "utf-8",
    })
    (tmp_path / "dummy-cookies.txt").write_text(
        COOKIES_DUMMY, encoding="ascii")
    return env


def _espera_porta(porta: int, processo, limite_s: float) -> bool:
    """True quando a porta aceita conexão (ou o processo morreu)."""
    prazo = time.monotonic() + limite_s
    while time.monotonic() < prazo:
        if processo.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", porta), 0.25):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def _mata(proc) -> None:
    if proc.poll() is None:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def test_boot_estado_fresh_nao_crasha(tmp_path):
    # Instalacao/restauracao: MUSE_STATE_DIR aponta pra diretorio que
    # AINDA NAO EXISTE. Antes do fix: lifespan crashava em
    # gateway-nodes.json ("Application startup failed") e a porta nem
    # abria. Depois: sobe, cria os arquivos de estado e responde 401
    # sem key (guard fails closed — mesma prova do smoke do Docker).
    porta = _porta_livre()
    env = _env_servidor(tmp_path)
    proc = subprocess.Popen(
        [PY, str(REPO / "server.py"), "--port", str(porta)],
        cwd=str(REPO), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    saida = ""
    try:
        assert _espera_porta(porta, proc, 40), \
            "gateway nao abriu a porta em tempo com estado fresh"
        req = urllib.request.Request(f"http://127.0.0.1:{porta}/healthz")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                codigo = resp.status
        except urllib.error.HTTPError as e:
            codigo = e.code
        assert codigo == 401, codigo
    finally:
        _mata(proc)  # kill -> EOF nos pipes; read() so e seguro aqui
        saida = proc.stderr.read().decode("utf-8", errors="replace") \
            if proc.stderr else ""
        proc.stdout.close()
        proc.stderr.close()
    # estado fresh PERSISTIU os tres arquivos de identidade
    estado = tmp_path / "estado"
    assert (estado / "gateway-nodes.json").is_file()
    assert (estado / "gateway-api-key.txt").is_file()
    # sem traceback do bug original (nodes em dir inexistente)
    assert "gateway-nodes.json" not in saida or "FileNotFoundError" \
        not in saida


def test_porta_ocupada_falha_com_mensagem_clara(tmp_path):
    # Holder vivo na porta (bind simples, sem REUSEADDR). Antes do
    # pre-flight exclusivo, o Windows deixava o gateway subir POR CIMA
    # do holder sem erro nenhum (SO_REUSEADDR). Depois: mensagem clara
    # com a porta e exit 1 antes de "Uvicorn running".
    porta = _porta_livre()
    holder = subprocess.Popen(
        [PY, "-c",
         f"import socket; s=socket.socket(); s.bind(('127.0.0.1',{porta}));"
         "s.listen(1); import time; time.sleep(60)"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env = _env_servidor(tmp_path)
    proc = subprocess.Popen(
        [PY, str(REPO / "server.py"), "--port", str(porta)],
        cwd=str(REPO), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert holder.poll() is None  # holder vivo durante o inicio
        try:
            saida, _ = proc.communicate(timeout=40)
        except subprocess.TimeoutExpired:
            _mata(proc)
            pytest.fail("gateway NAO encerrou com porta ocupada "
                        "(segundo bind silencioso de volta)")
        texto = saida.decode("utf-8", errors="replace")
        assert proc.returncode == 1, (proc.returncode, texto[-400:])
        assert "ocupada" in texto, texto[-400:]
        assert str(porta) in texto, texto[-400:]
        # nunca chegou a servir (o bug silencioso subia de verdade)
        assert "Uvicorn running" not in texto, texto[-400:]
    finally:
        _mata(proc)
        _mata(holder)
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
