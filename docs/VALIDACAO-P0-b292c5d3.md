# Resumos entregáveis em UTF-8 e inspeção do assistente

Revisão anterior `b292c5d3ddd779e88b4fe1ac62f325ac03c62f3a525b91a64ad35327ee4b7523`.
O [delta da correção](COMPACTACAO-P0-b292c5d3.patch) é aplicado após os dois patches
`3ff880ed` e o delta `0a0a9cf8` sobre `9be6e35cb6d830ea5475b9c4d58105113eb34324`.
O diff do assistente está reproduzido abaixo por inteiro para inspeção,
não é preciso aplicá-lo novamente. Inclui trechos preexistentes de instância externa.

## Diff de scripts/muse_facil.py e tests/test_muse_facil.py

`git diff --no-ext-diff --full-index -U8 9be6e35cb6d830ea5475b9c4d58105113eb34324 -- scripts/muse_facil.py tests/test_muse_facil.py`
(SHA-256 LF `e882a8fa8f49ea4a4c565c08c11a4717e7e284565eec8cb3358167be8fc4c98d`). Validação direta e inversa no fim deste arquivo.
V1 mantém `provider` e o modelo `muse`. V2 adiciona o alias e a seleção do agente.
`test_never_overwrite` compara os bytes após duas execuções para os quatro nomes
JSON/JSONC e verifica o fragmento separado. Os testes de conflito preservam a
seleção anterior e não expõem os valores privados no aviso.

