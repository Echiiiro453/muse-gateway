"""Soak offline deterministico: sem rede, sem server, sem chave.

Cobre o piso de CI (>=1000 pedidos sinteticos, 30min virtuais),
checkpoints agregados, preview do modo real sem trafego e o modo
real desabilitado por padrao. Nenhum teste roda o modo real.
"""

from __future__ import annotations

import importlib.util
import io
import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "soak_stability.py"
_spec = importlib.util.spec_from_file_location("soak_stability", SCRIPT)
soak = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(soak)


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("rede/processo real proibido no offline")
    monkeypatch.setattr(soak, "http_request", proibido)
    monkeypatch.setattr(soak, "sample_process", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)


def _json_out(capsys):
    linhas = [ln for ln in capsys.readouterr().out.splitlines() if ln]
    return json.loads(linhas[-1])


def test_default_real_desabilitado_sem_trafego(capsys):
    assert soak.main([]) == 0
    out = _json_out(capsys)
    assert out["case"] == "skipped"
    assert "disabled by default" in out["reason"]


def test_preview_real_30min_sem_trafego_nem_chave(capsys, monkeypatch):
    monkeypatch.delenv("MUSE_API_KEY", raising=False)
    # mesmo com --run, --preview garante zero trafego
    assert soak.main(["--preview", "--run",
                      "--duration-minutes", "30"]) == 0
    out = _json_out(capsys)
    assert out["mode"] == "real" and out["traffic"] is False
    assert out["api_key_loaded"] is False
    assert out["chats_planned"] == 400  # ceil(1800/4.5) em ciclos de 8
    assert out["total_requests"] == 442
    assert out["estimated_min_duration_s"] >= 1800
    assert out["checkpoint_count"] == 40


def test_preview_offline(capsys):
    assert soak.main(["--preview", "--offline"]) == 0
    out = _json_out(capsys)
    assert out["mode"] == "offline" and out["traffic"] is False
    assert out["requests_planned"] >= 1000
    assert out["virtual_duration_s"] >= 1800
    assert out["checkpoint_count"] == 10


def test_offline_1000_deterministico_agregado_sem_sensiveis():
    r1 = soak.run_offline(requests=1000, seed=1234,
                          virtual_duration_s=1800, checkpoint_every=100)
    r2 = soak.run_offline(requests=1000, seed=1234,
                          virtual_duration_s=1800, checkpoint_every=100)
    assert r1["deterministic"] == r2["deterministic"]
    det = r1["deterministic"]
    assert det["requests_done"] == 1000 and det["errors"] == 0
    assert det["virtual_duration_s"] == 1800
    lat = det["latency"]
    assert lat["n"] == 1000
    assert lat["p50_s"] <= lat["p95_s"] <= lat["p99_s"] <= lat["max_s"]
    assert det["tokens"]["estimated"] is True
    assert det["tokens"]["total_tokens"] == (
        det["tokens"]["input_tokens"]
        + det["tokens"]["output_tokens"]) > 0
    por_tipo = det["summary_by_type"]
    assert por_tipo["chat_nonstream"]["n"] == 125
    assert por_tipo["responses_chain"]["n"] == 375
    assert all(b["tokens"]["estimated"] is True
               for b in por_tipo.values())
    assert len(r1["checkpoints"]) == 10
    assert [c["requests_done"] for c in r1["checkpoints"]] == [
        100 * i for i in range(1, 11)]
    assert r1["checkpoints"][-1]["virtual_elapsed_s"] == 1800
    runtime = r1["runtime"]
    assert runtime["real_elapsed_s"] < 30  # virtual nao espera 30min
    assert runtime["tracemalloc_peak_mb"] is not None
    assert runtime["threads"] >= 1 and runtime["asyncio_tasks"] == 0
    assert r1["meta"]["server_rss_mb"] is None  # sem servidor offline
    assert (runtime["generator_rss_final_mb"] is None
            or runtime["generator_rss_final_mb"] > 0)
    texto = json.dumps(r1)
    assert "records" not in r1
    for sensivel in ("api_key", "Authorization", "alpha",
                     "response_id", "127.0.0.1", "gateway-api-key"):
        assert sensivel not in texto


