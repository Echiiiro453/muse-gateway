"""Preparação offline e execução por instância. Usar python -B."""
import argparse
from contextlib import closing
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import backup_state as backup

ROOT = Path(__file__).resolve().parents[1]
DB = "responses_store.db"
KEY = "gateway-api-key.txt"
COOKIE = "cookies-muse.txt"
PROFILE = "instancia-muse.json"
REQUIRED = (KEY, "sessions.json")
OPTIONAL = (
    "gateway-tasks.json", "gateway-node.json", "gateway-nodes.json",
    "presence-node.json", "media_map.json", "metrics_history.jsonl",
    "turns_journal.jsonl", "metrics_history.jsonl.old", "turns_journal.jsonl.old",
    "watchdog_state.json", "watchdog.jsonl", "SESSAO-EXPIRADA.txt", "WATCHDOG-ALERTA.txt",
)


class Refusal(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Refusal(message)


def safe(path):
    path = Path(path)
    require(".." not in path.parts and path.is_absolute(), "use caminhos absolutos sem '..'")
    backup._validar_sem_reparse(path, rotulo="caminho")
    return path


def configured(name, default):
    return safe(ROOT / (os.environ.get(name) or default))


def separate(a, b):
    return not (a.is_relative_to(b) or b.is_relative_to(a))


def private_parent(parent):
    require(parent.is_dir(), "crie antes a pasta privada da instância")
    if os.name != "nt":
        require(parent.stat().st_uid == os.getuid() and not parent.stat().st_mode & 0o077,
                "a pasta da instância deve pertencer ao usuário e ter modo 700")
        return
    # Verifica SIDs, independente do idioma. Não muda permissões do operador.
    code = """
    $ErrorActionPreference='Stop'
    $sid=[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $allowed=@($sid,'S-1-5-18','S-1-5-32-544','S-1-3-0','S-1-3-4')
    $acl=[IO.Directory]::GetAccessControl($env:MUSE_CHECK_DIR, 'Owner,Access')
    if ($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -notin $allowed){exit 2}
    foreach($ace in $acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier])){
      if($ace.AccessControlType -eq 'Allow' -and $ace.IdentityReference.Value -notin $allowed){exit 3}
    }
    """
    check = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", code],
                           env=dict(os.environ, MUSE_CHECK_DIR=str(parent)),
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    require(check.returncode != 2, "proprietário não autorizado na pasta da instância")
    require(check.returncode != 3, "ACL permite acesso a terceiros na pasta da instância")
    require(check.returncode == 0, "ACL ilegível na pasta da instância")


def inspect_file(p):
    safe(p)
    require(p.is_file(), "arquivo exigido ausente ou inacessível")
    if p.name == KEY:
        require(bool(p.read_text(encoding="utf-8").strip()), "chave vazia")
    elif p.suffix == ".json":
        obj = json.loads(p.read_bytes())
        require(isinstance(obj, dict), "estrutura JSON inválida")
        if p.name == "sessions.json":
            require(all(isinstance(v, dict) and isinstance(v.get("sid"), str) and v["sid"]
                        for v in obj.values()), "registro de sessão inválido")
        if p.name == "gateway-nodes.json":
            require(isinstance(obj.get("nodes"), list), "lista de nós inválida")
        if p.name == "gateway-tasks.json":
            require(obj.get("version") == 1 and isinstance(obj.get("tasks"), dict),
                    "ledger de tarefas inválido")
    return p.stat().st_size, p.stat().st_mtime_ns


def db_rows(conn):
    require(conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite inválido")
    conn.execute("SELECT seq,response_id,ts,size,payload FROM responses LIMIT 0")
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {name: conn.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0]
            for (name,) in tables}


def inventory(src, cookies, db):
    files = {name: src / name for name in REQUIRED}
    files.update({name: src / name for name in OPTIONAL if os.path.lexists(src / name)})
    stamps = {name: inspect_file(p) for name, p in files.items()}
    for p in (cookies, db):
        require(inspect_file(p)[0] > 0, "cookie ou banco vazio")
        stamps[str(p)] = inspect_file(p)
    for suffix in ("-wal", "-shm", "-journal"):
        side = safe(Path(str(db) + suffix))
        if suffix != "-shm" and side.exists():
            stamps[str(side)] = inspect_file(side)
    return files, stamps


def prepare(dest, offline=False):
    dest = safe(dest)
    src = configured("MUSE_STATE_DIR", ROOT)
    cookies = configured("MUSE_COOKIES", ROOT / COOKIE)
    db = configured("MUSE_RESPONSES_DB", src / DB)
    cache = configured("MUSE_MEDIA_CACHE_DIR", Path(os.getenv("LOCALAPPDATA") or Path.home()) /
                       "muse-gateway" / "media")
    require(separate(ROOT, dest) and separate(src, dest) and separate(cache, dest)
            and separate(cookies, dest) and separate(db, dest), "destino sobreposto")
    require(not os.path.lexists(dest), "destino já existe; nenhuma cópia sobrescrita")
    private_parent(dest.parent)
    if offline:
        port = int(os.getenv("PORT", "18081"))
        require(0 < port < 65536, "porta inválida")
        with socket.socket() as probe:
            try:
                if os.name == "nt":
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind(("127.0.0.1", port))
            except OSError:
                raise Refusal("porta ocupada; pare o gateway e confirme a instância") from None
    files, before = inventory(src, cookies, db)
    own_cache = not os.getenv("MUSE_MEDIA_CACHE_DIR") or cache.is_relative_to(ROOT)
    if own_cache and "media_map.json" in files:
        for item in json.loads(files["media_map.json"].read_bytes()).values():
            sha = item.get("sha") if isinstance(item, dict) else None
            require(isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha), "mapa de mídia inválido")
            cached = safe(cache / (sha + ".bin"))
            if cached.exists():
                files["media/" + cached.name] = cached
    copy_cookie = cookies.is_relative_to(ROOT) or cookies.is_relative_to(src)
    copy_db = db.is_relative_to(ROOT) or db.is_relative_to(src)
    if copy_cookie:
        files[COOKIE] = cookies
    size = sum(s for s, _ in before.values()) + sum(p.stat().st_size for n,p in files.items() if n.startswith("media/"))
    require(shutil.disk_usage(dest.parent).free > size * 2, "espaço insuficiente")
    if not offline:
        print(f"Prévia: {len(files)} arquivos e SQLite; destino livre. Nenhuma cópia.")
        return
    profile = {"root": str(ROOT), "state": str(dest), "source": str(src),
               "source_db": str(db), "source_cookie": str(cookies),
               "cookies": str(dest / COOKIE if copy_cookie else cookies),
               "db": str(dest / DB if copy_db else db), "source_cache": str(cache),
               "cache": str(dest / "media" if own_cache else cache),
               "required": [n for n in files if n.endswith(".json") or n == KEY]}
    stage = Path(tempfile.mkdtemp(prefix=".muse-", dir=dest.parent))
    try:
        if own_cache:
            (stage / "media").mkdir()
        for name, source in files.items():
            shutil.copyfile(source, stage / name)
            require(filecmp.cmp(stage / name, source, shallow=False), "cópia divergente")
        with closing(backup._abrir_sqlite_ro(db)) as conn, closing(sqlite3.connect(stage / DB)) as out:
            conn.execute("BEGIN")
            counts = db_rows(conn)
            conn.backup(out)
            require(db_rows(out) == counts, "contagens SQLite divergentes")
        if not copy_db:
            (stage / DB).unlink()  # banco externo continua no caminho configurado
        require(inventory(src, cookies, db)[1] == before, "origem mudou durante a cópia")
        (stage / PROFILE).write_text(json.dumps(profile), encoding="utf-8")
        backup._rename_sem_substituir(stage, dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print("Estado preparado e verificado. Nenhum serviço iniciado.")


def environment(dest):
    dest = safe(dest)
    private_parent(dest.parent)
    require(separate(ROOT, dest), "destino dentro do projeto")
    cfg = json.loads(safe(dest / PROFILE).read_bytes())
    require(Path(cfg["root"]) == ROOT and Path(cfg["state"]) == dest, "perfil de outra instalação")
    for name in (*REQUIRED, *cfg["required"]):
        require(name in (*REQUIRED, *OPTIONAL), "perfil inválido")
        inspect_file(dest / name)
    paths = {"MUSE_STATE_DIR": dest, "MUSE_COOKIES": safe(cfg["cookies"]),
             "MUSE_RESPONSES_DB": safe(cfg["db"]), "MUSE_MEDIA_CACHE_DIR": safe(cfg["cache"])}
    originals = {"MUSE_STATE_DIR": cfg["source"], "MUSE_COOKIES": cfg["source_cookie"],
                 "MUSE_RESPONSES_DB": cfg["source_db"], "MUSE_MEDIA_CACHE_DIR": cfg["source_cache"]}
    for name, path in paths.items():
        require(separate(ROOT, path), "perfil aponta para o código")
        if os.environ.get(name):
            require(configured(name, path) in (path, Path(originals[name])), "override incompatível")
    inspect_file(paths["MUSE_COOKIES"])
    inspect_file(paths["MUSE_RESPONSES_DB"])
    require(paths["MUSE_COOKIES"].stat().st_size > 0, "cookies vazios")
    for suffix in ("-wal", "-shm", "-journal"):
        safe(Path(str(paths["MUSE_RESPONSES_DB"]) + suffix))
    with closing(backup._abrir_sqlite_ro(paths["MUSE_RESPONSES_DB"])) as conn:
        conn.execute("SELECT response_id FROM responses LIMIT 0")
    require(all(os.access(p, os.W_OK) for p in (dest, paths["MUSE_RESPONSES_DB"],
                paths["MUSE_RESPONSES_DB"].parent, paths["MUSE_COOKIES"],
                paths["MUSE_COOKIES"].parent)), "estado sem permissão de escrita")
    with tempfile.TemporaryFile(dir=dest):
        pass
    key = (dest / KEY).read_text(encoding="utf-8").strip()
    require(all(not os.getenv(n) or os.getenv(n).strip() == key
                for n in ("MUSE_API_KEY", "MUSE_GATEWAY_API_KEY")), "chave explícita divergente")
    require(os.getenv("MUSE_TURNS_JOURNAL", "").lower().strip() not in ("off", "0", "false"),
            "diário desativado")
    return dict(os.environ) | {n: str(p) for n, p in paths.items()} | {
        "PYTHONDONTWRITEBYTECODE": "1", "MUSE_EXTERNAL_INSTANCE": "1",
        "MUSE_GW_PYTHON": os.getenv("MUSE_GW_PYTHON") or sys.executable,
        "MUSE_GW_PORT": os.getenv("PORT", "18081"),
        "MUSE_MONITOR_KEY_PATH": os.getenv("MUSE_MONITOR_KEY_PATH") or str(dest / KEY)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preview", "apply", "check", "run"))
    parser.add_argument("dest", type=Path)
    parser.add_argument("--writers-stopped", action="store_true")
    parser.add_argument("--role", choices=("server", "assistant", "manager", "watchdog", "backup"))
    args = parser.parse_args()
    try:
        if args.mode in ("preview", "apply"):
            require(args.mode == "preview" or args.writers_stopped, "confirme a parada dos escritores")
            prepare(args.dest, args.mode == "apply")
        else:
            env = environment(args.dest)
            if args.mode == "run":
                cmd = {"server": [sys.executable, "-B", "server.py"],
                       "assistant": [sys.executable, "-B", "-I", "scripts/muse_facil.py"],
                       "manager": ["cmd.exe", "/d", "/c", "iniciar_gateway.bat"],
                       "watchdog": [sys.executable, "-B", "scripts/watchdog.py"],
                       "backup": [sys.executable, "-B", "scripts/backup_state.py",
                                  "--out", str(args.dest.parent / "backups")]}
                cookie = Path(env["MUSE_COOKIES"])
                if not cookie.is_relative_to(args.dest):
                    cmd["backup"].extend(["--extra-file", str(cookie)])
                require(args.role in cmd, "selecione --role")
                return subprocess.call(cmd[args.role], cwd=ROOT, env=env)
            print("Perfil e estado conferidos.")
        return 0
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
        # Não ecoar conteúdo de JSON, caminhos privados ou identificadores.
        print("Operação recusada:", str(exc) if isinstance(exc, Refusal) else
              f"estado inválido ou inacessível ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