```diff
diff --git a/scripts/muse_facil.py b/scripts/muse_facil.py
index 000c7e11684b77ee516aaf97f2b95edce5cb342b..435d4a4a8bdc8554931fc46fbaa8b5ccd58350a5 100644
--- a/scripts/muse_facil.py
+++ b/scripts/muse_facil.py
@@ -225,55 +225,267 @@ def config_for(version, state, port):
     if os.getenv("MUSE_API_KEY"):
         ref = "{env:MUSE_API_KEY}"
     else:
         key_path = (state / "gateway-api-key.txt").absolute().as_posix()
         if any(ch in key_path for ch in "{}\n\r"):
             raise SetupError("O caminho da chave contém caracteres incompatíveis com o OpenCode.")
         ref = "{file:" + key_path + "}"
     settings = {"baseURL": f"http://{HOST}:{port}/v1", "apiKey": ref}
-    model = {"name": "Muse", "limit": {"context": 200000, "output": 32768}}
+    limit = {"context": 200000, "output": 32768}
+    model = {"name": "Muse", "limit": dict(limit)}
     provider = {"name": "Muse Gateway", "models": {"muse": model}}
     if version == 1:
         provider.update(npm="@ai-sdk/openai-compatible", options=settings)
         model["tool_call"] = True
         return {"provider": {"muse": provider}}
     if version == 2:
         provider.update(package="@opencode/ai/providers/openai-compatible", settings=settings)
-        return {"providers": {"muse": provider}}
+        # Alias só para o resumo/compactação, com os mesmos limites do muse.
+        # O uso normal continua em muse/muse; quem resume é o agente abaixo.
+        provider["models"]["muse-compaction"] = {
+            "name": "Muse • somente resumo", "limit": dict(limit)}
+        return {"providers": {"muse": provider},
+                "agents": {"compaction": {"model": "muse/muse-compaction"}}}
     raise SetupError("Selecione a versão 1 ou 2 do OpenCode.")
 
 
+_CONFIG_NAMES = ("opencode.json", "opencode.jsonc", "config.json", "config.jsonc")
+_CONFIG_MAX_BYTES = 2 * 1024 * 1024
+
+
+def _custom_config_env():
+    return any(os.getenv(k) for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR",
+                                      "OPENCODE_CONFIG_CONTENT"))
+
+
+def _parse_jsonc(text):
+    """Remove comentários e vírgulas finais somente fora de strings."""
+    out = []
+    i = 0
+    comma = None
+    in_string = False
+    escaped = False
+    while i < len(text):
+        ch = text[i]
+        nxt = text[i + 1] if i + 1 < len(text) else ""
+        if in_string:
+            out.append(ch)
+            if escaped:
+                escaped = False
+            elif ch == "\\":
+                escaped = True
+            elif ch == '"':
+                in_string = False
+            i += 1
+            continue
+        if ch == '"':
+            comma = None
+            in_string = True
+            out.append(ch)
+            i += 1
+            continue
+        if ch == "/" and nxt == "/":
+            while i < len(text) and text[i] not in "\r\n":
+                i += 1
+            out.append(" ")
+            continue
+        if ch == "/" and nxt == "*":
+            end = text.find("*/", i + 2)
+            if end < 0:
+                raise ValueError("comentário JSONC não terminado")
+            out.append(" ")
+            i = end + 2
+            continue
+        if ch not in " \t\r\n":
+            if ch in "}]" and comma is not None:
+                out[comma] = " "
+            comma = len(out) if ch == "," else None
+        out.append(ch)
+        i += 1
+    return json.loads("".join(out))
+
+
+def _compaction_conflict(data):
+    if not isinstance(data, dict):
+        return False
+    agents = data.get("agents")
+    if not isinstance(agents, dict):
+        return False
+    compaction = agents.get("compaction")
+    if not isinstance(compaction, dict):
+        return False
+    model = compaction.get("model")
+    # Qualquer escolha existente fora de muse/ é preservada; o valor em si
+    # nunca sai daqui (só o booleano), para não expor dado da configuração.
+    return (isinstance(model, str) and bool(model.strip())
+            and not model.strip().startswith("muse/"))
+
+
+def compaction_conflict_status(folder, custom=False):
+    """'conflict', 'none' ou 'unknown', sem expor valores da configuração.
+
+    Lê (sem alterar) os arquivos conhecidos na pasta, em JSON ou JSONC.
+    Arquivo ilegível/inválido, grande demais ou configuração customizada
+    fora da pasta impedem confirmar a ausência de conflito: 'unknown',
+    nunca um 'none' chutado. Um conflito achado em qualquer arquivo vence.
+    """
+    unknown = bool(custom)
+    for name in _CONFIG_NAMES:
+        path = folder / name
+        try:
+            if not path.exists():
+                continue
+            if not path.is_file() or path.stat().st_size > _CONFIG_MAX_BYTES:
+                unknown = True
+                continue
+            data = _parse_jsonc(path.read_bytes().decode("utf-8-sig"))
+            if not isinstance(data, dict):
+                unknown = True
+                continue
+        except (OSError, ValueError, RecursionError):
+            unknown = True
+            continue
+        if _compaction_conflict(data):
+            return "conflict"
+    return "unknown" if unknown else "none"
+
+
+_V2_FRAGMENT_HEADER = """\
+// Muse Gateway — fragmento OpenCode V2. Este arquivo NÃO é carregado
+// automaticamente e a sua configuração ativa não foi alterada.
+//
+// Merge manual (JSON ou JSONC):
+// 1. Faça backup da configuração ativa antes de editar.
+// 2. Incorpore providers.muse em providers, sem apagar outros provedores,
+//    modelos ou chaves e sem duplicar chaves já existentes.
+// 3. Só inclua agents.compaction se não houver outra escolha ativa.
+//    É essa linha que faz o resumo usar muse/muse-compaction; o uso normal
+//    continua em muse/muse (muse-compaction é somente resumo).
+// 4. Confira vírgulas/chaves e selecione muse/muse no OpenCode.
+// A chave fica só como referência {env:...} ou {file:...}; não cole o
+// segredo na configuração.
+//
+"""
+
+_V2_CONFLICT_NOTICE = """\
+// CONFLITO DETECTADO: agents.compaction.model já usa outro provedor
+// (ou um modelo fora do provedor muse). NÃO sobrescreva essa escolha.
+// Preserve o modelo atual; só troque quem faz o resumo se você decidir
+// isso, sabendo que alterar o modelo pode enviar conversas de outras
+// sessões ao provedor escolhido. Se providers.muse já existe, confira
+// o endereço e adicione apenas o alias ao Gateway correto.
+//
+"""
+
+_V2_NO_CONFLICT_NOTICE = """\
+// Sem conflito detectado: nos arquivos examinados, agents.compaction.model
+// não aponta para outro provedor. Ainda assim, confira antes do merge e
+// não duplique chaves; se providers.muse já existe, confira o endereço e
+// adicione apenas o alias ao Gateway correto.
+//
+"""
+
+_V2_UNKNOWN_NOTICE = """\
+// AVISO de conflito: não consegui confirmar se agents.compaction.model
+// já usa outro provedor. Confira manualmente antes do merge: se usa,
+// NÃO sobrescreva. Alterar o modelo troca quem faz o resumo e pode enviar
+// conversas de outras sessões ao provedor escolhido. Se providers.muse
+// já existe, confira o endereço e adicione apenas o alias ao Gateway correto.
+//
+"""
+
+_V2_FRAGMENT_FOOTER = """\
+// Reversão: restaure o backup; ou remova agents.compaction (ou volte o
+// modelo anterior) e remova providers.muse.models["muse-compaction"]
+// (remova providers.muse inteiro só se ele entrou apenas por este
+// fragmento).
+"""
+
+
+def fragment_for(version, content, status="unknown"):
+    """Texto do exemplo separado; só o V2 leva instruções de merge.
+
+    O aviso é condicional ao status de compaction_conflict_status:
+    conflito específico, ausência detectada ou não confirmado. Sem
+    status conhecido, o padrão é o aviso cauteloso, nunca o otimista.
+    """
+    if version == 2:
+        notice = {"conflict": _V2_CONFLICT_NOTICE,
+                  "none": _V2_NO_CONFLICT_NOTICE}.get(status, _V2_UNKNOWN_NOTICE)
+        return _V2_FRAGMENT_HEADER + notice + _V2_FRAGMENT_FOOTER + content
+    return content
+
+
+def config_notice(version, created, status="unknown"):
+    """Texto da GUI após salvar; distingue conflito do caso normal."""
+    if created:
+        text = "Configuração criada. Selecione muse/muse no OpenCode."
+        if version == 2:
+            text += " O resumo usa muse/muse-compaction (somente resumo)."
+        return text
+    if version == 2:
+        if status == "conflict":
+            return ("CONFLITO DETECTADO: sua configuração foi preservada, sem alteração, "
+                    "e agents.compaction.model já usa outro provedor (ou um modelo fora "
+                    "do provedor muse). Não sobrescreva essa escolha ao incorporar o "
+                    "fragmento; só troque o modelo de resumo se você decidir isso. O "
+                    "aviso específico está no topo do arquivo.")
+        if status == "none":
+            return ("Sua configuração foi preservada, sem alteração. Sem conflito "
+                    "detectado em agents.compaction.model. Incorpore providers.muse e "
+                    "agents.compaction deste fragmento à configuração ativa, seguindo "
+                    "as instruções de merge e reversão no topo do arquivo.")
+        return ("Sua configuração foi preservada, sem alteração. Não consegui "
+                "confirmar se agents.compaction.model já usa outro provedor: confira "
+                "manualmente antes do merge e não sobrescreva outra escolha. As "
+                "instruções de merge, conflito e reversão estão no topo do arquivo.")
+    return ("Sua configuração foi preservada. Se o modelo já está disponível, você pode usá-lo. "
+            "Caso contrário, incorpore apenas a entrada muse deste exemplo à configuração ativa.")
+
+
 def save_config(folder, version, state, port):
+    path, created, _ = _save_config(folder, version, state, port)
+    return path, created
+
+
+def _save_config(folder, version, state, port):
+    """Use a mesma verificação para o fragmento e a mensagem da janela."""
     data = config_for(version, state, port)
     content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
     folder.mkdir(parents=True, exist_ok=True)
     target = folder / "opencode.json"
-    custom = any(os.getenv(k) for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR",
-                                      "OPENCODE_CONFIG_CONTENT"))
-    existing = any((folder / name).exists() for name in
-                   ("opencode.json", "opencode.jsonc", "config.json", "config.jsonc"))
+    custom = _custom_config_env()
+    existing = any((folder / name).exists() for name in _CONFIG_NAMES)
     if not existing and not custom:
         try:
             with target.open("x", encoding="utf-8") as fh:
                 fh.write(content)
-            return target, True
+            return target, True, "none"
         except FileExistsError:
             pass
-    # A snippet is intentionally NOT auto-loaded. JSONC comments, other models,
-    # settings, existing credentials and custom files remain untouched.
-    tag = hashlib.sha256(content.encode()).hexdigest()[:10]
-    snippet = folder / f"muse-v{version}-{tag}.exemplo.json"
+    # A snippet is intentionally NOT auto-loaded. Existing JSON/JSONC stays
+    # byte for byte untouched: comments, other providers/agents/models,
+    # settings, existing credentials and custom files are never rewritten.
+    # The V2 fragment is .jsonc so its merge/reversal/conflict instructions
+    # can ride as comments above the JSON body; V1 keeps its plain .json.
+    # Só o V2 detecta: o V1 segue intacto, sem ler a configuração.
+    status = (compaction_conflict_status(folder, custom=custom)
+              if version == 2 else "unknown")
+    fragment = fragment_for(version, content, status)
+    tag = hashlib.sha256(fragment.encode()).hexdigest()[:10]
+    suffix = "exemplo.jsonc" if version == 2 else "exemplo.json"
+    snippet = folder / f"muse-v{version}-{tag}.{suffix}"
     try:
-        with snippet.open("x", encoding="utf-8") as fh:
-            fh.write(content)
+        with snippet.open("x", encoding="utf-8", newline="\n") as fh:
+            fh.write(fragment)
     except FileExistsError:
-        if snippet.read_bytes() != content.encode() and snippet.read_text(encoding="utf-8") != content:
+        if snippet.read_text(encoding="utf-8") != fragment:
             raise SetupError("Já há um exemplo diferente com este nome. Renomeie-o para continuar.")
-    return snippet, False
+    return snippet, False, status
 
 
 def ready_message(port):
     return f"Uvicorn running on http://{HOST}:{port} "
 
 
 def line_is_ready(line, port):
     """True for Uvicorn's bind message, with or without ANSI color codes.
@@ -342,16 +554,18 @@ class Running:
     def __init__(self, root, exe, state, cookies, port):
         self.state, self.port = state, port
         self.ready = threading.Event()
         state.mkdir(parents=True, exist_ok=True)
         env = dict(os.environ, MUSE_STATE_DIR=str(state), MUSE_COOKIES=str(cookies),
                    PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
         cmd = [str(exe)]
         if not FROZEN:
+            if env.get("MUSE_EXTERNAL_INSTANCE"):
+                cmd.append("-B")
             cmd += ["-I", "-X", "utf8", str(Path(__file__).resolve())]
         cmd += ["--muse-worker", "--host", HOST, "--port", str(port)]
         self.child = subprocess.Popen(cmd, cwd=root, env=env, creationflags=FLAGS,
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.PIPE)
         threading.Thread(target=self._drain, daemon=True).start()
 
     def _drain(self):
@@ -527,17 +741,17 @@ def open_window():
         status.configure(text=text, fg=color)
 
     def update_buttons():
         on = current is not None and current.alive()
         start.configure(state="disabled" if busy else "normal",
                         text="Verificar novamente" if on else "Iniciar")
         stop.configure(state="normal" if on and not busy else "disabled")
         config.configure(state="normal" if on and not busy else "disabled")
-        browse_btn.configure(state="disabled" if on or busy else "normal")
+        browse_btn.configure(state="disabled" if on or busy or os.getenv("MUSE_EXTERNAL_INSTANCE") else "normal")
 
     def configure_client():
         dialog = tk.Toplevel(win)
         dialog.title("Configurar OpenCode")
         dialog.configure(bg=bg, padx=22, pady=18)
         dialog.transient(win)
         dialog.resizable(False, False)
         label(dialog, "Qual versão você usa?", 12, bold=True).pack(anchor="w")
@@ -554,25 +768,21 @@ def open_window():
         button(buttons, "OpenCode 2", lambda: select(2), True).pack(side="left", padx=10)
         button(buttons, "Cancelar", dialog.destroy).pack(side="right")
         dialog.grab_set()
         dialog.bind("<Escape>", lambda event: dialog.destroy())
 
     def write_config(version):
         folder = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
         try:
-            path, created = save_config(folder, version, state, port)
+            path, created, status = _save_config(folder, version, state, port)
         except (OSError, ValueError, SetupError):
             messagebox.showerror("OpenCode", "Não consegui salvar a configuração. Confira a pasta e as permissões.", parent=win)
             return
-        if created:
-            text = "Configuração criada. Reabra o OpenCode e selecione muse/muse."
-        else:
-            text = ("Sua configuração foi preservada. Se o modelo já está disponível, você pode usá-lo. "
-                    "Caso contrário, incorpore apenas a entrada muse deste exemplo à configuração ativa.")
+        text = config_notice(version, created, status)
         messagebox.showinfo("OpenCode", text + "\n\n" + str(path), parent=win)
         if not created and os.name == "nt":
             try:
                 os.startfile(str(folder))
             except OSError:
                 pass
 
     def work(fn):
diff --git a/tests/test_muse_facil.py b/tests/test_muse_facil.py
index c438b5e2ddaaeeb11f37a0f83bfeae05f57a2f9f..94d7fad38e9ee8ec4844047047caf8c45b67edaa 100644
--- a/tests/test_muse_facil.py
+++ b/tests/test_muse_facil.py
@@ -1,14 +1,15 @@
 """Isolated startup and setup regressions. No real account or model calls."""
 import importlib.util
 import json
 import os
 from pathlib import Path
 import socket
+import subprocess
 import sys
 import tempfile
 import threading
 import time
 import unittest
 from http.server import BaseHTTPRequestHandler, HTTPServer
 from unittest.mock import patch
 
@@ -19,16 +20,22 @@ SPEC.loader.exec_module(app)
 
 
 def free_port():
     with socket.socket() as sock:
         sock.bind((app.HOST, 0))
         return sock.getsockname()[1]
 
 
+def fragment_body(text):
+    # Corpo JSON de um fragmento .jsonc: descarta só as linhas de comentário.
+    return json.loads("\n".join(
+        line for line in text.splitlines() if not line.lstrip().startswith("//")))
+
+
 class SetupTests(unittest.TestCase):
     def setUp(self):
         tmp = tempfile.TemporaryDirectory(prefix="Muse teste á & ")
         self.addCleanup(tmp.cleanup)
         self.root = Path(tmp.name)
         clean = {k: v for k, v in os.environ.items()
                  if not k.upper().startswith(("MUSE_", "OPENCODE_")) and k.upper() != "PORT"}
         env = patch.dict(os.environ, clean, clear=True)
@@ -191,44 +198,272 @@ class SetupTests(unittest.TestCase):
             self.assertEqual(app.prepare(self.root, lambda msg: None), Path(sys.executable))
             run.assert_not_called()
 
     def test_client_versions_and_references(self):
         for version, group, field in [(1, "provider", "options"), (2, "providers", "settings")]:
             folder = self.folder / str(version)
             dest, new = app.save_config(folder, version, self.state, 18082)
             self.assertTrue(new)
-            provider = json.loads(dest.read_text(encoding="utf-8"))[group]["muse"]
+            self.assertEqual(dest.name, "opencode.json")
+            data = json.loads(dest.read_text(encoding="utf-8"))
+            provider = data[group]["muse"]
             ref = provider[field]["apiKey"]
             self.assertEqual(ref, "{file:" + (self.state / "gateway-api-key.txt").as_posix() + "}")
             self.assertEqual(provider[field]["baseURL"], "http://127.0.0.1:18082/v1")
             self.assertIn("muse", provider["models"])
+            if version == 1:
+                # V1 preservado: sem alias de resumo e sem bloco de agentes.
+                self.assertEqual(set(data), {"provider"})
+                self.assertEqual(set(provider["models"]), {"muse"})
+                self.assertEqual(provider["npm"], "@ai-sdk/openai-compatible")
+                self.assertIs(provider["models"]["muse"]["tool_call"], True)
+            else:
+                self.assertEqual(provider["package"],
+                                 "@opencode/ai/providers/openai-compatible")
+                self.assertEqual(set(provider["models"]), {"muse", "muse-compaction"})
+                resumo = provider["models"]["muse-compaction"]
+                self.assertEqual(resumo["name"], "Muse • somente resumo")
+                self.assertEqual(resumo["limit"], provider["models"]["muse"]["limit"])
+                self.assertEqual(resumo["limit"], {"context": 200000, "output": 32768})
+                self.assertEqual(data["agents"],
+                                 {"compaction": {"model": "muse/muse-compaction"}})
+
+    def test_v2_compaction_limits_are_independent_copies(self):
+        data = app.config_for(2, self.state, 18081)
+        models = data["providers"]["muse"]["models"]
+        models["muse"]["limit"]["context"] = 1
+        self.assertEqual(models["muse-compaction"]["limit"]["context"], 200000)
+        with self.assertRaises(app.SetupError):
+            app.config_for(3, self.state, 18081)
 
     def test_never_overwrite(self):
-        for name in ("opencode.jsonc", "opencode.json", "config.json"):
+        for name in ("opencode.jsonc", "opencode.json", "config.json", "config.jsonc"):
             folder = self.folder / name
             folder.mkdir(parents=True)
             original = folder / name
-            raw = b'// do not reformat\n{"custom": 1,}\n'
+            raw = (b'// do not reformat\r\n{"custom": 1,}\r\n'
+                   if name.endswith(".jsonc") else
+                   b'{ "providers": {"other": {"models": {}}}, "custom": 1 }\r\n')
             original.write_bytes(raw)
+            dests = set()
             for _ in range(2):
                 dest, active = app.save_config(folder, 2, self.state, 18081)
                 self.assertFalse(active)
                 self.assertNotEqual(original, dest)
+                # Existente preservado byte a byte, nas duas chamadas.
                 self.assertEqual(original.read_bytes(), raw)
-            self.assertEqual(len(list(folder.glob("*.exemplo.json"))), 1)
+                dests.add(dest)
+            self.assertEqual(len(dests), 1)
+            self.assertEqual(len(list(folder.glob("*.exemplo.jsonc"))), 1)
+            text = dest.read_text(encoding="utf-8")
+            # Sem agents.compaction.model: caso normal, sem aviso de conflito.
+            for trecho in ("Merge manual", "Reversão", "Sem conflito detectado",
+                           "agents.compaction", "outro provedor", "somente resumo"):
+                self.assertIn(trecho, text)
+            self.assertNotIn("CONFLITO DETECTADO", text)
+            self.assertNotIn("AVISO de conflito", text)
+            self.assertEqual(fragment_body(text), app.config_for(2, self.state, 18081))
+
+    def test_v2_fragment_warns_about_agent_and_provider_conflict(self):
+        # Config sintética já com outro provedor e outro agente de resumo:
+        # nada é sobrescrito; o fragmento separado avisa do conflito.
+        self.folder.mkdir(parents=True)
+        original = self.folder / "opencode.jsonc"
+        raw = ('// minha config\n'
+               '{"providers": {"outro": {"models": {"x": {}}}},\n'
+               ' "agents": {"compaction": {"model": "outro/x"}},}\n').encode()
+        original.write_bytes(raw)
+        dest, active = app.save_config(self.folder, 2, self.state, 18081)
+        self.assertFalse(active)
+        self.assertEqual(original.read_bytes(), raw)
+        text = dest.read_text(encoding="utf-8")
+        self.assertIn("CONFLITO DETECTADO", text)
+        self.assertIn("troque quem faz o resumo", text)
+        self.assertIn("NÃO sobrescreva", text)
+        self.assertNotIn("Sem conflito detectado", text)
+        # O valor existente não é exposto no fragmento nem no aviso da GUI.
+        self.assertNotIn("outro/x", text)
+        aviso = app.config_notice(2, False, "conflict")
+        self.assertIn("CONFLITO DETECTADO", aviso)
+        self.assertNotIn("outro/x", aviso)
+        body = fragment_body(text)
+        self.assertEqual(body["agents"]["compaction"]["model"], "muse/muse-compaction")
+        self.assertEqual(
+            body["providers"]["muse"]["models"]["muse-compaction"]["name"],
+            "Muse • somente resumo")
+
+    def _status_of(self, raw, name="opencode.jsonc", custom=False):
+        folder = self.folder / f"caso-{abs(hash((raw, name, custom))) % 10**8}"
+        folder.mkdir(parents=True, exist_ok=True)
+        (folder / name).write_bytes(raw if isinstance(raw, bytes) else raw.encode())
+        return app.compaction_conflict_status(folder, custom=custom)
+
+    def test_compaction_conflict_json_and_jsonc_positives(self):
+        casos = [
+            '{"agents": {"compaction": {"model": "outro/x"}}}',
+            ('// topo\n{"agents": { /* bloco */ "compaction": '
+             '{"model": "outro/x",},},}'),
+            ('{"note": "https://example.invalid//a /* não é comentário */",'
+             '"agents": {"compaction": {"model": "outro/x"}}}'),
+            ('{"note": "a\\" // ainda string",'
+             '"agents": {"compaction": {"model": "outro/x"}}} // fim'),
+            ('{"agents": {"compaction": {'
+             '/* "model": "muse/muse-compaction" */ "model": "outro/x"}}}'),
+            '{"\\u0061gents": {"compaction": {"model": "outro/x"}}}',
+            '{"agents": {"compaction": {"model": "modelo-solto"}}}',
+        ]
+        for raw in casos:
+            with self.subTest(raw=raw[:40]):
+                self.assertEqual(self._status_of(raw), "conflict")
+        self.assertEqual(self._status_of(casos[1], "opencode.json"), "conflict")
+        self.assertEqual(self._status_of(casos[0], "config.jsonc"), "conflict")
+
+    def test_compaction_conflict_negatives(self):
+        casos = [
+            '{}',
+            '{"agents": {}}',
+            '{"agents": {"compaction": {}}}',
+            '{"agents": {"compaction": {"model": "muse/muse-compaction"}}}',
+            '{"agents": {"compaction": {"model": "muse/muse"}}}',
+            '{"agents": {"compaction": {"model": ""}}}',
+            '{"agents": {"compaction": {"model": null}}}',
+            '{"agents": {"compaction": {"model": 42}}}',
+            '{"agents": ["compaction"]}',
+            '// {"agents": {"compaction": {"model": "outro/x"}}}\n{}',
+            '/* {"agents": {"compaction": {"model": "outro/x"}}} */ {}',
+            '{"note": "{\\"agents\\": {\\"compaction\\": {\\"model\\": \\"outro/x\\"}}}"}',
+            ('{"note": "https://example.invalid//x",'
+             '"agents": {"compaction": {"model": "muse/muse-compaction",},},}'),
+        ]
+        for raw in casos:
+            with self.subTest(raw=raw[:40]):
+                self.assertEqual(self._status_of(raw), "none")
+
+    def test_compaction_conflict_unknown_never_claims_none(self):
+        for raw in ['{"agents": ', '{"agents": {"compaction": {"model": "outro/x"}',
+                    '/* sem fechar {}', '{"note": "sem fechar}', 'não é json']:
+            with self.subTest(raw=raw[:30]):
+                self.assertEqual(self._status_of(raw), "unknown")
+        self.assertEqual(self._status_of('{}', custom=True), "unknown")
+        self.assertEqual(
+            self._status_of('{"agents": {"compaction": {"model": "outro/x"}}}',
+                            custom=True), "conflict")
+        folder = self.folder / "multi"
+        folder.mkdir(parents=True)
+        (folder / "opencode.json").write_text('{}', encoding="utf-8")
+        (folder / "opencode.jsonc").write_text(
+            '{"agents": {"compaction": {"model": "outro/x"}}}', encoding="utf-8")
+        self.assertEqual(app.compaction_conflict_status(folder), "conflict")
+        (folder / "opencode.jsonc").write_text('{quebrado', encoding="utf-8")
+        self.assertEqual(app.compaction_conflict_status(folder), "unknown")
+
+    def test_conflict_fragment_and_gui_preserve_choice_without_values(self):
+        self.folder.mkdir(parents=True)
+        original = self.folder / "opencode.jsonc"
+        raw = ('// config sintética\n'
+               '{"providers": {"provedor-secreto": {"settings": '
+               '{"apiKey": "valor-secreto"}}},\n'
+               ' "note": "https://example.invalid//x",\n'
+               ' "agents": {"compaction": '
+               '{"model": "provedor-secreto/modelo-secreto",},},}\n').encode()
+        original.write_bytes(raw)
+        dests = set()
+        for _ in range(2):
+            dest, active, status = app._save_config(self.folder, 2, self.state, 18081)
+            self.assertEqual(status, "conflict")
+            self.assertFalse(active)
+            self.assertEqual(original.read_bytes(), raw)
+            dests.add(dest)
+        self.assertEqual(len(dests), 1)
+        text = dest.read_text(encoding="utf-8")
+        self.assertIn("CONFLITO DETECTADO", text)
+        for segredo in ("provedor-secreto", "modelo-secreto", "valor-secreto"):
+            self.assertNotIn(segredo, text)
+            self.assertNotIn(segredo, app.config_notice(2, active, status))
+        self.assertEqual(fragment_body(text), app.config_for(2, self.state, 18081))
+
+    def test_normal_and_unknown_notices_differ_from_conflict(self):
+        conflito = app.config_notice(2, False, "conflict")
+        normal = app.config_notice(2, False, "none")
+        incerto = app.config_notice(2, False, "unknown")
+        self.assertIn("CONFLITO DETECTADO", conflito)
+        self.assertIn("Sem conflito detectado", normal)
+        self.assertNotIn("CONFLITO DETECTADO", normal)
+        self.assertIn("Não consegui confirmar", incerto)
+        self.assertNotIn("Sem conflito detectado", incerto)
+        self.assertEqual(len({conflito, normal, incerto}), 3)
+        corpo = json.dumps(app.config_for(2, self.state, 18081)) + "\n"
+        self.assertIn("CONFLITO DETECTADO", app.fragment_for(2, corpo, "conflict"))
+        self.assertIn("Sem conflito detectado", app.fragment_for(2, corpo, "none"))
+        self.assertIn("AVISO de conflito", app.fragment_for(2, corpo, "???"))
+        self.assertNotIn("CONFLITO", app.config_notice(2, True, "conflict"))
+        self.assertNotIn("CONFLITO", app.config_notice(1, False, "conflict"))
+        self.assertEqual(app.fragment_for(1, corpo, "conflict"), corpo)
+
+    def test_v1_ignores_compaction_conflict(self):
+        self.folder.mkdir(parents=True)
+        original = self.folder / "opencode.jsonc"
+        raw = b'{"agents": {"compaction": {"model": "outro/x"}}}\n'
+        original.write_bytes(raw)
+        dest, active = app.save_config(self.folder, 1, self.state, 18081)
+        self.assertFalse(active)
+        self.assertEqual(original.read_bytes(), raw)
+        text = dest.read_text(encoding="utf-8")
+        self.assertNotIn("CONFLITO", text)
+        self.assertNotIn("muse-compaction", text)
+        self.assertEqual(set(json.loads(text)), {"provider"})
+
+    def test_v1_fragment_is_preserved_plain_json(self):
+        self.folder.mkdir(parents=True)
+        original = self.folder / "opencode.jsonc"
+        raw = b'// keep me\n{"custom": true,}\n'
+        original.write_bytes(raw)
+        dest, active = app.save_config(self.folder, 1, self.state, 18081)
+        self.assertFalse(active)
+        self.assertEqual(original.read_bytes(), raw)
+        self.assertTrue(dest.name.endswith(".exemplo.json"))
+        data = json.loads(dest.read_text(encoding="utf-8"))
+        self.assertEqual(set(data), {"provider"})
+        self.assertEqual(set(data["provider"]["muse"]["models"]), {"muse"})
+        self.assertNotIn("muse-compaction", dest.read_text(encoding="utf-8"))
 
     def test_env_secret_never_in_config(self):
         os.environ["MUSE_API_KEY"] = "do-not-write-this"
         os.environ["OPENCODE_CONFIG"] = "custom.json"
         dest, active = app.save_config(self.folder, 2, self.state, 18081)
         self.assertFalse(active)
+        self.assertTrue(dest.name.endswith(".exemplo.jsonc"))
         text = dest.read_text(encoding="utf-8")
         self.assertNotIn("do-not-write-this", text)
         self.assertIn("{env:MUSE_API_KEY}", text)
+        body = fragment_body(text)
+        self.assertEqual(body["providers"]["muse"]["settings"]["apiKey"],
+                         "{env:MUSE_API_KEY}")
+        self.assertEqual(body["agents"]["compaction"]["model"],
+                         "muse/muse-compaction")
+
+    def test_v2_example_file_is_synthetic_and_complete(self):
+        exemplo = ENTRY.parents[1] / "opencode-v2.example.jsonc"
+        text = exemplo.read_text(encoding="utf-8")
+        for trecho in ("Merge manual", "Reversão", "AVISO de conflito",
+                       "outro provedor"):
+            self.assertIn(trecho, text)
+        body = fragment_body(text)
+        models = body["providers"]["muse"]["models"]
+        self.assertEqual(models["muse-compaction"]["name"], "Muse • somente resumo")
+        self.assertEqual(models["muse-compaction"]["limit"], models["muse"]["limit"])
+        self.assertEqual(body["agents"],
+                         {"compaction": {"model": "muse/muse-compaction"}})
+        self.assertEqual(body["providers"]["muse"]["settings"]["apiKey"],
+                         "{env:MUSE_API_KEY}")
+        # Exemplo do repo e fragmento gerado (com a mesma referência de
+        # chave) têm o mesmo corpo; só o cabeçalho pode diferir.
+        os.environ["MUSE_API_KEY"] = "synthetic-only"
+        self.assertEqual(body, app.config_for(2, self.state, 18081))
 
     def test_preferences_store_path_only(self):
         app.remember(self.root, self.file)
         data = app.pick_prefs(self.root)
         self.assertEqual(data, {"arquivo": str(self.file)})
         self.assertNotIn("simulated-data-only", str(data))
 
     def test_another_project_must_select_its_own_file(self):
@@ -260,16 +495,47 @@ class SetupTests(unittest.TestCase):
                     with self.assertRaises(app.SetupError) as exc:
                         app.check_health(port, self.state)
                     self.assertNotIn("ephemeral-dummy", str(exc.exception))
             finally:
                 httpd.shutdown()
                 thread.join(2)
         self.assertEqual(seen, [("/healthz", "Bearer ephemeral-dummy")] * 8)
 
+    def test_workers_preserve_metrics_state_without_stdout(self):
+        for frozen in (False, True):
+            with self.subTest(frozen=frozen), patch.object(app, "FROZEN", frozen), \
+                    patch.object(app.subprocess, "Popen") as popen, \
+                    patch.object(app.threading, "Thread"):
+                app.Running(self.root, Path(sys.executable), self.state, self.file, 18091)
+                cmd = popen.call_args.args[0]
+                opts = popen.call_args.kwargs
+                self.assertIn("--muse-worker", cmd)
+                self.assertEqual("-I" in cmd, not frozen)
+                self.assertEqual(opts["env"]["MUSE_STATE_DIR"], str(self.state))
+                self.assertEqual(opts["stdout"], subprocess.DEVNULL)
+
+    @unittest.skipUnless(os.name == "nt", "Windows Task Scheduler launcher")
+    def test_scheduled_launcher_preserves_state(self):
+        scripts = self.root / "scripts"
+        scripts.mkdir()
+        launcher = scripts / "start_gateway.cmd"
+        launcher.write_bytes((ENTRY.parent / launcher.name).read_bytes())
+        self.state.mkdir()
+        (self.root / "server.py").write_text(
+            'import os, pathlib, sys\n'
+            'assert sys.argv[1:] == ["--port", "18091"]\n'
+            '(pathlib.Path(os.environ["MUSE_STATE_DIR"]) / "probe").touch()\n',
+            encoding="utf-8")
+        env = dict(os.environ, MUSE_GW_PYTHON=sys.executable, PORT="18091",
+                   MUSE_STATE_DIR=str(self.state), LOCALAPPDATA=str(self.root))
+        subprocess.run(["cmd.exe", "/d", "/c", "scripts\\start_gateway.cmd"],
+                       env=env, cwd=self.root, check=True, timeout=10)
+        self.assertTrue((self.state / "probe").exists())
+
     def test_worker_lifecycle(self):
         # Real local HTTP server, with a substitute backend that has no upstream.
         (self.root / "server.py").write_text(FAKE, encoding="utf-8")
         port = free_port()
         proc = app.Running(self.root, Path(sys.executable), self.state, self.file, port)
         try:
             proc.verify()
             self.assertTrue(proc.alive())
```

