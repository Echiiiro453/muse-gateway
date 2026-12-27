"""Windows-only integration probe. Run manually with PyInstaller 6.22.3.

Builds a disposable, instrumented worker, never a distributable release.
The real Gateway runs its lifespan in process instead of serving a socket.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
MSG = "Encontrei um problema ao responder. Tente novamente."

# Only the disposable copy has this adapter. server.py from the checkout is
# copied byte-for-byte as gateway_under_test.py. No runtime switches in product.
ADAPTER = r'''
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys
import uvicorn
import gateway_under_test as gateway


class Pool:
    max_conns = 1
    standby_n = 0

    def start_idle_sweeper(self):
        pass

    async def prewarm(self):
        pass

    async def close_all(self):
        pass

    @asynccontextmanager
    async def acquire(self, key, **kwargs):
        assert key.startswith("compact:")
        self.client = self
        yield self

    async def open_session(self):
        return "synthetic-session"

    def forget_session(self, sid):
        self.forgotten = sid

    async def chat(self, sid, prompt, items=None):
        assert "PRIVATE_PROMPT" in prompt
        for text in ("Encontrei um problema ao ", "responder. Tente novamente."):
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"text": text}}
        yield {"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}


class Request:
    scope = {"path": "/v1/chat/completions"}

    async def is_disconnected(self):
        return False

    async def json(self):
        return {"model": "muse-compaction", "user": "PRIVATE_USER",
                "messages": [{"role": "user", "content": "PRIVATE_PROMPT"}]}


async def exercise(app):
    pool = gateway.state["pool"] = Pool()
    async with app.router.lifespan_context(app):
        response = await gateway.oa_chat(Request())
        assert response.status_code == 502 and pool.forgotten == "synthetic-session"
    state = Path(os.environ["MUSE_STATE_DIR"])
    (state / "probe.txt").write_text(
        f"frozen={bool(getattr(sys, 'frozen', False))} HTTP={response.status_code}")


def main():
    uvicorn.run = lambda app, **kw: asyncio.run(exercise(app))
    gateway.main()


if __name__ == "__main__":
    main()
'''


def check(state, mode):
    marker = (state / "probe.txt").read_text()
    assert marker == f"frozen={mode == 'portable'} HTTP=502"
    metrics = state / "metrics_history.jsonl"
    journal = state / "turns_journal.jsonl"
    assert (state / "metrics_history.jsonl.old").stat().st_size > 5 * 1024**2
    for path in (metrics, journal):
        raw = path.read_text(encoding="utf-8")
        assert "PRIVATE" not in raw and MSG not in raw
    row = json.loads(metrics.read_text(encoding="utf-8"))
    start, end = map(json.loads, journal.read_text(encoding="utf-8").splitlines())
    assert start["id"] == end["id"] == row["turn_id"]
    assert row["route"] == "compaction" and row["signal"] == "model=muse-compaction"
    assert row["terminal"] == "completed" and row["outcome"] == "failure"
    assert row["reason"] == end["reason"] == "provider_failure_text"
    assert row["client_acceptance"] == "unknown" and not row["ok"] and not end["ok"]
    assert row["chunks"] == 2 and row["chars"] == len(MSG)
    print(mode, marker, "exit=0 rotation=ok journal=ok private_markers=absent")
    print(json.dumps({k: row[k] for k in (
        "ts", "turn_id", "dur_ms", "route", "signal", "api", "stream", "chunks",
        "chars", "terminal", "outcome", "reason", "ok", "client_acceptance")}))


def run(lab):
    for folder in ("muse", "scripts"):
        (lab / folder).mkdir()
    for path in [*sorted((ROOT / "muse").glob("*.py")),
                 ROOT / "scripts/muse_facil.py", ROOT / "scripts/start_gateway.cmd"]:
        shutil.copyfile(path, lab / path.relative_to(ROOT))
    shutil.copyfile(ROOT / "server.py", lab / "gateway_under_test.py")
    (lab / "server.py").write_text(ADAPTER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("MUSE_", "OPENCODE_", "PYINSTALLER_"))}
    for name in ("TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                 "PYINSTALLER_CONFIG_DIR"):
        env[name] = str(lab)
    env.update(PORT="0", MUSE_GW_PYTHON=sys.executable, MUSE_API_KEY="PRIVATE_SYNTHETIC",
               MUSE_KEEPALIVE_S="0", MUSE_WATCHDOG_S="0", MUSE_PREWARM="0",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    build = [sys.executable, "-B", "-m", "PyInstaller", "--onedir", "--console",
             "--noupx", "--hide-console", "hide-early", "--name", "MuseGateway",
             "--paths", ".", "--collect-submodules", "uvicorn", "--collect-submodules",
             "muse", "--collect-data", "certifi", "--copy-metadata", "uvicorn",
             "--log-level", "ERROR", "scripts/muse_facil.py"]
    subprocess.run(build, cwd=lab, env=env, timeout=300, check=True)
    exe = lab / "dist/MuseGateway/MuseGateway.exe"
    print("MuseGateway.exe SHA256", hashlib.sha256(exe.read_bytes()).hexdigest())
    for mode in ("python", "portable", "scheduler"):
        state = lab / mode
        state.mkdir()
        env.update(MUSE_STATE_DIR=str(state), MUSE_MEDIA_CACHE_DIR=str(state / "media"))
        # Valid JSONL, above the production rotation threshold on first append.
        (state / "metrics_history.jsonl").write_bytes(b"{}" + b" " * (5 * 1024**2) + b"\n")
        if mode == "scheduler":
            cmd = ["cmd.exe", "/d", "/c", r"scripts\start_gateway.cmd"]
        else:
            cmd = ([str(exe)] if mode == "portable" else
                   [sys.executable, "-I", "-X", "utf8", "scripts/muse_facil.py"])
            cmd += ["--muse-worker", "--host", "127.0.0.1", "--port", "0"]
        # Keep stdin open until worker exit, as the assistant does. No listener.
        with subprocess.Popen(cmd, cwd=lab, env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL) as child:
            try:
                code = child.wait(timeout=45)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            assert code == 0, (mode, code)
        check(state, mode)
    assert not (lab / "metrics_history.jsonl").exists()


if __name__ == "__main__":
    if os.name != "nt" or not __debug__:
        raise SystemExit("Requires Windows and assertions enabled")
    with tempfile.TemporaryDirectory(dir=ROOT / ".venv", prefix="p0-probe-") as tmp:
        run(Path(tmp))
