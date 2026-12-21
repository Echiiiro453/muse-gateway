"""P13: codigos de saida dos scripts de operacao (subprocesso real).

Aceite do plano (§13 item 2): falha de saude do watchdog.py da exit
code de falha — NAO aceitar qualquer HTTP 200 (o script ja exige
ok=true no corpo; aqui isso e exercitado com HTTP real em loopback).

watchdog.py roda em subprocesso com estado/porta PROPRIOOS (env
MUSE_STATE_DIR/MUSE_GW_PORT/MUSE_API_KEY) — nao toca no servico nem
no estado real do usuario.
"""

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WATCHDOG = REPO / "scripts" / "watchdog.py"


def _roda_watchdog(env_extra: dict, tmp_path: Path):
    import os
    env = dict(os.environ)
    env.update(env_extra)
    env["MUSE_STATE_DIR"] = str(tmp_path)
    r = subprocess.run(
        [sys.executable, str(WATCHDOG), "--verbose"],
        capture_output=True, text=True, timeout=60, env=env)
    return r


def _servidor_healthz(ok: bool):
    """HTTP real em 127.0.0.1:0 — devolve (server, port); caller para."""
    corpo = json.dumps({"ok": ok, "error": None if ok else
                        "sessao rejeitada simulada"}).encode()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]


def test_watchdog_exit_1_com_http_200_e_ok_false(tmp_path):
    """P13: HTTP 200 com ok=false no corpo = FALHA (exit 1) — o
    procedimento de deploy antigo aceitava qualquer 200 (P02)."""
    srv, port = _servidor_healthz(ok=False)
    try:
        r = _roda_watchdog({"MUSE_GW_PORT": str(port),
                            "MUSE_API_KEY": "k-teste"}, tmp_path)
    finally:
        srv.shutdown()
    assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
    assert "ok=False" in r.stdout or "ok=False" in r.stderr
    estado = json.loads((tmp_path / "watchdog_state.json")
                        .read_text("utf-8"))
    assert estado["falhas"] == 1


def test_watchdog_exit_0_com_ok_true_e_estado_zerado(tmp_path):
    srv, port = _servidor_healthz(ok=True)
    try:
        r = _roda_watchdog({"MUSE_GW_PORT": str(port),
                            "MUSE_API_KEY": "k-teste"}, tmp_path)
    finally:
        srv.shutdown()
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    estado = json.loads((tmp_path / "watchdog_state.json")
                        .read_text("utf-8"))
    assert estado["falhas"] == 0 and estado["ultimo_ok"] is not None


def test_watchdog_sem_gateway_exit_1_e_alerta_na_3a(tmp_path):
    """Porta fechada (servico morto): exit 1 em cada rodada e, na 3a
    consecutiva, registro de ALERTA em watchdog.jsonl."""
    env = {"MUSE_GW_PORT": "18099",  # nada escuta aqui (teste efemero)
           "MUSE_API_KEY": "k-teste"}
    for i in range(3):
        r = _roda_watchdog(env, tmp_path)
        assert r.returncode == 1, (i, r.stdout, r.stderr)
    estado = json.loads((tmp_path / "watchdog_state.json")
                        .read_text("utf-8"))
    assert estado["falhas"] == 3 and estado["alertado"] is True
    alertas = (tmp_path / "watchdog.jsonl").read_text("utf-8").splitlines()
    recs = [json.loads(l) for l in alertas if l.strip()]
    assert len(recs) == 1  # alerta uma vez por rajada
    assert recs[0]["ev"] == "watchdog_alerta"
    assert recs[0]["falhas_consecutivas"] == 3
    # 4a rodada ainda falha, mas NAO re-alerta (anti-spam)
    r = _roda_watchdog(env, tmp_path)
    assert r.returncode == 1
    alertas = (tmp_path / "watchdog.jsonl").read_text("utf-8").splitlines()
    assert len([l for l in alertas if l.strip()]) == 1