## Entrega do resumo

O agregado é verificado em UTF-8 estrito antes de emitir texto, marcar sucesso
ou chamar o armazenamento. As 36 combinações de substituto isolado alto/baixo,
alias/legado, três APIs e três modos (HTTP, SSE, SSE após ping) exigem
`invalid_summary_encoding`, sem conteúdo, sucesso, `[DONE]` ou armazenamento.
O terminal do provedor continua `completed`, mas journal e métricas registram
`failure`. Há 24 casos de escapes JSON (chave, valor aninhado, par válido e
barra literal) e um teste de ordem de serialização e gravação. A matriz passa de
1.115 a 1.176 testes. O recorte inclui ainda seis controles Unicode válidos.

Antes da correção, os 36 casos falharam com código 1 em
`python -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -k summary_invalid_utf8 --tb=no`.

```text
36 failed, 1115 deselected in 2.10s
```

Os mesmos 36 IDs aparecem como aprovados abaixo. A primeira execução completa
teve uma falha em `tests/test_metrics.py:466` (`test_probe_ok_real_limpa_marker_pos_restart`,
3213 passaram, 4 pulados, 27 subtestes passaram, código 1). Sem alteração de código,
a repetição da suíte sem outras verificações simultâneas passou. Causa não confirmada.

Windows, Python 3.11.18, provedor sintético e estado temporário por comando.
Núcleo e suíte no workspace; demais verificações em cópia aplicada. `PYTEST_ADDOPTS=--tb=line --show-capture=no -rs`.
PyInstaller 6.22.3 em alvo temporário. Saídas combinadas com UTC, caminhos abreviados,
espaços finais e CRLF normalizados. Manifesto: SHA-256 LF conferido na cópia e no
workspace antes e depois, SHA-256 bruto do workspace e caminho; ao fim, hashes dos patches.
O OpenCode Desktop 2.6.6 não foi localizado e a aceitação real permanece pendente.

