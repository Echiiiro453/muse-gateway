"""Confere os dois artefatos de 0f584900 e a árvore efetivamente usada pelo pytest."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REV = "0f5849009854ade55100bd285d93e19379753e90ba522fc88b61fa34ffb84ba8"
DOCS = Path(__file__).resolve().parent
INPUTS = {
    "P0-88d03e3c.md": (6705, "52906f3bc9c199de496704cec6406f916cf8a16d5f9f0fc79883131a4ba74b7f"),
    "auditar_p0_88d03e3c.py": (56, "2255b4b9a5940cc0dec9958f9151ee31606ae75d5365af59101244f09e354570"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inputs():
    for path, (lines, digest) in INPUTS.items():
        data = (DOCS / path).read_bytes()
        if len(data.splitlines()) != lines or sha(data) != digest:
            raise ValueError(path)
        print(path, lines, sha(data))


def compare(root, manifest, detail=False):
    # Leitura direta dos bytes de cada lado, não só comparação de recibos.
    for name, expected in manifest.items():
        checkout = (DOCS.parent / name).read_bytes()
        actual = (root / name).read_bytes()
        if actual != checkout or sha(actual) != expected:
            raise ValueError(f"divergência: {name}")
        if detail:
            print(sha(actual), sha(checkout), name)
    print("manifesto == cópia == checkout:", len(manifest), "arquivos", flush=True)


def run(mode):
    print("revisão externa", REV, "modo", mode)
    inputs()
    import auditar_p0_88d03e3c as submitted
    from auditar_p0_88d03e3c import builder, runner
    submitted.verify()
    text = submitted.REPORT.read_text(encoding="utf8")
    raw = text.split("## Manifesto integral", 1)[1].split("````text\n", 1)[1].split("````", 1)[0].encode()
    if raw != runner.manifest(runner.snapshot()) or raw != runner.RECEIPT.read_bytes():
        raise ValueError("manifesto submetido diferente do checkout")
    manifest = {p: h for h, p in (line.split("  ", 1) for line in raw.decode().splitlines())}
    if len(manifest) != 139:
        raise ValueError("manifesto incompleto")
    print("SHA-256 do manifesto extraído", sha(raw))
    print("SHA-256 do auditor em execução", sha(Path(__file__).read_bytes()))
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=runner.ROOT).decode().strip() != builder.BASE:
        raise ValueError("base Git divergente")
    with tempfile.TemporaryDirectory(dir=runner.ROOT / ".git") as tmp:
        lab = Path(tmp)
        submitted.extract(lab)
        builder.DOCS = lab
        src = lab / "src"
        builder.reconstruct(src)
        files = runner.snapshot()
        protected = runner.compare(src, files)
        for name, data in files.items():
            if name not in protected:
                path = src / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        compare(src, manifest, mode == "check")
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
            p = subprocess.run([sys.executable, *args], cwd=src, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
            out = p.stdout.decode("utf8", "replace").replace("\r\n", "\n")
            for path, label in [(src, "<copy>"), (runner.ROOT, "<workspace>"), (Path.home(), "<home>")]:
                out = out.replace(str(path), label)
            print(out.rstrip())
            print(runner.now(), "exit =", p.returncode)
            compare(src, manifest)
            if p.returncode:
                raise SystemExit(p.returncode)
    if runner.manifest(runner.snapshot()) != raw:
        raise ValueError("checkout alterado")
    inputs()
    print("OK", REV, mode, sha(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["check", "core", "matrix", "suite", "probe"])
    run(parser.parse_args().mode)