def test_offline_seed_diferente_muda_agregado():
    a = soak.run_offline(requests=200, seed=1)
    b = soak.run_offline(requests=200, seed=2)
    assert a["deterministic"]["latency"] != b["deterministic"]["latency"]

def test_checkpoint_grava_parcial_e_final(tmp_path, monkeypatch):
    statuses = []
    original = soak._write_json_atomic

    def captura(path, data):
        statuses.append(data["meta"]["status"])
        original(path, data)
    monkeypatch.setattr(soak, "_write_json_atomic", captura)
    report_path = tmp_path / "soak.json"
    report = soak.run_offline(requests=30, checkpoint_every=10,
                              virtual_duration_s=60,
                              report_path=report_path)
    assert statuses == ["running", "running", "completed"]
    salvo = json.loads(report_path.read_text(encoding="utf-8"))
    assert salvo["meta"]["status"] == "completed"
    assert salvo["deterministic"] == report["deterministic"]
    assert not (tmp_path / "soak.json.tmp").exists()


def test_pace_real_usa_relogio_real_configuravel():
    relogio = {"t": 100.0}
    esperas = []

    def fake_sleep(s):
        esperas.append(s)
        relogio["t"] += s
    report = soak.run_offline(
        requests=5, seed=7, virtual_duration_s=2.0,
        checkpoint_every=5, pace="real", sleep_fn=fake_sleep,
        monotonic_fn=lambda: relogio["t"])
    assert len(esperas) == 4
    assert sum(esperas) == pytest.approx(1.6)
    assert report["runtime"]["real_elapsed_s"] == pytest.approx(1.6)
    virtual = soak.run_offline(requests=5, seed=7, virtual_duration_s=2.0,
                               checkpoint_every=5)
    assert report["deterministic"] == virtual["deterministic"]


def test_main_offline_com_report(tmp_path, capsys):
    path = tmp_path / "r.json"
    assert soak.main(["--offline", "--requests", "1000",
                      "--duration-minutes", "30",
                      "--report", str(path)]) == 0
    out = _json_out(capsys)
    assert out["total_requests"] == 1000 and out["errors"] == 0
    assert out["virtual_duration_s"] == 1800
    assert out["checkpoints"] == 10 and out["server_rss_mb"] is None
    assert json.loads(path.read_text(encoding="utf-8"))["meta"][
        "traffic"] is False


@pytest.mark.parametrize("argv", [
    ["--offline", "--run"],
    ["--offline", "--requests", "0"],
    ["--offline", "--checkpoint-every", "0"],
    ["--offline", "--virtual-duration-s", "-1"],
    ["--offline", "--duration-minutes", "nan"],
    ["--preview", "--base-url", "http://example.com"],
    ["--preview", "--chats", "8", "--duration-minutes", "30"],
    ["--preview", "--interval", "0"],
    ["--preview", "--offline", "--run"],
    ["--preview", "--offline-gateway", "--run"],
    # previa do real com teto abaixo do plano (400+42) nao aprova
    ["--preview", "--run", "--chats", "400", "--interval", "4.5",
     "--max-calls", "441", "--duration-minutes", "30",
     "--budget-tokens", "500000",
     "--base-url", "http://127.0.0.1:18081", "--report", "soak.json"],
])
def test_argumentos_invalidos_exit2(argv, capsys):
    assert soak.main(argv) == 2
    assert "error" in _json_out(capsys)


def test_resolve_real_chats():
    assert soak.resolve_real_chats(None, 4.5, None) == (120, None)
    chats, erro = soak.resolve_real_chats(None, 4.5, 30)
    assert erro is None and chats == 400 and chats * 4.5 >= 1800
    assert soak.resolve_real_chats(8, 4.5, 30)[0] is None
    assert soak.resolve_real_chats(None, float("inf"), None)[0] is None


def test_percentis_e_tokens_estimados():
    resumo = soak._latency_summary([float(i) for i in range(1, 101)])
    assert resumo["p50_s"] == 50.5
    assert resumo["p95_s"] == 95.05
    assert resumo["p99_s"] == 99.01
    assert soak.estimate_tokens("") == 0
    assert soak.estimate_tokens("abcd") == 1
    assert soak.estimate_tokens("abcde") == 2
    assert soak.estimate_tokens(9) == 3