## Testes do assistente

```text
2026-12-27T09:00:51.253269+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_muse_facil.py -vv
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 31 items

tests/test_muse_facil.py::SetupTests::test_another_project_must_select_its_own_file PASSED [  3%]
tests/test_muse_facil.py::SetupTests::test_client_versions_and_references PASSED [  6%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives PASSED [  9%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives PASSED [ 12%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none PASSED [ 16%]
tests/test_muse_facil.py::SetupTests::test_conflict_fragment_and_gui_preserve_choice_without_values PASSED [ 19%]
tests/test_muse_facil.py::SetupTests::test_env_secret_never_in_config PASSED [ 22%]
tests/test_muse_facil.py::SetupTests::test_existing_server_is_untouched PASSED [ 25%]
tests/test_muse_facil.py::SetupTests::test_first_start_repeat_and_requirements_change PASSED [ 29%]
tests/test_muse_facil.py::SetupTests::test_http_checks PASSED            [ 32%]
tests/test_muse_facil.py::SetupTests::test_install_failure_does_not_mark_ready PASSED [ 35%]
tests/test_muse_facil.py::SetupTests::test_missing_or_empty PASSED       [ 38%]
tests/test_muse_facil.py::SetupTests::test_never_overwrite PASSED        [ 41%]
tests/test_muse_facil.py::SetupTests::test_normal_and_unknown_notices_differ_from_conflict PASSED [ 45%]
tests/test_muse_facil.py::SetupTests::test_override_never_installs_packages PASSED [ 48%]
tests/test_muse_facil.py::SetupTests::test_paths_and_port PASSED         [ 51%]
tests/test_muse_facil.py::SetupTests::test_portable_needs_no_venv PASSED [ 54%]
tests/test_muse_facil.py::SetupTests::test_preferences_store_path_only PASSED [ 58%]
tests/test_muse_facil.py::SetupTests::test_preflight PASSED              [ 61%]
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_missing_or_expired_session PASSED [ 64%]
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_wrong_format_or_domain PASSED [ 67%]
tests/test_muse_facil.py::SetupTests::test_ready_message_ignores_ansi_colors PASSED [ 70%]
tests/test_muse_facil.py::SetupTests::test_scheduled_launcher_preserves_state PASSED [ 74%]
tests/test_muse_facil.py::SetupTests::test_v1_fragment_is_preserved_plain_json PASSED [ 77%]
tests/test_muse_facil.py::SetupTests::test_v1_ignores_compaction_conflict PASSED [ 80%]
tests/test_muse_facil.py::SetupTests::test_v2_compaction_limits_are_independent_copies PASSED [ 83%]
tests/test_muse_facil.py::SetupTests::test_v2_example_file_is_synthetic_and_complete PASSED [ 87%]
tests/test_muse_facil.py::SetupTests::test_v2_fragment_warns_about_agent_and_provider_conflict PASSED [ 90%]
tests/test_muse_facil.py::SetupTests::test_venv_not_overwritten PASSED   [ 93%]
tests/test_muse_facil.py::SetupTests::test_worker_lifecycle PASSED       [ 96%]
tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout
tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout PASSED [100%]

=================== 31 passed, 27 subtests passed in 2.18s ====================
exit = 0
2026-12-27T09:00:54.278948+00:00
```

