"""Auditoria local do checkout. Executar na raiz com python -B."""
import datetime
import hashlib
import io
import os
import subprocess as sp
import sys
import tempfile
import zipfile
from importlib.metadata import version
from pathlib import Path

from verificar_p0_6373062f import BASE, DOCS, EXTRA, PATCHES, ROOT, reconstruct

REV = "9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689"
CORE = "tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py".split()
COMMANDS = {"base": CORE, "core": CORE, "matrix": ["tests/test_compaction_http.py"],
            "suite": ["tests"], "probe": ["tests/probe_compaction_startup.py"]}
RECEIPT = DOCS / "P0-9a1a4978.sha256"


def snapshot():
    paths = sp.check_output(["git", "ls-files", "-z", "--", "tests", "scripts", "muse",
                             "*.bat", "*.cmd", "requirements*.txt", "server.py",
                             "opencode.example.json", "README*.md", "docs/COMPACTION.md",
                             "docs/muse-facil.md", ".github/workflows"], cwd=ROOT).decode().split("\0")
    paths = set(filter(None, paths))
    for folder in ("muse", "scripts", "tests"):
        paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT / folder).rglob("*.py"))
    paths.update(["opencode-v2.example.jsonc", "docs/VALIDACAO-P0-ATUAL.md", "docs/auditar_p0_9a1a4978.py",
                  "docs/P0-6373062f.md", "docs/verificar_p0_6373062f.py"])
    paths.update(f"docs/P0-6373062f-{group}.patch" for group in PATCHES)
    return {p: (ROOT / p).read_bytes() for p in sorted(paths)}


def manifest(files):
    return "".join(f"{hashlib.sha256(b).hexdigest()}  {p}\n" for p, b in files.items()).encode()


def compare(dest, files):
    report = files["docs/VALIDACAO-P0-ATUAL.md"].decode()
    rows = report.split("## Manifesto dos arquivos testados", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
    names = [line.split("  ", 1)[1] for line in rows.splitlines()] + list(EXTRA)
    for name in names:
        if (dest / name).read_bytes() != files[name]:
            raise ValueError(f"patch != checkout: {name}")
    print("patch == checkout (bytes):", len(names), flush=True)
    return names


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def main(mode):
    print(now(), "referencia externa", REV, flush=True)
    if sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip() != BASE:
        raise ValueError("HEAD diferente da base")
    files = snapshot()
    raw = manifest(files)
    if mode == "freeze":
        with RECEIPT.open("xb") as out:
            out.write(raw)
    if raw != RECEIPT.read_bytes():
        raise ValueError("checkout diferente do manifesto")
    print("checkout", len(files), "SHA-256", hashlib.sha256(raw).hexdigest(), flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".git") as tmp:
        dest = Path(tmp) / "src"
        reconstruct(dest)
        names = compare(dest, files)
        if mode in ("freeze", "check"):
            return
        if mode == "base":
            dest = Path(tmp) / "base"
            with zipfile.ZipFile(io.BytesIO(sp.check_output(
                    ["git", "-c", "core.autocrlf=false", "archive", "--format=zip", BASE], cwd=ROOT))) as z:
                z.extractall(dest)
            urgent = CORE[0]
            (dest / urgent).write_bytes(files[urgent])
            print("base +", urgent, hashlib.sha256(files[urgent]).hexdigest(), flush=True)
        else:
            for path, data in files.items():
                if path not in names:
                    (dest / path).parent.mkdir(parents=True, exist_ok=True)
                    (dest / path).write_bytes(data)
            if any((dest / p).read_bytes() != b for p, b in files.items()):
                raise ValueError("copia divergente")
        state = Path(tmp) / "state"
        state.mkdir()
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("MUSE_", "OPENCODE_", "PYTEST_", "PYTHONPATH"))}
        for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            env[key] = str(state)
        env.update(MUSE_STATE_DIR=str(state), PYTHONIOENCODING="utf-8",
                   PYTEST_ADDOPTS="--tb=short --show-capture=no -rsf")
        print("Python", sys.version.split()[0], "pytest", version("pytest"), flush=True)
        cmd = [sys.executable, "-B"]
        if mode == "probe":
            (dest / ".venv").mkdir()
            env["PYTHONPATH"] = str(ROOT / ".venv/p0-probe-deps-0411")
        else:
            cmd.extend(["-m", "pytest", "-q", "-p", "no:cacheprovider"])
        cmd.extend(COMMANDS[mode])
        print("$", r".venv\Scripts\python.exe", *cmd[1:], flush=True)
        result = sp.run(cmd, cwd=dest, env=env, stdout=sp.PIPE, stderr=sp.STDOUT)
        text = result.stdout.decode("utf8", "replace").replace("\r\n", "\n")
        for path, label in [(dest, "<copy>"), (ROOT, "<workspace>"), (Path.home(), "<home>")]:
            text = text.replace(str(path), label)
        print(text, "exit =", result.returncode, now(), sep="\n", flush=True)
        if mode != "base":
            compare(dest, snapshot())
            if any((dest / p).read_bytes() != b for p, b in files.items()):
                raise ValueError("copia alterada")
        if snapshot() != files:
            raise ValueError("checkout alterado")
        print("checkout OK", len(files), flush=True)
        if result.returncode != int(mode == "base") or (mode == "base" and "4 failed, 75 passed" not in text):
            raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "check")
