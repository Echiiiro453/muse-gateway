"""Reconstitui a revisão P0 em pasta temporária sem alterar o checkout."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
BASE = "9be6e35cb6d830ea5475b9c4d58105113eb34324"
MANIFEST = "4792317afec64a8bdeb0f5448e91f2b1508283694802fbbcdcf5d5beaf97f2c6"
PATCHES = {
    "assistente": "974f143af9868385f119684b12bfa4a2748fbf0b9dd9439377fceb69dd52066f",
    "rota": "5af5217cde31ab9adb9cb361bd99885caea1bdbe14bdc9887373747e9d46e378",
    "testes": "cfcc9928fbce84fd4364c603d47f96dfa91d53dfa3e36f688f0be35a0c5533be",
}
# Comprimentos dos blocos alternados CRLF/LF na cópia usada pelo pytest.
EOL = {
    "scripts/muse_facil.py": [
        259, 5, 15, 3, 3, 4, 5, 10, 35, 5, 15, 1, 84, 7, 10, 1, 20, 1, 292, 1, 3, 1, 135],
    "server.py": [
        21, 2, 3320, 1, 23, 8, 4, 2, 4, 10, 5, 2, 5, 2, 4, 2, 22, 1, 33, 1, 1485,
        8, 200, 3, 864, 9, 6, 2, 248, 16, 17, 9, 18, 34, 22, 11, 7, 1, 18, 4, 18,
        4, 7, 5, 5, 3, 2394, 4, 260, 2, 432, 2, 3, 14, 44, 1, 4, 8, 110, 2, 7, 2,
        7, 2, 648],
}
EXTRA = {
    "tests/test_recuperacao_estabilidade.py": "991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12",
    "tests/test_response_store.py": "622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd",
}


def check(data, digest, label):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 divergente: {label}")


def reconstruct(dest):
    report = (DOCS / "VALIDACAO-P0-ATUAL.md").read_text(encoding="utf8")
    manifest = report.split("## Manifesto dos arquivos testados", 1)[1].split(
        "```text\n", 1)[1].split("```", 1)[0]
    check(manifest.encode(), MANIFEST, "manifesto")
    expected = {p: h for h, p in (line.split("  ", 1) for line in manifest.splitlines())}
    archive = subprocess.check_output(["git", "-c", "core.autocrlf=false", "archive",
                                       "--format=zip", BASE], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        z.extractall(dest)
    for group, digest in PATCHES.items():
        patch = DOCS / f"P0-6373062f-{group}.patch"
        data = patch.read_bytes().replace(b"\r\n", b"\n")
        check(data, digest, patch.name)
        for options in (["--check"], []):
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply", *options, "-"],
                           input=data, cwd=dest, check=True,
                           env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(dest.parent)))
        print(patch.name, "OK", flush=True)
    for path, runs in EOL.items():
        target = dest / path
        lines = target.read_bytes().splitlines(keepends=True)
        if sum(runs) != len(lines):
            raise ValueError(path)
        start = 0
        for i, count in enumerate(runs):
            if i % 2 == 0:
                lines[start:start+count] = [
                    line.replace(b"\n", b"\r\n") for line in lines[start:start+count]]
            start += count
        target.write_bytes(b"".join(lines))
    for path, digest in (expected | EXTRA).items():
        check((dest / path).read_bytes(), digest, path)
    print(f"SHA-256 OK: {len(expected)} do manifesto + {len(EXTRA)} testes adicionais", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / ".git") as tmp:
        dest = Path(tmp) / "src"
        reconstruct(dest)
        if sys.argv[1:]:
            env = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(("MUSE_", "OPENCODE_", "PYTEST_", "PYTHONPATH"))}
            env["MUSE_STATE_DIR"] = str(Path(tmp) / "state")
            Path(env["MUSE_STATE_DIR"]).mkdir()
            sys.exit(subprocess.call([sys.executable, "-B", "-m", "pytest", "-q",
                                      "-p", "no:cacheprovider", *sys.argv[1:]], cwd=dest, env=env))