## Casos UTF-8 e armazenamento

```text
2026-12-27T09:00:51.230891+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -k "summary_invalid_utf8 or summary_json_unicode_escapes or serialized_before_store or unicode-dividido"
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 1176 items / 1109 deselected / 67 selected

tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-chat] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-http-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-http-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-http-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-after-ping-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-after-ping-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-alias-sse-after-ping-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-http-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-after-ping-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-after-ping-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_summary_invalid_utf8[high-legacy-sse-after-ping-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-http-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-http-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-http-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-after-ping-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-after-ping-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-alias-sse-after-ping-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-http-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-after-ping-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-after-ping-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_summary_invalid_utf8[low-legacy-sse-after-ping-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-http-responses] PASSED [ 65%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-http-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-sse-chat] PASSED [ 68%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-sse-responses] PASSED [ 70%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-value-sse-anthropic] PASSED [ 71%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-http-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-http-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-sse-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-sse-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-key-sse-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-http-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-sse-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-sse-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[escaped-pair-sse-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-http-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-http-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-sse-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-sse-responses] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_json_unicode_escapes[literal-backslash-sse-anthropic] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_responses_serialized_before_store PASSED [100%]

===================== 67 passed, 1109 deselected in 2.17s =====================
exit = 0
2026-12-27T09:00:54.442072+00:00
```