def test_watchdog_recuperacao_zera_alerta(tmp_path):
    """Falha x3 (alerta) seguida de ok: estado zerado — recovery
    confirmado limpa o alerta externo tambem."""
    env = {"MUSE_GW_PORT": "18099", "MUSE_API_KEY": "k-teste"}
    for _ in range(3):
        assert _roda_watchdog(env, tmp_path).returncode == 1
    srv, port = _servidor_healthz(ok=True)
    try:
        r = _roda_watchdog({"MUSE_GW_PORT": str(port),
                            "MUSE_API_KEY": "k-teste"}, tmp_path)
    finally:
        srv.shutdown()
    assert r.returncode == 0
    estado = json.loads((tmp_path / "watchdog_state.json")
                        .read_text("utf-8"))
    assert estado["falhas"] == 0 and estado["alertado"] is False


# ---------- P13 (parcela): soak/bench validam args e nao geram carga
# acidental — exit codes de validacao, sem rede e sem estado real ----------

SOAK = REPO / "scripts" / "soak_stability.py"
BENCH = REPO / "scripts" / "bench_latency.py"


def _roda_script(script: Path, *args: str, timeout=60):
    import os
    return subprocess.run([sys.executable, str(script), *args],
                          capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "MUSE_API_KEY": ""})


def test_soak_sem_run_sai_0_e_nao_gera_carga(tmp_path):
    r = _roda_script(SOAK, "--report", str(tmp_path / "soak.json"))
    assert r.returncode == 0, (r.stdout, r.stderr)
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["case"] == "skipped"
    assert "opt-in" in out["reason"]
    assert not (tmp_path / "soak.json").exists()


def test_soak_base_url_nao_loopback_rc_2(tmp_path):
    r = _roda_script(SOAK, "--run", "--chats", "8",
                     "--base-url", "http://evil.example:18081",
                     "--report", str(tmp_path / "soak.json"))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "loopback" in r.stdout


def test_soak_chats_nao_multiplo_de_8_rc_2(tmp_path):
    r = _roda_script(SOAK, "--run", "--chats", "3",
                     "--base-url", "http://127.0.0.1:1",
                     "--report", str(tmp_path / "soak.json"))
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "multiple of 8" in r.stdout


def test_bench_e_soak_help_rc_0():
    for script in (BENCH, SOAK):
        r = _roda_script(script, "--help")
        assert r.returncode == 0, (script, r.stderr)
        assert "usage" in r.stdout.lower() or "uso" in r.stdout.lower()


# ---------- P13 (parcela): stability_monitor.py — contrato "sempre exit
# 0, alerta pelo conteudo JSON" — exercitado com HTTP real em loopback
# PROPRIO (MUSE_MONITOR_BASE/KEY_PATH), sem tocar no gateway real ----------

MONITOR = REPO / "scripts" / "stability_monitor.py"


def _porta_morta():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    porta = s.getsockname()[1]
    s.close()
    return porta


def _roda_monitor(tmp_path: Path, base: str):
    import os
    key = tmp_path / "key.txt"
    key.write_text("k-teste-monitor", encoding="utf-8")
    env = {**os.environ,
           "MUSE_MONITOR_BASE": base,
           "MUSE_MONITOR_KEY_PATH": str(key),
           # log do monitor isolado no tmp do teste (via LOCALAPPDATA)
           "LOCALAPPDATA": str(tmp_path)}
    return subprocess.run([sys.executable, str(MONITOR)],
                          capture_output=True, text=True, timeout=90, env=env)


def _monitor_out(r):
    linha = [l for l in r.stdout.splitlines() if l.startswith("MONITOR ")]
    assert len(linha) == 1, r.stdout
    return json.loads(linha[0][len("MONITOR "):])


@pytest.mark.skipif(sys.platform != "win32",
                    reason="probe de processo usa PowerShell (Windows)")
