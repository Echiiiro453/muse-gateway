"""Isolated startup and setup regressions. No real account or model calls."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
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


def fragment_body(text):
    # Corpo JSON de um fragmento .jsonc: descarta só as linhas de comentário.
    return json.loads("\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("//")))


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
            self.assertEqual(dest.name, "opencode.json")
            data = json.loads(dest.read_text(encoding="utf-8"))
            provider = data[group]["muse"]
            ref = provider[field]["apiKey"]
            self.assertEqual(ref, "{file:" + (self.state / "gateway-api-key.txt").as_posix() + "}")
            self.assertEqual(provider[field]["baseURL"], "http://127.0.0.1:18082/v1")
            self.assertIn("muse", provider["models"])
            if version == 1:
                # V1 preservado: sem alias de resumo e sem bloco de agentes.
                self.assertEqual(set(data), {"provider"})
                self.assertEqual(set(provider["models"]), {"muse"})
                self.assertEqual(provider["npm"], "@ai-sdk/openai-compatible")
                self.assertIs(provider["models"]["muse"]["tool_call"], True)
            else:
                self.assertEqual(provider["package"],
                                 "@opencode/ai/providers/openai-compatible")
                self.assertEqual(set(provider["models"]), {"muse", "muse-compaction"})
                resumo = provider["models"]["muse-compaction"]
                self.assertEqual(resumo["name"], "Muse • somente resumo")
                self.assertEqual(resumo["limit"], provider["models"]["muse"]["limit"])
                self.assertEqual(resumo["limit"], {"context": 200000, "output": 32768})
                self.assertEqual(data["agents"],
                                 {"compaction": {"model": "muse/muse-compaction"}})

    def test_v2_then_v1_preserve_coexisting_json_and_jsonc(self):
        # First install: inspect the actual profile, not config_for's return value.
        profile, active = app.save_config(self.folder, 2, self.state, 18082)
        self.assertTrue(active)
        v2 = json.loads(profile.read_bytes())
        self.assertEqual(set(v2["providers"]["muse"]["models"]), {"muse", "muse-compaction"})
        self.assertEqual(v2["agents"]["compaction"]["model"], "muse/muse-compaction")

        # Operator changes the agent and adds a second configuration.
        v2["agents"]["compaction"]["model"] = "other/summary"
        jsonc = self.folder / "config.jsonc"
        originals = {
            profile: (json.dumps(v2, indent=2).replace("\n", "\r\n") + "\r\n").encode(),
            jsonc: b'// keep comment\r\n{"custom": true,}\r\n',
        }
        for path, raw in originals.items():
            path.write_bytes(raw)

        fragment, active = app.save_config(self.folder, 2, self.state, 18082)
        self.assertFalse(active)
        self.assertIn("CONFLITO DETECTADO", fragment.read_text(encoding="utf-8"))
        legacy, active = app.save_config(self.folder, 1, self.state, 18082)
        self.assertFalse(active)
        v1 = json.loads(legacy.read_bytes())
        self.assertEqual(set(v1), {"provider"})
        self.assertEqual(set(v1["provider"]["muse"]["models"]), {"muse"})
        self.assertIn("options", v1["provider"]["muse"])
        self.assertEqual(set(self.folder.iterdir()), {profile, jsonc, fragment, legacy})
        for path, raw in originals.items():
            self.assertEqual(path.read_bytes(), raw)

    def test_v2_compaction_limits_are_independent_copies(self):
        data = app.config_for(2, self.state, 18081)
        models = data["providers"]["muse"]["models"]
        models["muse"]["limit"]["context"] = 1
        self.assertEqual(models["muse-compaction"]["limit"]["context"], 200000)
        with self.assertRaises(app.SetupError):
            app.config_for(3, self.state, 18081)

    def test_never_overwrite(self):
        for name in ("opencode.jsonc", "opencode.json", "config.json", "config.jsonc"):
            folder = self.folder / name
            folder.mkdir(parents=True)
            original = folder / name
            raw = (b'// do not reformat\r\n{"custom": 1,}\r\n'
                   if name.endswith(".jsonc") else
                   b'{ "providers": {"other": {"models": {}}}, "custom": 1 }\r\n')
            original.write_bytes(raw)
            dests = set()
            for _ in range(2):
                dest, active = app.save_config(folder, 2, self.state, 18081)
                self.assertFalse(active)
                self.assertNotEqual(original, dest)
                # Existente preservado byte a byte, nas duas chamadas.
                self.assertEqual(original.read_bytes(), raw)
                dests.add(dest)
            self.assertEqual(len(dests), 1)
            self.assertEqual(len(list(folder.glob("*.exemplo.jsonc"))), 1)
            text = dest.read_text(encoding="utf-8")
            # Sem agents.compaction.model: caso normal, sem aviso de conflito.
            for trecho in ("Merge manual", "Reversão", "Sem conflito detectado",
                           "agents.compaction", "outro provedor", "somente resumo"):
                self.assertIn(trecho, text)
            self.assertNotIn("CONFLITO DETECTADO", text)
            self.assertNotIn("AVISO de conflito", text)
            self.assertEqual(fragment_body(text), app.config_for(2, self.state, 18081))

    def test_v2_fragment_warns_about_agent_and_provider_conflict(self):
        # Config sintética já com outro provedor e outro agente de resumo:
        # nada é sobrescrito; o fragmento separado avisa do conflito.
        self.folder.mkdir(parents=True)
        original = self.folder / "opencode.jsonc"
        raw = ('// minha config\n'
               '{"providers": {"outro": {"models": {"x": {}}}},\n'
               ' "agents": {"compaction": {"model": "outro/x"}},}\n').encode()
        original.write_bytes(raw)
        dest, active = app.save_config(self.folder, 2, self.state, 18081)
        self.assertFalse(active)
        self.assertEqual(original.read_bytes(), raw)
        text = dest.read_text(encoding="utf-8")
        self.assertIn("CONFLITO DETECTADO", text)
        self.assertIn("troque quem faz o resumo", text)
        self.assertIn("NÃO sobrescreva", text)
        self.assertNotIn("Sem conflito detectado", text)
        # O valor existente não é exposto no fragmento nem no aviso da GUI.
        self.assertNotIn("outro/x", text)
        aviso = app.config_notice(2, False, "conflict")
        self.assertIn("CONFLITO DETECTADO", aviso)
        self.assertNotIn("outro/x", aviso)
        body = fragment_body(text)
        self.assertEqual(body["agents"]["compaction"]["model"], "muse/muse-compaction")
        self.assertEqual(
            body["providers"]["muse"]["models"]["muse-compaction"]["name"],
            "Muse • somente resumo")

    def _status_of(self, raw, name="opencode.jsonc", custom=False):
        folder = self.folder / f"caso-{abs(hash((raw, name, custom))) % 10**8}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(raw if isinstance(raw, bytes) else raw.encode())
        return app.compaction_conflict_status(folder, custom=custom)

    def test_compaction_conflict_json_and_jsonc_positives(self):
        casos = [
            '{"agents": {"compaction": {"model": "outro/x"}}}',
            ('// topo\n{"agents": { /* bloco */ "compaction": '
             '{"model": "outro/x",},},}'),
            ('{"note": "https://example.invalid//a /* não é comentário */",'
             '"agents": {"compaction": {"model": "outro/x"}}}'),
            ('{"note": "a\\" // ainda string",'
             '"agents": {"compaction": {"model": "outro/x"}}} // fim'),
            ('{"agents": {"compaction": {'
             '/* "model": "muse/muse-compaction" */ "model": "outro/x"}}}'),
            '{"\\u0061gents": {"compaction": {"model": "outro/x"}}}',
            '{"agents": {"compaction": {"model": "modelo-solto"}}}',
        ]
        for raw in casos:
            with self.subTest(raw=raw[:40]):
                self.assertEqual(self._status_of(raw), "conflict")
        self.assertEqual(self._status_of(casos[1], "opencode.json"), "conflict")
        self.assertEqual(self._status_of(casos[0], "config.jsonc"), "conflict")

    def test_compaction_conflict_negatives(self):
        casos = [
            '{}',
            '{"agents": {}}',
            '{"agents": {"compaction": {}}}',
            '{"agents": {"compaction": {"model": "muse/muse-compaction"}}}',
            '{"agents": {"compaction": {"model": "muse/muse"}}}',
            '{"agents": {"compaction": {"model": ""}}}',
            '{"agents": {"compaction": {"model": null}}}',
            '{"agents": {"compaction": {"model": 42}}}',
            '{"agents": ["compaction"]}',
            '// {"agents": {"compaction": {"model": "outro/x"}}}\n{}',
            '/* {"agents": {"compaction": {"model": "outro/x"}}} */ {}',
            '{"note": "{\\"agents\\": {\\"compaction\\": {\\"model\\": \\"outro/x\\"}}}"}',
            ('{"note": "https://example.invalid//x",'
             '"agents": {"compaction": {"model": "muse/muse-compaction",},},}'),
        ]
        for raw in casos:
            with self.subTest(raw=raw[:40]):
                self.assertEqual(self._status_of(raw), "none")

    def test_compaction_conflict_unknown_never_claims_none(self):
        for raw in ['{"agents": ', '{"agents": {"compaction": {"model": "outro/x"}',
                    '/* sem fechar {}', '{"note": "sem fechar}', 'não é json']:
            with self.subTest(raw=raw[:30]):
                self.assertEqual(self._status_of(raw), "unknown")
        self.assertEqual(self._status_of('{}', custom=True), "unknown")
        self.assertEqual(
            self._status_of('{"agents": {"compaction": {"model": "outro/x"}}}',
                            custom=True), "conflict")
        folder = self.folder / "multi"
        folder.mkdir(parents=True)
        (folder / "opencode.json").write_text('{}', encoding="utf-8")
        (folder / "opencode.jsonc").write_text(
            '{"agents": {"compaction": {"model": "outro/x"}}}', encoding="utf-8")
        self.assertEqual(app.compaction_conflict_status(folder), "conflict")
        (folder / "opencode.jsonc").write_text('{quebrado', encoding="utf-8")
        self.assertEqual(app.compaction_conflict_status(folder), "unknown")

    def test_conflict_fragment_and_gui_preserve_choice_without_values(self):
        self.folder.mkdir(parents=True)
        original = self.folder / "opencode.jsonc"
        raw = ('// config sintética\n'
               '{"providers": {"provedor-secreto": {"settings": '
               '{"apiKey": "valor-secreto"}}},\n'
               ' "note": "https://example.invalid//x",\n'
               ' "agents": {"compaction": '
               '{"model": "provedor-secreto/modelo-secreto",},},}\n').encode()
        original.write_bytes(raw)
        dests = set()
        for _ in range(2):
            dest, active, status = app._save_config(self.folder, 2, self.state, 18081)
            self.assertEqual(status, "conflict")
            self.assertFalse(active)
            self.assertEqual(original.read_bytes(), raw)
            dests.add(dest)
        self.assertEqual(len(dests), 1)
        text = dest.read_text(encoding="utf-8")
        self.assertIn("CONFLITO DETECTADO", text)
        for segredo in ("provedor-secreto", "modelo-secreto", "valor-secreto"):
            self.assertNotIn(segredo, text)
            self.assertNotIn(segredo, app.config_notice(2, active, status))
        self.assertEqual(fragment_body(text), app.config_for(2, self.state, 18081))

    def test_normal_and_unknown_notices_differ_from_conflict(self):
        conflito = app.config_notice(2, False, "conflict")
        normal = app.config_notice(2, False, "none")
        incerto = app.config_notice(2, False, "unknown")
        self.assertIn("CONFLITO DETECTADO", conflito)
        self.assertIn("Sem conflito detectado", normal)
        self.assertNotIn("CONFLITO DETECTADO", normal)
        self.assertIn("Não consegui confirmar", incerto)
        self.assertNotIn("Sem conflito detectado", incerto)
        self.assertEqual(len({conflito, normal, incerto}), 3)
        corpo = json.dumps(app.config_for(2, self.state, 18081)) + "\n"
        self.assertIn("CONFLITO DETECTADO", app.fragment_for(2, corpo, "conflict"))
        self.assertIn("Sem conflito detectado", app.fragment_for(2, corpo, "none"))
        for notice in (normal, app.fragment_for(2, corpo, "none")):
            self.assertIn("muse/muse não ativa a rota isolada", notice)
        self.assertIn("AVISO de conflito", app.fragment_for(2, corpo, "???"))
        self.assertNotIn("CONFLITO", app.config_notice(2, True, "conflict"))
        self.assertNotIn("CONFLITO", app.config_notice(1, False, "conflict"))
        self.assertEqual(app.fragment_for(1, corpo, "conflict"), corpo)

    def test_v1_ignores_compaction_conflict(self):
        self.folder.mkdir(parents=True)
        original = self.folder / "opencode.jsonc"
        raw = b'{"agents": {"compaction": {"model": "outro/x"}}}\n'
        original.write_bytes(raw)
        dest, active = app.save_config(self.folder, 1, self.state, 18081)
        self.assertFalse(active)
        self.assertEqual(original.read_bytes(), raw)
        text = dest.read_text(encoding="utf-8")
        self.assertNotIn("CONFLITO", text)
        self.assertNotIn("muse-compaction", text)
        self.assertEqual(set(json.loads(text)), {"provider"})

    def test_v1_fragment_is_preserved_plain_json(self):
        self.folder.mkdir(parents=True)
        original = self.folder / "opencode.jsonc"
        raw = b'// keep me\n{"custom": true,}\n'
        original.write_bytes(raw)
        dest, active = app.save_config(self.folder, 1, self.state, 18081)
        self.assertFalse(active)
        self.assertEqual(original.read_bytes(), raw)
        self.assertTrue(dest.name.endswith(".exemplo.json"))
        data = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"provider"})
        self.assertEqual(set(data["provider"]["muse"]["models"]), {"muse"})
        self.assertNotIn("muse-compaction", dest.read_text(encoding="utf-8"))

    def test_env_secret_never_in_config(self):
        os.environ["MUSE_API_KEY"] = "do-not-write-this"
        os.environ["OPENCODE_CONFIG"] = "custom.json"
        dest, active = app.save_config(self.folder, 2, self.state, 18081)
        self.assertFalse(active)
        self.assertTrue(dest.name.endswith(".exemplo.jsonc"))
        text = dest.read_text(encoding="utf-8")
        self.assertNotIn("do-not-write-this", text)
        self.assertIn("{env:MUSE_API_KEY}", text)
        body = fragment_body(text)
        self.assertEqual(body["providers"]["muse"]["settings"]["apiKey"],
                         "{env:MUSE_API_KEY}")
        self.assertEqual(body["agents"]["compaction"]["model"],
                         "muse/muse-compaction")

    def test_v2_example_file_is_synthetic_and_complete(self):
        exemplo = ENTRY.parents[1] / "opencode-v2.example.jsonc"
        text = exemplo.read_text(encoding="utf-8")
        for trecho in ("Merge manual", "Reversão", "AVISO de conflito",
                       "outro provedor"):
            self.assertIn(trecho, text)
        body = fragment_body(text)
        models = body["providers"]["muse"]["models"]
        self.assertEqual(models["muse-compaction"]["name"], "Muse • somente resumo")
        self.assertEqual(models["muse-compaction"]["limit"], models["muse"]["limit"])
        self.assertEqual(body["agents"],
                         {"compaction": {"model": "muse/muse-compaction"}})
        self.assertEqual(body["providers"]["muse"]["settings"]["apiKey"],
                         "{env:MUSE_API_KEY}")
        # Exemplo do repo e fragmento gerado (com a mesma referência de
        # chave) têm o mesmo corpo; só o cabeçalho pode diferir.
        os.environ["MUSE_API_KEY"] = "synthetic-only"
        self.assertEqual(body, app.config_for(2, self.state, 18081))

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

    def test_workers_preserve_metrics_state_without_stdout(self):
        for frozen in (False, True):
            with self.subTest(frozen=frozen), patch.object(app, "FROZEN", frozen), \
                    patch.object(app.subprocess, "Popen") as popen, \
                    patch.object(app.threading, "Thread"):
                app.Running(self.root, Path(sys.executable), self.state, self.file, 18091)
                cmd = popen.call_args.args[0]
                opts = popen.call_args.kwargs
                self.assertIn("--muse-worker", cmd)
                self.assertEqual("-I" in cmd, not frozen)
                self.assertEqual(opts["env"]["MUSE_STATE_DIR"], str(self.state))
                self.assertEqual(opts["stdout"], subprocess.DEVNULL)

    @unittest.skipUnless(os.name == "nt", "Windows Task Scheduler launcher")
    def test_scheduled_launcher_preserves_state(self):
        scripts = self.root / "scripts"
        scripts.mkdir()
        launcher = scripts / "start_gateway.cmd"
        launcher.write_bytes((ENTRY.parent / launcher.name).read_bytes())
        self.state.mkdir()
        (self.root / "server.py").write_text(
            'import os, pathlib, sys\n'
            'assert sys.argv[1:] == ["--port", "18091"]\n'
            '(pathlib.Path(os.environ["MUSE_STATE_DIR"]) / "probe").touch()\n',
            encoding="utf-8")
        env = dict(os.environ, MUSE_GW_PYTHON=sys.executable, PORT="18091",
                   MUSE_STATE_DIR=str(self.state), LOCALAPPDATA=str(self.root))
        subprocess.run(["cmd.exe", "/d", "/c", "scripts\\start_gateway.cmd"],
                       env=env, cwd=self.root, check=True, timeout=10)
        self.assertTrue((self.state / "probe").exists())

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