## Núcleo

```text
2026-12-27T09:00:51.241515+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 4.87s
exit = 0
2026-12-27T09:00:57.086586+00:00
```

## Matriz HTTP e SSE

```text
2026-12-27T09:00:51.245583+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  6%]
........................................................................ [ 12%]
........................................................................ [ 18%]
........................................................................ [ 24%]
........................................................................ [ 30%]
........................................................................ [ 36%]
........................................................................ [ 42%]
........................................................................ [ 48%]
........................................................................ [ 55%]
........................................................................ [ 61%]
........................................................................ [ 67%]
........................................................................ [ 73%]
........................................................................ [ 79%]
........................................................................ [ 85%]
........................................................................ [ 91%]
........................................................................ [ 97%]
........................                                                 [100%]
1176 passed in 12.85s
exit = 0
2026-12-27T09:01:05.107883+00:00
```

## Suíte completa

```text
2026-12-27T09:09:36.521015+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  6%]
........................................................................ [  8%]
........................................................................ [ 11%]
........................................................................ [ 13%]
........................................................................ [ 15%]
........................................................................ [ 17%]
........................................................................ [ 20%]
........................................................................ [ 22%]
........................................................................ [ 24%]
........................................................................ [ 26%]
........................................................................ [ 29%]
........................................................................ [ 31%]
........................................................................ [ 33%]
........................................................................ [ 35%]
........................................................................ [ 38%]
........................................................................ [ 40%]
........................................................................ [ 42%]
........................................................................ [ 44%]
........................................................................ [ 46%]
........................................................................ [ 49%]
........................................................................ [ 51%]
........................................................................ [ 53%]
........................................................................ [ 55%]
.s...................................................................... [ 58%]
........................................................................ [ 60%]
..................................................................................................................... [ 64%]
..........................................s............................. [ 66%]
......................s................................................. [ 68%]
........................................................................ [ 70%]
........................................................................ [ 72%]
........................................................................ [ 75%]
........................................................................ [ 77%]
........................................................................ [ 79%]
........................................................................ [ 81%]
........................................................................ [ 84%]
........................................................................ [ 86%]
........................................................................ [ 88%]
........................................................................ [ 90%]
........................................................................ [ 93%]
........................................................................ [ 95%]
........................................................................ [ 97%]
........................................................................ [ 99%]
.....                                                                    [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
3214 passed, 4 skipped, 27 subtests passed in 505.16s (0:08:25)
exit = 0
2026-12-27T09:18:03.791075+00:00
```