def test_cli_offline_1000_executavel(tmp_path):
    path = tmp_path / "cli.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--offline", "--requests", "1000",
         "--report", str(path)],
        capture_output=True, text=True, timeout=60, cwd=REPO)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["total_requests"] == 1000 and out["errors"] == 0
    assert out["virtual_duration_s"] >= 1800
    salvo = json.loads(path.read_text(encoding="utf-8"))
    assert salvo["deterministic"]["requests_done"] == 1000
    assert len(salvo["checkpoints"]) == 10


def test_cli_gateway_simulado_16_pedidos_e_drenagem(tmp_path):
    path = tmp_path / "gateway.json"
    proc = subprocess.run([
        sys.executable, str(SCRIPT), "--offline-gateway",
        "--requests", "16", "--virtual-duration-s", "1",
        "--checkpoint-every", "16", "--report", str(path)],
        capture_output=True, text=True, timeout=60, cwd=REPO)
    assert proc.returncode == 0, proc.stderr + proc.stdout[-2000:]
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["total_requests"] == out["ok"] == 16
    assert out["errors"] == 0
    assert out["simulated_chat_calls"] == 15
    assert out["simulated_continue_calls"] == 1
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["runtime"]["pool_entries"] == 0
    assert report["runtime"]["pending_invokes"] == 0
    assert report["runtime"]["conv_locks"] == 0
    assert report["runtime"]["init_locks"] == 0
    assert report["meta"]["server_rss_mb"] is None
    assert report["runtime"]["same_process_rss_final_mb"] > 0
    assert report["runtime"]["same_process_rss_max_mb"] >= max(
        report["runtime"]["same_process_rss_initial_mb"],
        report["runtime"]["same_process_rss_final_mb"])
    assert report["meta"]["pool_max_conns"] == 6
    assert report["aggregate"]["gate"]["pool_limit_respected"] is True
    assert (report["runtime"]["resources_before_drain"]["pool_entries"]
            <= report["meta"]["pool_max_conns"])
    assert report["aggregate"]["tokens"]["estimated"] is True
    assert out["gate_passed"] is True
    assert out["network_blocked_attempts"] == 0
    assert report["aggregate"]["gate"]["passed"] is True
    assert all(v["n"] == 1 and v["ok"] == 1 for v in report["aggregate"]["summary_by_type"].values())
    assert report["runtime"]["resources_before_drain"] is not None
    assert report["runtime"]["resources_after_drain"]["pool_entries"] == 0
    assert report["runtime"]["allocation_snapshots"][-1]["label"] == "after_drain"
    conv = report["aggregate"]["conversations"]
    assert conv["slots_observed"] == 1
    assert conv["cross_marker_violations"] == 0
    assert report["runtime"]["resources_before_drain"]["sessions"] <= 3
    assert report["runtime"]["resources_before_drain"]["conv_locks"] <= 4
    assert all(v["first_useful_latency"]["n"] == 1
               and v["first_useful_latency"]["missing"] == 0
               for v in report["aggregate"]["summary_by_type"].values())
    assert "messages" not in json.dumps(report)


def test_gateway_com_server_pre_importado_preserva_caminhos(
        tmp_path, monkeypatch):
    import server
    original = {key: getattr(server, key) for key in (
        "API_KEY_FILE", "TASK_STATE_FILE", "SESSIONS_FILE", "NODES_FILE",
        "LEGACY_NODE_FILE", "MEDIA_MAP_FILE")}
    original_state = dict(server.state)
    original_sys_path = list(sys.path)
    original_client = server.MuseClient
    original_node_ids = server._load_node_ids
    sentinel = tmp_path / "original-sessions.json"
    sentinel.write_text("sentinela", encoding="utf-8")
    monkeypatch.setattr(server, "SESSIONS_FILE", sentinel)
    assert soak.run_offline_gateway(
        requests=16, checkpoint_every=16, virtual_duration_s=1
    )["aggregate"]["ok"] == 16
    assert sentinel.read_text(encoding="utf-8") == "sentinela"
    assert server.SESSIONS_FILE == sentinel
    assert all(getattr(server, key) == val
               for key, val in original.items() if key != "SESSIONS_FILE")
    assert server.state == original_state
    assert sys.path == original_sys_path
    assert server.MuseClient is original_client
    assert server._load_node_ids is original_node_ids


