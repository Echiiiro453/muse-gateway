"""Compara a entrega recebida com a cópia submetida e testa a correção isolada."""
import argparse
import os
import subprocess as sp
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

import auditar_p0_9a1a4978 as runner
import verificar_p0_6373062f as builder

REV = "42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78"
REPORT = runner.DOCS / "P0-42765a8c.md"
INPUTS = {
    "P0-0f584900.md": "bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f",
    "auditar_p0_0f584900.py": "eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4",
}
CHANGED = {"server.py", "tests/test_compaction_http.py", "docs/COMPACTION.md"}


def digest(data):
    return sha256(data).hexdigest()


def compare_submission(submitted):
    receipt = REPORT.read_bytes()
    originals = {}
    for name, expected in INPUTS.items():
        disk = (runner.DOCS / name).read_bytes()
        marker = f"<!-- original {name} -->\n".encode()
        attached = receipt.split(marker, 1)[1][:len(disk)]
        if attached != disk or digest(disk) != expected:
            raise ValueError(name)
        if submitted and (submitted / "docs" / name).read_bytes() != disk:
            raise ValueError(f"artefato submetido divergente: {name}")
        print(name, len(disk), "bytes", digest(disk), "anexo == checkout",
              "== cópia recebida" if submitted else "")
        originals[name] = disk
    return originals["P0-0f584900.md"]


def check_tree(src, files):
    if runner.snapshot() != files:
        raise ValueError("checkout alterado")
    for path, data in files.items():
        if (src / path).read_bytes() != data:
            raise ValueError(path)
    print("cópia == checkout", len(files), digest(runner.manifest(files)), flush=True)


def audit(mode, submitted):
    print(REV, mode, runner.now())
    receipt = REPORT.read_bytes()
    print("SHA-256 do relatório em leitura:", digest(receipt))
    original = compare_submission(submitted)
    previous = runner.RECEIPT.read_bytes()
    if previous not in original or digest(previous) != "daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17":
        raise ValueError("manifesto de entrada")
    before = {p: h for h, p in (row.split("  ", 1) for row in previous.decode().splitlines())}
    files = runner.snapshot()
    if files.keys() != before.keys() or {p for p in files if digest(files[p]) != before[p]} != CHANGED:
        raise ValueError("mudanças fora da correção")
    if runner.manifest(files) not in REPORT.read_bytes():
        raise ValueError("manifesto corrigido divergente")
    for p in sorted(CHANGED):
        print(p, before[p], "->", digest(files[p]))
    with tempfile.TemporaryDirectory(dir=runner.ROOT / ".git") as tmp:
        lab = Path(tmp)
        src = lab / "src"
        for group, expected in builder.PATCHES.items():
            marker = f"## Diff integral: {group}\n\n````diff\n".encode()
            raw = original.split(marker, 1)[1].split(b"\n````\n", 1)[0] + b"\n"
            builder.check(raw, expected, group)
            (lab / f"P0-6373062f-{group}.patch").write_bytes(raw)
        (lab / "VALIDACAO-P0-ATUAL.md").write_bytes(files["docs/VALIDACAO-P0-ATUAL.md"])
        builder.DOCS = lab
        builder.reconstruct(src)
        delta = REPORT.read_bytes().split(b"<!-- delta -->\n```diff\n", 1)[1].split(b"\n```\n", 1)[0] + b"\n"
        for p in ("server.py", "tests/test_compaction_http.py"):
            builder.check((src / p).read_bytes(), before[p], p)
        sp.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "-"],
               input=delta, cwd=src, check=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(lab)))
        for p, data in files.items():
            path = src / p
            if p in ("server.py", "tests/test_compaction_http.py"):
                if path.read_bytes() != data:
                    raise ValueError(p)
            elif not path.exists() or path.read_bytes() != data:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        check_tree(src, files)
        if mode != "check":
            state = lab / "state"
            state.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
                ("MUSE_", "OPENCODE_", "PYTEST_", "PYTHONPATH", "ALLOW_GOAL_BATTERY_SKIP"))}
            for key in ("MUSE_STATE_DIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
                env[key] = str(state)
            env["PATH"] = str(runner.ROOT / ".venv/node24/node_modules/node/bin") + os.pathsep + env["PATH"]
            env.update(PYTHONIOENCODING="utf-8", PYTEST_ADDOPTS="--tb=short --show-capture=no -rsf")
            args = ["-B"]
            if mode == "probe":
                (src / ".venv").mkdir()
                env["PYTHONPATH"] = str(runner.ROOT / ".venv/p0-probe-deps-0411")
            else:
                args.extend(["-m", "pytest", "-q", "-p", "no:cacheprovider"])
            args.extend(runner.COMMANDS[mode])
            print(runner.now(), r".venv\Scripts\python.exe", *args, flush=True)
            result = sp.run([sys.executable, *args], cwd=src, env=env, stdout=sp.PIPE, stderr=sp.STDOUT)
            text = result.stdout.decode("utf8", "replace").replace("\r\n", "\n")
            for path, label in [(src, "<copy>"), (runner.ROOT, "<workspace>"), (Path.home(), "<home>")]:
                text = text.replace(str(path), label)
            print(text.rstrip())
            print(runner.now(), "exit =", result.returncode)
            check_tree(src, files)
            result.check_returncode()
    compare_submission(submitted)
    if REPORT.read_bytes() != receipt:
        raise ValueError("relatório alterado durante a execução")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["check", "core", "matrix", "suite", "probe"])
    parser.add_argument("--submitted", type=Path, help="Raiz independente contendo docs/ da revisão 42765a8c")
    parser.add_argument("--delivery", type=Path, help="Raiz de uma exportação da entrega corrigida")
    args = parser.parse_args()
    if args.delivery:
        for path in (REPORT, Path(__file__).resolve(), *(runner.ROOT / p for p in CHANGED)):
            if path.read_bytes() != (args.delivery / path.relative_to(runner.ROOT)).read_bytes():
                raise ValueError(f"entrega divergente: {path.name}")
        print("5/5 arquivos da entrega corrigida idênticos à exportação")
    audit(args.mode, args.submitted)