## Inicializadores

```text
2026-12-27T09:00:51.234422+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
405 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
405 INFO: Python: 3.11.18
424 INFO: Platform: Windows-10-10.0.26200-SP0
424 INFO: Python environment: <workspace>\.venv
425 INFO: wrote <applied>\.venv\p0-probe-ls66xr8a\MuseGateway.spec
MuseGateway.exe SHA256 ef4fe30c52664e1ed44106f08a3481b8b8259116b873e0088fc0300315a426eb
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798362094.9773183, "turn_id": "91d224b8b968477e", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798362097.8629146, "turn_id": "ba67466d34a24da5", "dur_ms": 16, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798362099.4555, "turn_id": "187bcc7ca97d4c5d", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T09:01:39.897035+00:00
```

## Manifesto

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
f06a2e247eff37e49cb94cbeff25c280e928af130b8a9ac8c631938949509d61  f06a2e247eff37e49cb94cbeff25c280e928af130b8a9ac8c631938949509d61  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
4e95bcab4752e3d94b3dd463e3d94526c0344bb4ae5f92c0ea1881e393d97417  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
0ca168f9731116ba68698edc1c9fb5d34f8241ac958311ba69677ed599f7af5c  43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d  server.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5  0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
13f5eaa60aaa3a9d0e180774ae0126dced2f74c6a5a46300a928bbbc5047022b  COMPACTACAO-P0-3ff880ed-assistente.patch
fd49a3766edcbf1ac37eb0d65f1608f5d10a7081378caabc30bb74b63678b4a6  COMPACTACAO-P0-3ff880ed-gateway.patch
7134bf3048b9043fcd8687ce6f83548dffa6a4e66e4ddf372fdd57838d5442f6  COMPACTACAO-P0-0a0a9cf8.patch
b80704745fd62500a9d20d418d39edbb3f7eb34bac9e04c4d1b555d9cc833cea  COMPACTACAO-P0-b292c5d3.patch
```

## Aplicação

```text
2026-12-27T09:00:12.072259+00:00
$ git apply --no-index --check "<workspace>\.git\b292-gen.log"
exit = 0
2026-12-27T09:00:12.212445+00:00
2026-12-27T09:00:12.212445+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
exit = 0
2026-12-27T09:00:12.313360+00:00
2026-12-27T09:00:12.313360+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
exit = 0
2026-12-27T09:00:12.628648+00:00
2026-12-27T09:00:12.628648+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-0a0a9cf8.patch"
exit = 0
2026-12-27T09:00:12.787914+00:00
2026-12-27T09:00:12.787914+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-b292c5d3.patch"
exit = 0
2026-12-27T09:00:12.969532+00:00
2026-12-27T09:00:12.969532+00:00
$ git apply --stat "<workspace>\docs\COMPACTACAO-P0-b292c5d3.patch"
 docs/COMPACTION.md            |    5 ++
 server.py                     |   29 +++++++++++--
 tests/test_compaction_http.py |   91 +++++++++++++++++++++++++++++++++++++++++
 3 files changed, 121 insertions(+), 4 deletions(-)