def test_preview_gateway_e_real_sem_caps_nao_carrega_chave(
        capsys, monkeypatch):
    monkeypatch.delenv("MUSE_API_KEY", raising=False)
    assert soak.main(["--preview", "--offline-gateway",
                      "--requests", "1000"]) == 0
    plan = _json_out(capsys)
    assert plan["traffic"] is False and plan["api_key_loaded"] is False
    assert plan["requests_planned"] == 1000
    assert soak.main(["--run"]) == 2
    assert "error" in _json_out(capsys)


def test_sse_uso_terminal_uma_vez_e_ping_nao_e_conteudo():
    payload = (
        b": ping\n\n"
        b'data: {"choices":[{"delta":{}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
        b'data: {"choices":[],"usage":{"prompt_tokens":10,'
        b'"completion_tokens":1,"estimated":true}}\n\n'
        b"data: [DONE]\n\n")
    result = soak._read_sse(io.BytesIO(payload), soak.time.monotonic())
    assert result["sse_done"] is True
    assert result["sse_chars"] == 2
    assert result["ttft_s"] is not None
    assert soak._usage_of(result) == {"input_tokens": 10, "output_tokens": 1}


def test_real_stop_em_erro_uso_ausente_e_teto_sem_rede():
    def instance():
        return soak.Soak("http://127.0.0.1:18081", "fake", 8, 1,
                         max_calls=50, max_duration_s=60,
                         budget_tokens=100)
    ok = {"status": 200, "latency_s": 0.01, "attempts": 1,
          "error": None, "payload": {"usage": {
              "prompt_tokens": 60, "completion_tokens": 45}}}
    s = instance()
    s.record("load", "chat", ok)
    assert s.check_stop() == "budget_tokens_reached"
    missing = instance()
    missing.record("load", "chat", {**ok, "payload": {}})
    assert missing.check_stop() == "usage_unavailable"
    denied = instance()
    denied.record("load", "chat", {**ok, "status": 401})
    assert denied.check_stop() == "account_error"


def test_parse_asgi_ttft_fragmentado_e_ausente():
    resp = {"status": 200, "body": b"", "chunks": [
        (0.1, b'data: {"choices":[{"delta":{"content":""}}],'
              b'"text":"metadado"}' + bytes([10, 10])),
        (0.2, b'data: {"choices":[{"delta":{"content":"O'),
        (0.3, b'K"}}]}' + bytes([10, 10])
              + b'data: [DONE]' + bytes([10, 10]))]}
    out = soak._parse_asgi("chat_stream_sse", resp)
    assert out["text"] == "OK" and out["sse_done"] is True
    assert out["first_useful_s"] == 0.3
    vazio = soak._parse_asgi("compaction", {
        "status": 200, "chunks": [(0.4, b"{}")], "body": b"{}"})
    assert vazio["first_useful_s"] is None


def test_bloqueio_rede_externa_cobre_udp_e_dns_e_restaura():
    originais = (socket.socket.sendto, socket.gethostbyname,
                 socket.gethostbyname_ex, socket.getaddrinfo)
    with soak._ExternalNetworkBlock() as block:
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            with pytest.raises(OSError):
                udp.sendto(b"x", ("8.8.8.8", 53))
        finally:
            udp.close()
        with pytest.raises(OSError):
            socket.gethostbyname("example.com")
        with pytest.raises(OSError):
            socket.gethostbyname_ex("example.com")
        assert block.blocked_attempts == 3
        # loopback literal nao e bloqueado (sem DNS externo)
        assert socket.gethostbyname("127.0.0.1") == "127.0.0.1"
    assert (socket.socket.sendto, socket.gethostbyname,
            socket.gethostbyname_ex, socket.getaddrinfo) == originais


def test_fake_detecta_marker_de_outra_conversa():
    fake = soak._SimulatedMuseClient
    fake.reset_counters()
    fake._observe("sid-1", "SOAKCONV-1-0 SOAKMARK-1-0-0", None)
    fake._observe("sid-1", "SOAKMARK-1-1-1", None)
    assert fake.cross_marker_violations >= 1
    assert fake.session_slot_violations == 1
    fake.reset_counters()
