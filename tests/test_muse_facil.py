"""Isolated startup and setup regressions. No real account or model calls."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "muse_facil.py"
SPEC = importlib.util.spec_from_file_location("muse_facil", ENTRY)
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)


def free_port():
    with socket.socket() as sock:
        sock.bind((app.HOST, 0))
        return sock.getsockname()[1]


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Muse teste á & ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        clean = {k: v for k, v in os.environ.items()
                 if not k.upper().startswith(("MUSE_", "OPENCODE_")) and k.upper() != "PORT"}
        env = patch.dict(os.environ, clean, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.prefs = patch.object(app, "LOCAL", self.root / "local")
        self.prefs.start()
        self.addCleanup(self.prefs.stop)
        for rel in app.REQUIRED:
            path = self.root / rel
            path.parent.mkdir(exist_ok=True)
            path.write_text("", encoding="utf-8")
        self.file = self.root / "conta de teste.txt"
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tsimulated-data-only\n",
            encoding="utf-8")
        self.folder = self.root / "config"
        self.state = self.root / "estado"

    def test_preflight(self):
        app.preflight(self.root, self.file, free_port())
        (self.root / "server.py").unlink()
        with self.assertRaisesRegex(app.SetupError, "pasta"):
            app.preflight(self.root, self.file, free_port())

    def test_preflight_rejects_wrong_format_or_domain(self):
        self.file.write_text("any text file\n", encoding="utf-8")
        with self.assertRaisesRegex(app.SetupError, "Netscape"):
            app.preflight(self.root, self.file, free_port())
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".example.com\tTRUE\t/\tTRUE\t0\tsession\tvalue\n",
            encoding="utf-8")
        with self.assertRaisesRegex(app.SetupError, "muse.ai"):
            app.preflight(self.root, self.file, free_port())
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            "#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tvalue\n",
            encoding="utf-8")
        app.preflight(self.root, self.file, free_port())

    def test_preflight_rejects_missing_or_expired_session(self):
        # cookie muse.ai presente, mas sem hatch_sess: erro claro na
        # janela em vez de falha generica de sessao depois de iniciar.
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".muse.ai\tTRUE\t/\tTRUE\t0\ttheme\tdark\n",
            encoding="utf-8")
        with self.assertRaisesRegex(app.SetupError, "hatch_sess"):
            app.preflight(self.root, self.file, free_port())
        # hatch_sess com expiry no passado: expirado, re-exportar.
        passado = int(time.time()) - 3600
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            f".muse.ai\tTRUE\t/\tTRUE\t{passado}\thatch_sess\told\n",
            encoding="utf-8")
        with self.assertRaisesRegex(app.SetupError, "expirou"):
            app.preflight(self.root, self.file, free_port())
        # session cookie (expiry 0): sem prazo para julgar, passa.
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tok\n",
            encoding="utf-8")
        app.preflight(self.root, self.file, free_port())
        # expiry futuro passa.
        futuro = int(time.time()) + 86400
        self.file.write_text(
            "# Netscape HTTP Cookie File\n"
            f".muse.ai\tTRUE\t/\tTRUE\t{futuro}\thatch_sess\tok\n",
            encoding="utf-8")
        app.preflight(self.root, self.file, free_port())

    def test_ready_message_ignores_ansi_colors(self):
        plain = b"INFO:     Uvicorn running on http://127.0.0.1:50137 (Press CTRL+C to quit)\n"
        colored = (b"\x1b[32mINFO\x1b[0m:     Uvicorn running on "
                   b"\x1b[1mhttp://127.0.0.1:50137\x1b[0m (Press CTRL+C to quit)\n")
        self.assertTrue(app.line_is_ready(plain, 50137))
        self.assertTrue(app.line_is_ready(colored, 50137))
        self.assertFalse(app.line_is_ready(colored, 50138))

    def test_missing_or_empty(self):
        path = self.root / "missing.txt"
        with self.assertRaisesRegex(app.SetupError, "Selecione"):
            app.preflight(self.root, path, free_port())
        Path(str(path) + ".txt").touch()
        with self.assertRaisesRegex(app.SetupError, "dois"):
            app.preflight(self.root, path, free_port())
        path.touch()
        with self.assertRaisesRegex(app.SetupError, "vazio"):
            app.preflight(self.root, path, free_port())

    def test_existing_server_is_untouched(self):
        with socket.socket() as listener:
            listener.bind((app.HOST, 0))
            listener.listen()
            with self.assertRaisesRegex(app.SetupError, "Porta"):
                app.preflight(self.root, self.file, listener.getsockname()[1])
            with socket.create_connection(listener.getsockname(), timeout=2):
                conn, _ = listener.accept()
                conn.close()

    def test_paths_and_port(self):
        self.assertEqual(app.settings(self.root), (self.root, self.root / "cookies-muse.txt", 18081))
        os.environ.update(PORT="18091", MUSE_STATE_DIR="estado", MUSE_COOKIES=str(self.file))
        self.assertEqual(app.settings(self.root), (self.state, self.file, 18091))
        for value in ["zero", "0", "-1", "65536"]:
            os.environ["PORT"] = value
            with self.assertRaises(app.SetupError):
                app.settings(self.root)

    def test_venv_not_overwritten(self):
        venv = self.root / ".venv"
        venv.mkdir()
        keep = venv / "existing"
        keep.write_bytes(b"still here")
        with self.assertRaisesRegex(app.SetupError, "incompleta"):
            app.prepare(self.root, lambda msg: None)
        self.assertEqual(keep.read_bytes(), b"still here")

    def test_first_start_repeat_and_requirements_change(self):
        commands = []

        def pretend(args, cwd, *timeout):
            commands.append([str(a) for a in args])
            if "venv" in args:
                exe = Path(args[-1]) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
                exe.parent.mkdir(parents=True)
                exe.touch()
                (self.root / ".venv" / "pyvenv.cfg").touch()
            return True
        with patch.object(app, "run_ok", pretend):
            for count in [1, 1, 2]:
                if count == 2:
                    (self.root / "requirements.txt").write_bytes(b"# changed\n")
                app.prepare(self.root, lambda msg: None)
                self.assertEqual(sum("install" in c for c in commands), count)
        self.assertEqual(sum("venv" in c for c in commands), 1)

    def test_override_never_installs_packages(self):
        os.environ["MUSE_GW_PYTHON"] = sys.executable
        with patch.object(app, "run_ok", return_value=True) as run:
            self.assertEqual(app.prepare(self.root, lambda msg: None), Path(sys.executable))
            self.assertTrue(all("pip" not in c.args[0] for c in run.call_args_list))

    def test_install_failure_does_not_mark_ready(self):
        venv = self.root / ".venv"
        exe = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        exe.parent.mkdir(parents=True)
        exe.touch()
        (venv / "pyvenv.cfg").touch()
        with patch.object(app, "run_ok", side_effect=[True, False]):
            with self.assertRaisesRegex(app.SetupError, "pip"):
                app.prepare(self.root, lambda msg: None)
        self.assertFalse((venv / ".muse-deps-v1").exists())

    def test_portable_needs_no_venv(self):
        with patch.object(app, "FROZEN", True), patch.object(app, "run_ok") as run:
            self.assertEqual(app.settings(self.root)[0], app.LOCAL / "state")
            self.assertEqual(app.prepare(self.root, lambda msg: None), Path(sys.executable))
            run.assert_not_called()

    def test_client_versions_and_references(self):
        for version, group, field in [(1, "provider", "options"), (2, "providers", "settings")]:
            folder = self.folder / str(version)
            dest, new = app.save_config(folder, version, self.state, 18082)
            self.assertTrue(new)
            provider = json.loads(dest.read_text(encoding="utf-8"))[group]["muse"]
            ref = provider[field]["apiKey"]
            self.assertEqual(ref, "{file:" + (self.state / "gateway-api-key.txt").as_posix() + "}")
            self.assertEqual(provider[field]["baseURL"], "http://127.0.0.1:18082/v1")
            self.assertIn("muse", provider["models"])

    def test_never_overwrite(self):
        for name in ("opencode.jsonc", "opencode.json", "config.json"):
            folder = self.folder / name
            folder.mkdir(parents=True)
            original = folder / name
            raw = b'// do not reformat\n{"custom": 1,}\n'
            original.write_bytes(raw)
            for _ in range(2):
                dest, active = app.save_config(folder, 2, self.state, 18081)
                self.assertFalse(active)
                self.assertNotEqual(original, dest)
                self.assertEqual(original.read_bytes(), raw)
            self.assertEqual(len(list(folder.glob("*.exemplo.json"))), 1)

    def test_env_secret_never_in_config(self):
        os.environ["MUSE_API_KEY"] = "do-not-write-this"
        os.environ["OPENCODE_CONFIG"] = "custom.json"
        dest, active = app.save_config(self.folder, 2, self.state, 18081)
        self.assertFalse(active)
        text = dest.read_text(encoding="utf-8")
        self.assertNotIn("do-not-write-this", text)
        self.assertIn("{env:MUSE_API_KEY}", text)

    def test_preferences_store_path_only(self):
        app.remember(self.root, self.file)
        data = app.pick_prefs(self.root)
        self.assertEqual(data, {"arquivo": str(self.file)})
        self.assertNotIn("simulated-data-only", str(data))

    def test_another_project_must_select_its_own_file(self):
        app.remember(self.root, self.file)
        self.assertEqual(app.pick_prefs(self.root / "other"), {})

    def test_http_checks(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                self.send_response(self.server.status)
                self.send_header("Location", "/never-follow")
                self.end_headers()
                self.wfile.write(self.server.payload)
            def log_message(self, *args):
                pass
        os.environ["MUSE_API_KEY"] = "ephemeral-dummy"
        with HTTPServer((app.HOST, 0), Handler) as httpd:
            port = httpd.server_port
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                httpd.status, httpd.payload = 200, b'{"ok": true}'
                app.check_health(port, self.state)
                for status, body in [(200, b'{"ok":false}'), (200, b'{"ok":"true"}'),
                                     (302, b""), (401, b""), (403, b""), (502, b""), (200, b"BAD")]:
                    httpd.status, httpd.payload = status, body
                    with self.assertRaises(app.SetupError) as exc:
                        app.check_health(port, self.state)
                    self.assertNotIn("ephemeral-dummy", str(exc.exception))
            finally:
                httpd.shutdown()
                thread.join(2)
        self.assertEqual(seen, [("/healthz", "Bearer ephemeral-dummy")] * 8)

    def test_worker_lifecycle(self):
        # Real local HTTP server, with a substitute backend that has no upstream.
        (self.root / "server.py").write_text(FAKE, encoding="utf-8")
        port = free_port()
        proc = app.Running(self.root, Path(sys.executable), self.state, self.file, port)
        try:
            proc.verify()
            self.assertTrue(proc.alive())
            self.assertEqual((self.state / "gateway-api-key.txt").read_text(), "local-sample")
        finally:
            proc.close()
        self.assertFalse(proc.alive())


FAKE = '''
import os, sys
from pathlib import Path
import uvicorn

async def handler(scope, receive, send):
    ok = (scope["path"] == "/healthz" and
          dict(scope["headers"]).get(b"authorization") == b"Bearer local-sample")
    await send({"type": "http.response.start", "status": 200 if ok else 401, "headers": []})
    await send({"type": "http.response.body", "body": b'{"ok":true}'})

def main():
    assert sys.argv[1:4] == ["--host", "127.0.0.1", "--port"]
    assert Path(os.environ["MUSE_COOKIES"]).is_file()
    path = Path(os.environ["MUSE_STATE_DIR"]) / "gateway-api-key.txt"
    path.write_text("local-sample")
    uvicorn.run(handler, host=sys.argv[2], port=int(sys.argv[4]), lifespan="off")
'''


if __name__ == "__main__":
    unittest.main()