exit = 0
2026-12-27T09:00:13.043341+00:00
2026-12-27T09:00:13.043341+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-b292c5d3.patch"
exit = 0
2026-12-27T09:00:13.126530+00:00
2026-12-27T09:00:13.126530+00:00
$ git apply --reverse --check "<workspace>\.git\b292-gen.log"
exit = 0
2026-12-27T09:00:13.206108+00:00
```

## Git final

```text
2026-12-27T09:18:44.883447+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T09:18:44.971233+00:00
2026-12-27T09:18:44.971233+00:00
$ git diff --check
warning: in the working copy of 'README.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'README.pt-BR.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/COMPACTION.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/muse-facil.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/client.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/responses_bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'scripts/muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'server.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_compaction_isolation.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_recuperacao_estabilidade.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_response_store.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_sessao_longa_ensaio.py', LF will be replaced by CRLF the next time Git touches it
exit = 0
2026-12-27T09:18:45.125419+00:00
2026-12-27T09:18:45.125419+00:00
$ git status --short
 M README.md
 M README.pt-BR.md
 M docs/COMPACTION.md
 M docs/muse-facil.md
 M iniciar_gateway.bat
 M muse/bridge.py
 M muse/client.py
 M muse/responses_bridge.py
 M scripts/bench_latency.py
 M scripts/muse_facil.py
 M server.py
 M tests/test_compaction_isolation.py
 M tests/test_muse_facil.py
 M tests/test_recuperacao_estabilidade.py
 M tests/test_response_store.py
 M tests/test_sessao_longa_ensaio.py
?? "Captura de tela 2026-12-16 002439.png"
?? docs/COMPACTACAO-P0-0a0a9cf8.patch
?? docs/COMPACTACAO-P0-3ff880ed-assistente.patch
?? docs/COMPACTACAO-P0-3ff880ed-gateway.patch
?? docs/COMPACTACAO-P0-6dab342d.patch
?? docs/COMPACTACAO-P0-b292c5d3.patch
?? docs/COMPACTACAO-P0-be790dbe.patch
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-0a0a9cf8.md
?? docs/VALIDACAO-P0-3ff880ed.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-b292c5d3.md
?? docs/VALIDACAO-P0-be790dbe.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
2026-12-27T09:18:45.225847+00:00
```
