"""Cobertura offline do smoke E2E opt-in (TEST-02).

Nenhum teste aqui faz rede: o app roda via ASGI com client fake, e o script
so e executado nos caminhos que param antes de qualquer request. O smoke
real continua opt-in em ``scripts/e2e_smoke.py``.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
from server import ConnPool  # noqa: E402

TEST_API_KEY = "k-e2e-smoke-test-123456789"
TEST_PORT = 18081
# Host precisa estar no ALLOWED_HOSTS do GatewayGuard, como no contrato SDK.
TEST_BASE = "http://127.0.0.1"
FAKE_ANSWER = "Resposta offline do client fake."


def _import_httpx():
    # Mesmo par httpx2/httpx usado por tests/test_sdk_contract.py.
    try:
        import httpx2 as hx  # type: ignore[import-not-found]
        return hx
    except ImportError:
        return pytest.importorskip("httpx", reason="httpx/httpx2 nao instalado")


class FakeMuseClient:
    """Client fake minimo: registra chats e nunca toca a rede."""

    recorded_chats: list[dict] = []
    _sid_seq = 0

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self.cookies_file = cookies_file
        self.shared = shared
        self._vm_id = vm_id or "vm-e2e-smoke-test"
        self._closed = False
        self._gen = 1
        self._reg_lock = asyncio.Lock()
        self._reg_gen = None
        self._reg_commands = None
        self._last_reg_args = None
        self.ws = types.SimpleNamespace(
            state=types.SimpleNamespace(name="OPEN"))

    @classmethod
    def reset(cls) -> None:
        cls.recorded_chats.clear()
        cls._sid_seq = 0

    async def connect(self) -> None:
        self._closed = False

    async def close(self) -> None:
        self._closed = True

    async def open_session(self) -> str:
        FakeMuseClient._sid_seq += 1
        return f"sid-e2e-smoke-{FakeMuseClient._sid_seq}"

    async def request(self, method, path, timeout=None):
        # Usado pelo /healthz; offline e sempre saudavel.
        return 200, {"ok": True}

    async def _register_device_commands_impl(self, wanted, node_id=None,
                                             display_name=None):
        return {"ok": True}

    async def _cancel_chat(self, session_id: str) -> None:
        return None

    async def chat(self, session_id: str, prompt: str, items=None):
        FakeMuseClient.recorded_chats.append({
            "session_id": session_id,
            "prompt": prompt,
            "items": copy.deepcopy(items),
        })
        yield {"type": "event", "event": "delta.text_append",
               "payload": {"text": FAKE_ANSWER}}
        yield {"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}

    async def continue_turn(self, session_id: str, invoke_results: list,
                            pre_text: str = ""):
        yield {"type": "event", "event": "delta.text_append",
               "payload": {"text": FAKE_ANSWER}}
        yield {"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}


class FakeMetricsHistory:
    """Historico em memoria com a superficie que /metrics consome."""

    mem_cheia = False

    def __init__(self):
        self.records: list[dict] = []

    def append(self, record: dict) -> None:
        self.records.append(record)

    def tail(self, limit: int) -> list[dict]:
        return list(self.records[-limit:])


@pytest.fixture()
def gateway_env(monkeypatch, tmp_path):
    """App real com pool/client fake, no padrao de test_sdk_contract.py."""
    FakeMuseClient.reset()
    monkeypatch.setenv("MUSE_PREWARM", "0")
    monkeypatch.setattr(server, "MuseClient", FakeMuseClient)
    monkeypatch.setattr(server, "_load_node_ids",
                        lambda n: [f"node-{i}" for i in range(n)])
    monkeypatch.setattr(server, "SESSIONS_FILE", tmp_path / "sessions.json")

    # Mutacao in-place: o GatewayGuard guarda a referencia deste dict.
    saved_state = dict(server.state)
    server.state.clear()
    pool = ConnPool("dummy-cookies.txt", max_conns=4)
    server.state.update({
        "api_key": TEST_API_KEY,
        "port": TEST_PORT,
        "session": "auto",
        "cookies_file": "dummy-cookies.txt",
        "sessions": {},
        "pending_invokes": {},
        "command_names": {},
        "conv_locks": {},
        "pool": pool,
        "metrics_history": FakeMetricsHistory(),
    })
    try:
        yield FakeMuseClient
    finally:
        asyncio.run(pool.close_all())
        server.state.clear()
        server.state.update(saved_state)


def _http_client():
    hx = _import_httpx()
    return hx.AsyncClient(
        transport=hx.ASGITransport(app=server.app),
        base_url=TEST_BASE,
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    )


def test_invalid_attachment_bytes_never_reach_backend_items(
        gateway_env, monkeypatch):
    # Instrumenta o resolver real: prova entrada, saida e o que o backend
    # fake recebeu, sem depender de nenhuma frase gerada por modelo.
    invalid_bytes = b"MZ not a pdf"
    invalid_b64 = base64.b64encode(invalid_bytes).decode("ascii")
    user_text = "Texto do usuario TEST-02: preserve esta frase."
    resolver_calls: list[dict] = []
    real_resolve = server._resolve_attachment_items_with_status

    async def recording_resolve(items):
        kept, dropped = await real_resolve(items)
        resolver_calls.append({
            "input": copy.deepcopy(items),
            "kept": copy.deepcopy(kept),
            "dropped": list(dropped),
        })
        return kept, dropped

    monkeypatch.setattr(server, "_resolve_attachment_items_with_status",
                        recording_resolve)

    async def run():
        async with _http_client() as http:
            return await http.post("/v1/chat/completions", json={
                "model": "muse",
                "stream": False,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "input_file", "filename": "invalid.pdf",
                     "file_data": "data:application/pdf;base64," + invalid_b64},
                ]}],
            })

    response = asyncio.run(run())

    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    assert content.strip()

    # A validacao de magic bytes barra o anexo ja no parse: o resolver e
    # instrumentado justamente para provar que nem ele recebe os bytes.
    assert resolver_calls == [{"input": [], "kept": [], "dropped": []}]
    assert invalid_b64 not in str(resolver_calls)

    # O backend fake recebeu texto e placeholder, mas nenhum byte do anexo.
    assert len(gateway_env.recorded_chats) == 1
    chat = gateway_env.recorded_chats[0]
    assert not chat["items"]
    assert user_text in chat["prompt"]
    assert "[file unavailable: invalid.pdf" in chat["prompt"]
    assert invalid_b64 not in str(chat)
    assert invalid_bytes.decode("ascii") not in str(chat)


def test_auxiliary_endpoints_offline(gateway_env):
    async def run():
        async with _http_client() as http:
            upload = await http.post("/fs/upload", json={})
            metrics = await http.get("/metrics")
            healthz = await http.get("/healthz")
            return upload, metrics, healthz

    upload, metrics, healthz = asyncio.run(run())

    assert upload.status_code == 404
    assert metrics.status_code == 200
    assert "agregados" in metrics.json()
    assert "registros" in metrics.json()
    assert healthz.status_code == 200
    assert healthz.json()["ok"] is True


def _run_script(args: list[str], extra_env: dict | None = None):
    # Remove qualquer opt-in herdado: os dois testes do script param antes
    # da rede por construcao.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("MUSE_E2E_")}
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "e2e_smoke.py"), *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _json_lines(output: str) -> list[dict]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def test_e2e_smoke_script_without_opt_in_exits_zero():
    result = _run_script([])

    assert result.returncode == 0
    assert result.stderr == ""
    result.stdout.encode("ascii")
    lines = _json_lines(result.stdout)
    assert len(lines) == 1
    assert lines[0]["case"] == "skipped"
    assert "MUSE_E2E_SMOKE=1" in lines[0]["reason"]
    assert "--run" in lines[0]["reason"]


def test_e2e_smoke_script_run_without_api_key_fails_before_network():
    # Base inalcançavel de proposito: se tentasse rede, o erro seria outro.
    result = _run_script(
        ["--run"], {"MUSE_E2E_BASE_URL": "http://127.0.0.1:9"})

    assert result.returncode != 0
    assert result.stderr == ""
    result.stdout.encode("ascii")
    lines = _json_lines(result.stdout)
    assert len(lines) == 1
    assert "MUSE_E2E_API_KEY" in lines[0]["error"]


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "True"])
def test_e2e_smoke_opt_in_case_insensitive(value):
    # Sem API key, opt-in reconhecido para antes da rede pedindo a key;
    # se pulasse, sairia 0 com case=skipped.
    result = _run_script([], {"MUSE_E2E_SMOKE": value})
    assert result.returncode == 2
    assert result.stderr == ""
    lines = _json_lines(result.stdout)
    assert len(lines) == 1
    assert "MUSE_E2E_API_KEY" in lines[0]["error"]


@pytest.mark.parametrize("base", [
    "http://evil.example", "https://evil.example:8443",
    "http://127.0.0.1.evil.example", "http://user@127.0.0.1:18081",
    "ftp://127.0.0.1", "http://192.168.0.10:18081",
])
def test_e2e_smoke_base_nao_loopback_rejeitada_antes_da_rede(base):
    result = _run_script([], {
        "MUSE_E2E_SMOKE": "true",
        "MUSE_E2E_API_KEY": "k-nao-deve-vazar",
        "MUSE_E2E_BASE_URL": base,
    })
    assert result.returncode == 2
    assert result.stderr == ""
    result.stdout.encode("ascii")
    assert "k-nao-deve-vazar" not in result.stdout
    lines = _json_lines(result.stdout)
    assert len(lines) == 1
    assert "loopback" in lines[0]["error"]
