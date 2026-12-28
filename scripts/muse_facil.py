"""Assistente local do Muse Gateway. Só usa a biblioteca padrão antes do boot."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
import threading
import time

FROZEN = bool(getattr(sys, "frozen", False))
HERE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[1]
LOCAL = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "muse-gateway"
HOST = "127.0.0.1"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REQUIRED = ("server.py", "requirements.txt", "muse/client.py", "muse/bridge.py")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_HTTPONLY_PREFIX = "#HttpOnly_"
_MUSE_DOMAIN = "muse.ai"


class SetupError(Exception):
    """Mensagem curta, sem dados de sessão, segura para mostrar na janela."""


def is_repo(path):
    return all((path / item).is_file() for item in REQUIRED)


def local_path(base, value):
    p = Path(value).expanduser()
    return p if p.is_absolute() else (base / p).absolute()


def settings(root):
    default = LOCAL / "state" if FROZEN else root
    state = local_path(root, os.getenv("MUSE_STATE_DIR") or default)
    cookies = local_path(root, os.getenv("MUSE_COOKIES") or "cookies-muse.txt")
    try:
        port = int(os.getenv("PORT", "18081"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise SetupError("PORT precisa ser um número entre 1 e 65535.") from None
    return state, cookies, port


def netscape_cookie_domains(text):
    """Return domains of the valid Netscape rows (7 tab-separated fields).

    Mirrors muse/client.py: '#' comments are skipped except '#HttpOnly_'
    rows. The server rewrites this file on session renewal, so a wrong
    file must be rejected before it is handed to the gateway.
    """
    domains = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("#") and not line.startswith(_HTTPONLY_PREFIX):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain = parts[0]
        if domain.startswith(_HTTPONLY_PREFIX):
            domain = domain[len(_HTTPONLY_PREFIX):]
        domain = domain.strip().lower().lstrip(".")
        if not domain or "." not in domain:
            continue
        if not parts[5].strip():
            continue
        domains.append(domain)
    return domains


def netscape_session_expiry(text):
    """Expiry unix do cookie de sessao hatch_sess (muse.ai), ou None.

    None = cookie ausente. 0 = session cookie (sem prazo, nada para
    julgar, passa). Valor positivo e comparado com o relogio: expirado
    no arquivo e a falha silenciosa que so aparecia como erro de
    sessao generico depois de iniciado.
    """
    expiry = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("#") and not line.startswith(_HTTPONLY_PREFIX):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain = parts[0]
        if domain.startswith(_HTTPONLY_PREFIX):
            domain = domain[len(_HTTPONLY_PREFIX):]
        if domain.strip().lower().lstrip(".") != _MUSE_DOMAIN:
            continue
        if parts[5].strip().lower() != "hatch_sess":
            continue
        try:
            value = int(parts[4].strip())
        except ValueError:
            continue
        if value >= 0:
            expiry = value  # 0 = session cookie: presente, sem prazo
    return expiry


def preflight(root, cookies, port):
    if not FROZEN and not is_repo(root):
        raise SetupError("Selecione a pasta do Muse Gateway que contém server.py e requirements.txt.")
    if not cookies.is_file():
        if Path(str(cookies) + ".txt").is_file():
            raise SetupError("O arquivo tem dois .txt no nome. Selecione o arquivo correto em Procurar.")
        raise SetupError("Selecione o arquivo de sessão em formato Netscape em Procurar.")
    if cookies.stat().st_size == 0:
        raise SetupError("O arquivo de sessão está vazio. Selecione um arquivo válido.")
    try:
        raw = cookies.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise SetupError("Não consegui ler o arquivo de sessão. Selecione um arquivo de texto "
                         "Netscape válido.") from None
    domains = netscape_cookie_domains(raw)
    if not domains:
        raise SetupError("O arquivo não parece estar no formato Netscape. Exporte novamente "
                         "os cookies da sua conta Muse.")
    if _MUSE_DOMAIN not in domains:
        raise SetupError("O arquivo não contém cookies do domínio muse.ai. "
                         "Selecione os cookies da sua conta Muse.")
    sessao = netscape_session_expiry(raw)
    if sessao is None:
        raise SetupError("O arquivo não tem o cookie de sessão (hatch_sess) "
                         "do domínio muse.ai. Exporte novamente os cookies "
                         "logados na sua conta Muse.")
    if 0 < sessao <= time.time():
        quando = time.strftime("%d/%m/%Y %H:%M", time.localtime(sessao))
        raise SetupError(f"O cookie de sessão expirou em {quando}. "
                         "Re-exporte os cookies da sua conta Muse (formato "
                         "Netscape) e selecione o arquivo novo.")
    # Never send an API key to, or terminate, an unrelated process on this port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            raise SetupError(f"Porta {port} indisponível. O gateway pode já estar aberto. "
                             "Confira a outra janela ou a tarefa agendada.") from None


def run_ok(args, root, timeout=45):
    env = os.environ.copy()
    # Build tools need neither the session location nor gateway keys.
    for key in list(env):
        if key.upper().startswith("MUSE_"):
            del env[key]
    try:
        return subprocess.run(
            [str(a) for a in args], cwd=root, env=env, creationflags=FLAGS,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=timeout, check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare(root, progress):
    if FROZEN:
        progress("Verificando a versão portátil…")
        return Path(sys.executable)
    venv = root / ".venv"
    exe = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    override = os.getenv("MUSE_GW_PYTHON")
    if override:
        exe = local_path(root, override)
        progress("Conferindo o Python escolhido em MUSE_GW_PYTHON…")
    else:
        if venv.is_symlink() or (hasattr(venv, "is_junction") and venv.is_junction()):
            raise SetupError("A .venv é um atalho. Se for intencional, indique o Python em MUSE_GW_PYTHON.")
        if not exe.is_file():
            if venv.exists() and (not venv.is_dir() or any(venv.iterdir())):
                raise SetupError("A .venv está incompleta. Feche os programas que a usam, renomeie "
                                 "essa pasta para guardar uma cópia e tente de novo.")
            progress("Criando o ambiente Python local…")
            if not run_ok([sys.executable, "-I", "-m", "venv", venv], root, 150):
                raise SetupError("Falha ao criar a .venv. Confira a permissão da pasta e a instalação do Python com pip.")
        if not (venv / "pyvenv.cfg").is_file():
            raise SetupError("A pasta .venv não parece ser um ambiente Python. Confira a instalação.")
    check = "import sys;sys.exit(sys.version_info < (3,11)"
    if not override:
        check += " or sys.prefix == sys.base_prefix"
    if not run_ok([exe, "-I", "-c", check + ")"], root):
        raise SetupError("Python incompatível ou ambiente movido. Use Python 3.11 ou superior e recrie a .venv se necessário.")
    req = root / "requirements.txt"
    marker = venv / ".muse-deps-v1"
    signature = hashlib.sha256(req.read_bytes()).hexdigest()
    smoke = [exe, "-I", "-c", "import fastapi, uvicorn, cryptography, websockets, requests"]
    if override:
        if not run_ok(smoke, root):
            raise SetupError("Faltam dependências no Python indicado. Instale requirements.txt nele ou remova MUSE_GW_PYTHON.")
        return exe
    if marker.is_file() and marker.read_bytes() == signature.encode() and run_ok(smoke, root):
        return exe
    progress("Instalando dependências na .venv… A primeira vez pode levar alguns minutos.")
    pip = [exe, "-I", "-m", "pip", "--disable-pip-version-check", "--no-input"]
    if not run_ok([*pip, "install", "-r", req], root, 600):
        raise SetupError("O pip não concluiu a instalação. Confira a internet e tente de novo. "
                         "Para ver os detalhes, use o comando de diagnóstico do guia.")
    if not run_ok(smoke, root) or not run_ok([*pip, "check"], root):
        raise SetupError("Há dependências ausentes ou incompatíveis na .venv. Consulte o diagnóstico do guia.")
    marker.write_bytes(signature.encode())
    return exe


def config_for(version, state, port):
    # OpenCode reads the reference. Never duplicate a key inside JSON.
    if os.getenv("MUSE_API_KEY"):
        ref = "{env:MUSE_API_KEY}"
    else:
        key_path = (state / "gateway-api-key.txt").absolute().as_posix()
        if any(ch in key_path for ch in "{}\n\r"):
            raise SetupError("O caminho da chave contém caracteres incompatíveis com o OpenCode.")
        ref = "{file:" + key_path + "}"
    settings = {"baseURL": f"http://{HOST}:{port}/v1", "apiKey": ref}
    limit = {"context": 200000, "output": 32768}
    model = {"name": "Muse", "limit": dict(limit)}
    provider = {"name": "Muse Gateway", "models": {"muse": model}}
    if version == 1:
        provider.update(npm="@ai-sdk/openai-compatible", options=settings)
        model["tool_call"] = True
        return {"provider": {"muse": provider}}
    if version == 2:
        provider.update(package="@opencode/ai/providers/openai-compatible", settings=settings)
        # Alias só para o resumo/compactação, com os mesmos limites do muse.
        # O uso normal continua em muse/muse; quem resume é o agente abaixo.
        provider["models"]["muse-compaction"] = {
            "name": "Muse • somente resumo", "limit": dict(limit)}
        return {"providers": {"muse": provider},
                "agents": {"compaction": {"model": "muse/muse-compaction"}}}
    raise SetupError("Selecione a versão 1 ou 2 do OpenCode.")


_CONFIG_NAMES = ("opencode.json", "opencode.jsonc", "config.json", "config.jsonc")
_CONFIG_MAX_BYTES = 2 * 1024 * 1024


def _custom_config_env():
    return any(os.getenv(k) for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR",
                                      "OPENCODE_CONFIG_CONTENT"))


def _parse_jsonc(text):
    """Remove comentários e vírgulas finais somente fora de strings."""
    out = []
    i = 0
    comma = None
    in_string = False
    escaped = False
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            comma = None
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < len(text) and text[i] not in "\r\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            if end < 0:
                raise ValueError("comentário JSONC não terminado")
            out.append(" ")
            i = end + 2
            continue
        if ch not in " \t\r\n":
            if ch in "}]" and comma is not None:
                out[comma] = " "
            comma = len(out) if ch == "," else None
        out.append(ch)
        i += 1
    return json.loads("".join(out))


def _compaction_conflict(data):
    if not isinstance(data, dict):
        return False
    agents = data.get("agents")
    if not isinstance(agents, dict):
        return False
    compaction = agents.get("compaction")
    if not isinstance(compaction, dict):
        return False
    model = compaction.get("model")
    # Qualquer escolha existente fora de muse/ é preservada; o valor em si
    # nunca sai daqui (só o booleano), para não expor dado da configuração.
    return (isinstance(model, str) and bool(model.strip())
            and not model.strip().startswith("muse/"))


def compaction_conflict_status(folder, custom=False):
    """'conflict', 'none' ou 'unknown', sem expor valores da configuração.

    Lê (sem alterar) os arquivos conhecidos na pasta, em JSON ou JSONC.
    Arquivo ilegível/inválido, grande demais ou configuração customizada
    fora da pasta impedem confirmar a ausência de conflito: 'unknown',
    nunca um 'none' chutado. Um conflito achado em qualquer arquivo vence.
    """
    unknown = bool(custom)
    for name in _CONFIG_NAMES:
        path = folder / name
        try:
            if not path.exists():
                continue
            if not path.is_file() or path.stat().st_size > _CONFIG_MAX_BYTES:
                unknown = True
                continue
            data = _parse_jsonc(path.read_bytes().decode("utf-8-sig"))
            if not isinstance(data, dict):
                unknown = True
                continue
        except (OSError, ValueError, RecursionError):
            unknown = True
            continue
        if _compaction_conflict(data):
            return "conflict"
    return "unknown" if unknown else "none"


_V2_FRAGMENT_HEADER = """\
// Muse Gateway — fragmento OpenCode V2. Este arquivo NÃO é carregado
// automaticamente e a sua configuração ativa não foi alterada.
//
// Merge manual (JSON ou JSONC):
// 1. Faça backup da configuração ativa antes de editar.
// 2. Incorpore providers.muse em providers, sem apagar outros provedores,
//    modelos ou chaves e sem duplicar chaves já existentes.
// 3. Só inclua agents.compaction se não houver outra escolha ativa.
//    É essa linha que faz o resumo usar muse/muse-compaction; o uso normal
//    continua em muse/muse (muse-compaction é somente resumo).
// 4. Confira vírgulas/chaves e selecione muse/muse no OpenCode.
// A chave fica só como referência {env:...} ou {file:...}; não cole o
// segredo na configuração.
//
"""

_V2_CONFLICT_NOTICE = """\
// CONFLITO DETECTADO: agents.compaction.model já usa outro provedor
// (ou um modelo fora do provedor muse). NÃO sobrescreva essa escolha.
// Preserve o modelo atual; só troque quem faz o resumo se você decidir
// isso, sabendo que alterar o modelo pode enviar conversas de outras
// sessões ao provedor escolhido. Se providers.muse já existe, confira
// o endereço e adicione apenas o alias ao Gateway correto.
//
"""

_V2_NO_CONFLICT_NOTICE = """\
// Sem conflito detectado: nos arquivos examinados, agents.compaction.model
// não aponta para outro provedor. muse/muse não ativa a rota isolada.
// Confira a seleção efetiva e preserve escolhas existentes. Não duplique
// chaves; se providers.muse já existe, confira o endereço e
// adicione apenas o alias ao Gateway correto.
//
"""

_V2_UNKNOWN_NOTICE = """\
// AVISO de conflito: não consegui confirmar se agents.compaction.model
// já usa outro provedor. Confira manualmente antes do merge: se usa,
// NÃO sobrescreva. Alterar o modelo troca quem faz o resumo e pode enviar
// conversas de outras sessões ao provedor escolhido. Se providers.muse
// já existe, confira o endereço e adicione apenas o alias ao Gateway correto.
//
"""

_V2_FRAGMENT_FOOTER = """\
// Reversão: restaure o backup; ou remova agents.compaction (ou volte o
// modelo anterior) e remova providers.muse.models["muse-compaction"]
// (remova providers.muse inteiro só se ele entrou apenas por este
// fragmento).
"""


def fragment_for(version, content, status="unknown"):
    """Texto do exemplo separado; só o V2 leva instruções de merge.

    O aviso é condicional ao status de compaction_conflict_status:
    conflito específico, ausência detectada ou não confirmado. Sem
    status conhecido, o padrão é o aviso cauteloso, nunca o otimista.
    """
    if version == 2:
        notice = {"conflict": _V2_CONFLICT_NOTICE,
                  "none": _V2_NO_CONFLICT_NOTICE}.get(status, _V2_UNKNOWN_NOTICE)
        return _V2_FRAGMENT_HEADER + notice + _V2_FRAGMENT_FOOTER + content
    return content


def config_notice(version, created, status="unknown"):
    """Texto da GUI após salvar; distingue conflito do caso normal."""
    if created:
        text = "Configuração criada. Selecione muse/muse no OpenCode."
        if version == 2:
            text += " O resumo usa muse/muse-compaction (somente resumo)."
        return text
    if version == 2:
        if status == "conflict":
            return ("CONFLITO DETECTADO: sua configuração foi preservada, sem alteração, "
                    "e agents.compaction.model já usa outro provedor (ou um modelo fora "
                    "do provedor muse). Não sobrescreva essa escolha ao incorporar o "
                    "fragmento; só troque o modelo de resumo se você decidir isso. O "
                    "aviso específico está no topo do arquivo.")
        if status == "none":
            return ("Sua configuração foi preservada, sem alteração. Sem conflito "
                    "detectado com outro provedor nos arquivos examinados. Confira "
                    "agents.compaction.model: muse/muse não ativa a rota isolada. "
                    "Preserve escolhas existentes e siga as instruções de merge "
                    "e reversão no topo do arquivo.")
        return ("Sua configuração foi preservada, sem alteração. Não consegui "
                "confirmar se agents.compaction.model já usa outro provedor: confira "
                "manualmente antes do merge e não sobrescreva outra escolha. As "
                "instruções de merge, conflito e reversão estão no topo do arquivo.")
    return ("Sua configuração foi preservada. Se o modelo já está disponível, você pode usá-lo. "
            "Caso contrário, incorpore apenas a entrada muse deste exemplo à configuração ativa.")


def save_config(folder, version, state, port):
    path, created, _ = _save_config(folder, version, state, port)
    return path, created


def _save_config(folder, version, state, port):
    """Use a mesma verificação para o fragmento e a mensagem da janela."""
    data = config_for(version, state, port)
    content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "opencode.json"
    custom = _custom_config_env()
    existing = any((folder / name).exists() for name in _CONFIG_NAMES)
    if not existing and not custom:
        try:
            with target.open("x", encoding="utf-8") as fh:
                fh.write(content)
            return target, True, "none"
        except FileExistsError:
            pass
    # A snippet is intentionally NOT auto-loaded. Existing JSON/JSONC stays
    # byte for byte untouched: comments, other providers/agents/models,
    # settings, existing credentials and custom files are never rewritten.
    # The V2 fragment is .jsonc so its merge/reversal/conflict instructions
    # can ride as comments above the JSON body; V1 keeps its plain .json.
    # Só o V2 detecta: o V1 segue intacto, sem ler a configuração.
    status = (compaction_conflict_status(folder, custom=custom)
              if version == 2 else "unknown")
    fragment = fragment_for(version, content, status)
    tag = hashlib.sha256(fragment.encode()).hexdigest()[:10]
    suffix = "exemplo.jsonc" if version == 2 else "exemplo.json"
    snippet = folder / f"muse-v{version}-{tag}.{suffix}"
    try:
        with snippet.open("x", encoding="utf-8", newline="\n") as fh:
            fh.write(fragment)
    except FileExistsError:
        if snippet.read_text(encoding="utf-8") != fragment:
            raise SetupError("Já há um exemplo diferente com este nome. Renomeie-o para continuar.")
    return snippet, False, status


def ready_message(port):
    return f"Uvicorn running on http://{HOST}:{port} "


def line_is_ready(line, port):
    """True for Uvicorn's bind message, with or without ANSI color codes.

    On Windows Uvicorn colorizes the URL ("... on \\x1b[1mhttp://..."),
    so a raw substring match against the colored bytes never succeeds.
    """
    if isinstance(line, bytes):
        line = line.decode("utf-8", "replace")
    return ready_message(port) in ANSI_RE.sub("", line)


def server_entry():
    # The parent owns the pipe. EOF requests an orderly Uvicorn shutdown,
    # including if the window disappears. No process is looked up by port.
    import _thread
    root = Path.cwd()
    if not FROZEN:
        sys.path.insert(0, str(root))
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(2, "w", encoding="utf-8", closefd=False)
    import server
    del sys.argv[1]

    def watch():
        with open(0, "rb", closefd=False) as control:
            control.read(1)
        _thread.interrupt_main()

    if "--help" not in sys.argv[1:]:
        threading.Thread(target=watch, daemon=True).start()
    server.main()


def check_health(port, state):
    key = os.getenv("MUSE_API_KEY")
    if not key:
        try:
            key = (state / "gateway-api-key.txt").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            raise SetupError("O gateway abriu, mas não foi possível ler a chave no diretório de estado.") from None
    if not key or not key.isascii() or not key.isprintable():
        raise SetupError("A chave local está vazia ou inválida. Confira a configuração.")
    # Direct to loopback only. No proxy lookup or redirects.
    conn = http.client.HTTPConnection(HOST, port, timeout=28)
    try:
        conn.request("GET", "/healthz", headers={"Authorization": "Bearer " + key})
        resp = conn.getresponse()
        if resp.status in (401, 403):
            raise SetupError("A chave local foi recusada. Confira MUSE_API_KEY e MUSE_STATE_DIR.")
        if resp.status != 200:
            raise SetupError(f"O gateway respondeu HTTP {resp.status}. Tente verificar novamente.")
        data = json.loads(resp.read(1024 * 1024))
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise SetupError("O servidor local abriu, mas o Muse não confirmou a sessão. "
                             "Confira a conexão e se o arquivo de sessão ainda é válido.")
    except (OSError, ValueError, http.client.HTTPException):
        raise SetupError("A verificação não terminou. Aguarde um pouco e tente novamente.") from None
    finally:
        conn.close()


class Running:
    def __init__(self, root, exe, state, cookies, port):
        self.state, self.port = state, port
        self.ready = threading.Event()
        state.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, MUSE_STATE_DIR=str(state), MUSE_COOKIES=str(cookies),
                   PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = [str(exe)]
        if not FROZEN:
            if env.get("MUSE_EXTERNAL_INSTANCE"):
                cmd.append("-B")
            cmd += ["-I", "-X", "utf8", str(Path(__file__).resolve())]
        cmd += ["--muse-worker", "--host", HOST, "--port", str(port)]
        self.child = subprocess.Popen(cmd, cwd=root, env=env, creationflags=FLAGS,
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE)
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        # The signal must come from this child, after its bind succeeds.
        with self.child.stderr as stream:
            for line in stream:
                if line_is_ready(line, self.port):
                    self.ready.set()

    def alive(self):
        return self.child.poll() is None

    def verify(self):
        deadline = time.monotonic() + 90
        while not self.ready.wait(0.2):
            if not self.alive():
                raise SetupError("O servidor saiu antes de abrir. Confira a porta, as dependências "
                                 "e o arquivo de sessão. Veja o diagnóstico no guia.")
            if time.monotonic() >= deadline:
                raise SetupError("O servidor ainda não sinalizou que está pronto. Tente verificar novamente.")
        if not self.alive():
            raise SetupError("O processo do gateway terminou. Confira a instalação.")
        check_health(self.port, self.state)
        if not self.alive():
            raise SetupError("O processo do gateway terminou durante a verificação.")

    def close_stdin(self):
        try:
            if self.child.stdin and not self.child.stdin.closed:
                self.child.stdin.close()
        except OSError:
            pass

    def close(self):
        # Idempotent and bounded: always releases the child so the UI can
        # leave "busy" even if the pipe or terminate misbehaves.
        self.close_stdin()
        try:
            self.child.wait(timeout=12)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            if self.alive():
                self.child.terminate()
            self.child.wait(timeout=5)
            return
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            if self.alive():
                self.child.kill()
            self.child.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def prefs_file(root):
    if FROZEN:
        return LOCAL / "portatil.json"
    tag = hashlib.sha256(os.fsencode(str(root))).hexdigest()[:12]
    return LOCAL / f"inicializador-{tag}.json"


def pick_prefs(root):
    try:
        data = json.loads(prefs_file(root).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (ValueError, OSError):
        pass
    return {}


def remember(root, cookies):
    # Store only the selected path, never copy the file or persist the executable.
    try:
        LOCAL.mkdir(parents=True, exist_ok=True)
        prefs_file(root).write_text(
            json.dumps({"arquivo": str(cookies)}), encoding="utf-8")
    except OSError:
        pass


def open_window():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from tkinter import font as tkfont
    win = tk.Tk()
    win.title("Muse Gateway")
    win.resizable(True, False)
    bg, fg, gray, blue = "#f2f5f7", "#132731", "#425c6b", "#075e56"
    win.configure(bg=bg)
    family = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
    font = tkfont.nametofont("TkDefaultFont")
    font.configure(family=family, size=10)
    win.option_add("*Font", font)

    def label(parent, content, size=10, color=fg, bold=False, **kwargs):
        return tk.Label(parent, text=content, font=(family, size, "bold" if bold else "normal"),
                        fg=color, bg=parent.cget("bg"), anchor="w", justify="left", **kwargs)

    def button(parent, text, fn, primary=False):
        return tk.Button(parent, text=text, command=fn, bd=0, padx=15, pady=8,
                         highlightthickness=1, relief="flat", cursor="hand2",
                         fg="white" if primary else fg, bg=blue if primary else "#e2eaef",
                         activebackground="#c9eae2", activeforeground=fg)

    root = HERE
    if not FROZEN and not is_repo(root):
        win.withdraw()
        choice = filedialog.askdirectory(title="Selecione a pasta confiável do Muse Gateway (contém server.py)")
        if not choice:
            win.destroy()
            return
        root = Path(choice).resolve()
        if not is_repo(root):
            messagebox.showerror("Pasta inválida", "Faltam arquivos do Muse Gateway. Selecione a pasta que contém server.py.")
            win.destroy()
            return
        win.deiconify()
    try:
        state, standard, port = settings(root)
    except SetupError as exc:
        messagebox.showerror("Configuração inválida", str(exc))
        win.destroy()
        return
    saved = pick_prefs(root).get("arquivo")
    if not os.getenv("MUSE_COOKIES") and not standard.is_file() and isinstance(saved, str) and saved:
        standard = Path(saved)
    selected = tk.StringVar(value=str(standard) if standard.is_file() or os.getenv("MUSE_COOKIES") else "")
    messages = queue.Queue()
    current = None
    busy = False
    closing = False
    head = tk.Frame(win, bg=fg, padx=26, pady=17)
    head.pack(fill="x")
    label(head, "Muse Gateway", 18, "white", True).pack(anchor="w")
    label(head, "Versão portátil" if FROZEN else "Assistente de instalação e início", 10, "#bfe2e0").pack(anchor="w")
    panel = tk.Frame(win, bg=bg, padx=26, pady=20)
    panel.pack(fill="x")
    label(panel, "Arquivo de sessão do Muse", 11, bold=True).pack(anchor="w")
    label(panel, "Escolha seu .txt no formato Netscape. Guarde-o em uma pasta privada.", color=gray).pack(anchor="w", pady=(2, 9))
    row = tk.Frame(panel, bg=bg)
    row.pack(fill="x")
    entry = tk.Entry(row, textvariable=selected, readonlybackground="white", state="readonly",
                     fg=fg, width=56, bd=1, relief="solid", font=(family, 10))
    entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 9))

    def browse():
        name = filedialog.askopenfilename(parent=win, title="Selecione seu arquivo de sessão",
                                         filetypes=[("Arquivo de texto", "*.txt"), ("Todos os arquivos", "*")])
        if name:
            selected.set(name)
            entry.xview_moveto(1)
            notice("Arquivo selecionado. Clique em Iniciar para verificar a conexão.", gray)

    browse_btn = button(row, "Procurar…", browse)
    browse_btn.pack(side="right")
    if not FROZEN:
        label(panel, "Pasta do projeto", 10, bold=True).pack(anchor="w", pady=(15, 0))
        label(panel, str(root), 9, color=gray, wraplength=530).pack(anchor="w")
    box = tk.Frame(panel, bg="white", padx=14, pady=12)
    box.pack(fill="x", pady=(18, 14))
    address = f"http://{HOST}:{port}/v1"
    label(box, address, 10, bold=True).pack(anchor="w")
    status = label(box, "", color=gray, wraplength=515, width=64, height=4)
    status.pack(fill="x")
    actions = tk.Frame(panel, bg=bg)
    actions.pack(fill="x")

    def notice(text, color=blue):
        status.configure(text=text, fg=color)

    def update_buttons():
        on = current is not None and current.alive()
        start.configure(state="disabled" if busy else "normal",
                        text="Verificar novamente" if on else "Iniciar")
        stop.configure(state="normal" if on and not busy else "disabled")
        config.configure(state="normal" if on and not busy else "disabled")
        browse_btn.configure(state="disabled" if on or busy or os.getenv("MUSE_EXTERNAL_INSTANCE") else "normal")

    def configure_client():
        dialog = tk.Toplevel(win)
        dialog.title("Configurar OpenCode")
        dialog.configure(bg=bg, padx=22, pady=18)
        dialog.transient(win)
        dialog.resizable(False, False)
        label(dialog, "Qual versão você usa?", 12, bold=True).pack(anchor="w")
        label(dialog, "Para conferir, use opencode --version no terminal.\n"
              "Se já existir uma configuração, vou salvar só um exemplo.\n"
              "Em uma instalação nova, vou criar o arquivo opencode.json.",
              color=gray).pack(anchor="w", pady=(6, 16))
        buttons = tk.Frame(dialog, bg=bg)
        buttons.pack(fill="x")
        def select(version):
            dialog.destroy()
            write_config(version)
        button(buttons, "OpenCode 1", lambda: select(1)).pack(side="left")
        button(buttons, "OpenCode 2", lambda: select(2), True).pack(side="left", padx=10)
        button(buttons, "Cancelar", dialog.destroy).pack(side="right")
        dialog.grab_set()
        dialog.bind("<Escape>", lambda event: dialog.destroy())

    def write_config(version):
        folder = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
        try:
            path, created, status = _save_config(folder, version, state, port)
        except (OSError, ValueError, SetupError):
            messagebox.showerror("OpenCode", "Não consegui salvar a configuração. Confira a pasta e as permissões.", parent=win)
            return
        text = config_notice(version, created, status)
        messagebox.showinfo("OpenCode", text + "\n\n" + str(path), parent=win)
        if not created and os.name == "nt":
            try:
                os.startfile(str(folder))
            except OSError:
                pass

    def work(fn):
        nonlocal busy
        busy = True
        update_buttons()

        def run():
            try:
                fn()
            except SetupError as exc:
                messages.put(("error", str(exc)))
            except (OSError, ValueError, subprocess.SubprocessError):
                messages.put(("error", "Não consegui acessar um arquivo ou iniciar o processo. Confira as permissões e a pasta."))
            except Exception:
                messages.put(("error", "Não foi possível concluir a operação. Consulte o diagnóstico no guia."))
            finally:
                messages.put(("done", None))
        threading.Thread(target=run, daemon=True).start()

    def launch():
        existing = current
        if existing is None and not selected.get():
            browse()
            if not selected.get():
                return
        cookies = local_path(root, selected.get())

        def boot():
            def tell(s):
                messages.put(("status", s))
            process = existing
            if process is None:
                preflight(root, cookies, port)
                tell("Preparando o ambiente…")
                exe = prepare(root, tell)
                tell("Iniciando o servidor local…")
                process = Running(root, exe, state, cookies, port)
                messages.put(("process", process))
            tell("Verificando o servidor e a sessão do Muse…")
            process.verify()
            remember(root, cookies)
            messages.put(("ok", "Conectado ao Muse. Mantenha a janela aberta enquanto usa o gateway."))
        work(boot)

    def shutdown():
        if not closing and not messagebox.askokcancel(
                "Parar o gateway?", "As chamadas desta instância serão interrompidas.", parent=win):
            return
        process = current
        if process:
            notice("Encerrando o gateway…", gray)
            def finish():
                try:
                    process.close()
                except Exception:
                    pass
                messages.put(("stopped", None))
            work(finish)

    def on_close():
        nonlocal closing
        if busy:
            notice("Aguarde a etapa atual terminar antes de fechar.", gray)
            return
        if current and current.alive():
            if not messagebox.askokcancel("Encerrar o gateway?", "Isso interrompe as chamadas desta instância.", parent=win):
                return
            closing = True
            shutdown()
        else:
            win.destroy()

    def poll():
        nonlocal current, busy, closing
        while True:
            try:
                kind, value = messages.get_nowait()
            except queue.Empty:
                break
            if kind == "process":
                current = value
            elif kind == "done":
                busy = False
            elif kind == "stopped":
                current = None
                notice("Gateway parado. Você pode iniciá-lo novamente.", gray)
            elif kind == "error":
                closing = False
                notice(value, "#9c3f16")
            else:
                notice(value, blue if kind == "ok" else gray)
        if current and not current.alive() and not busy:
            current.close_stdin()
            current = None
            if status.cget("fg") != "#9c3f16":
                notice("O gateway encerrou. Confira a sessão e tente novamente.", "#9c3f16")
        if closing and current is None and not busy:
            win.destroy()
            return
        update_buttons()
        win.after(180, poll)

    start = button(actions, "Iniciar", launch, True)
    start.pack(side="left")
    config = button(actions, "Configurar OpenCode", configure_client)
    config.pack(side="left", padx=10)
    stop = button(actions, "Parar", shutdown)
    stop.pack(side="right")
    notice("Escolha seu arquivo de sessão e clique em Iniciar." if FROZEN else
           "No primeiro uso, o assistente prepara a .venv e instala as dependências do projeto pela internet.", gray)
    update_buttons()
    win.protocol("WM_DELETE_WINDOW", on_close)
    win.update_idletasks()
    win.minsize(win.winfo_reqwidth(), win.winfo_reqheight())
    win.after(180, poll)
    if "--test-ui" in sys.argv:
        if str(start.cget("state")) != "normal" or str(stop.cget("state")) != "disabled":
            raise RuntimeError("Estado inicial da janela inválido")
        configure_client()
        win.update_idletasks()
        win.after(500, win.destroy)
    win.mainloop()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--muse-worker"]:
        server_entry()
    else:
        open_window()