def test_monitor_com_gateway_fake_ok_true_rc_0(tmp_path):
    corpo_h = json.dumps({"ok": True, "version": "teste-monitor"}).encode()
    corpo_m = json.dumps({
        "rate_limit": {"rpm": 10, "rejected_total": 0, "active_keys": 1},
        "consumption": {"total": {"requests": 1, "input_tokens": 2,
                                  "output_tokens": 3}}}).encode()
    corpo_c = json.dumps({"choices": [{"message": {"content":
                        json.dumps({"status": "ok"})}}]}).encode()

    class H(BaseHTTPRequestHandler):
        def _responde(self, corpo):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            self._responde(corpo_h if self.path == "/healthz" else corpo_m)

        def do_POST(self):
            self._responde(corpo_c)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        r = _roda_monitor(tmp_path, f"http://127.0.0.1:{srv.server_address[1]}")
    finally:
        srv.shutdown()
    assert r.returncode == 0, (r.stdout, r.stderr)
    out = _monitor_out(r)
    assert out["ok"] is True, out
    assert out["checks"]["healthz"]["ok"] is True
    assert out["checks"]["healthz"]["version"] == "teste-monitor"
    assert out["checks"]["metrics"]["requests"] == 1
    assert out["checks"]["chat_json"]["ok"] is True
    assert out["checks"]["proc"]["rss_mb"] > 0
    # log anexado em LOCALAPPDATA isolado do teste
    log = (tmp_path / "Temp" / "opencode" / "stability_monitor.log")
    linhas = log.read_text("utf-8").strip().splitlines()
    assert len(linhas) == 1 and json.loads(linhas[0])["ok"] is True


def test_monitor_sem_servidor_ok_false_rc_0(tmp_path):
    # contrato: monitor NUNCA falha o processo — ok=false no JSON decide
    r = _roda_monitor(tmp_path, f"http://127.0.0.1:{_porta_morta()}")
    assert r.returncode == 0, (r.stdout, r.stderr)
    out = _monitor_out(r)
    assert out["ok"] is False
    assert "err" in out["checks"]["healthz"]
    assert "err" in out["checks"]["chat_json"]
    log = (tmp_path / "Temp" / "opencode" / "stability_monitor.log")
    assert json.loads(log.read_text("utf-8").strip())["ok"] is False


def test_bench_sem_servidor_rc_1(tmp_path):
    # exit 1 = nenhuma rodada OK (falha de saude nao vira sucesso)
    key = tmp_path / "bench-key.txt"
    key.write_text("k-teste-bench", encoding="utf-8")
    r = _roda_script(BENCH, "--rounds", "1", "--url",
                     f"http://127.0.0.1:{_porta_morta()}/v1/chat/completions",
                     "--timeout", "3", "--key-file", str(key))
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "ERR" in r.stdout


def test_probe_args_invalidos_rc_2(tmp_path):
    # P13/P09: validacao de args ANTES de abrir cookies/client — cenario
    # inexistente nao toca em credencial nem em rede (exit 2, msg ASCII)
    PROBE = REPO / "scripts" / "probe_attachment_acceptance.py"
    r = _roda_script(PROBE, "--only", "cenario-falso")
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "--only" in (r.stdout + r.stderr)


def test_baseline_help_rc_0():
    # P14: ferramenta de baseline documentada (--help nao roda carga)
    BASE = REPO / "scripts" / "measure_baseline.py"
    r = _roda_script(BASE, "--help")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "--rounds" in r.stdout


def test_baseline_args_invalidos_rc_2():
    BASE = REPO / "scripts" / "measure_baseline.py"
    r = _roda_script(BASE, "--rounds", "0")
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "--rounds" in (r.stdout + r.stderr)


def test_baseline_rodada_pequena_rc_0_json_limpo(tmp_path):
    # P14: hermetico (state em temp), JSON de uma linha com NUMEROS
    # apenas em --json-out; estado final sem vazamento apos cancel
    BASE = REPO / "scripts" / "measure_baseline.py"
    saida = tmp_path / "baseline.json"
    r = _roda_script(BASE, "--rounds", "2", "--cancel", "1",
                     "--json-out", str(saida))
    assert r.returncode == 0, (r.stdout, r.stderr)
    dados = json.loads(saida.read_text(encoding="utf-8"))
    assert dados["rounds"]["n"] == 2
    assert dados["cancelamentos_ok"] == 1
    assert dados["estado_final"]["pending_invokes"] == 0
    assert dados["estado_final"]["bg_tasks"] == 0
    assert dados["estado_final"]["pool_entries"] == 1
    # sem conteudo de conversa no relatorio (so numeros/ambiente)
    bruto = saida.read_text(encoding="utf-8")
    assert "bloco de texto" not in bruto
