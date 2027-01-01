"""Confere a revisão externa e executa os testes sobre os diffs do relatório."""
import hashlib
import sys
import tempfile
from pathlib import Path

import auditar_p0_9a1a4978 as runner
import verificar_p0_6373062f as builder

REV = "88d03e3c37ecb4669f866ed0108a8d27ffdfdb5ef91020accf8765fa4040db6c"
REPORT = runner.DOCS / "P0-88d03e3c.md"
EXPECTED = {
    "AUDITORIA-P0-9a1a4978.md": "dd6b6434f5e577207ab96e596b35a1e3542fbb10d0231c8b4844203697316424",
    "COMPACTION.md": "9bea4966bf12a25cf281014dfbf4629b43e09f86efddd53389d978f0370a9613",
    "P0-9a1a4978.sha256": "daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17",
    "auditar_p0_9a1a4978.py": "87d2066b11c7ee721495de43e980b53ba84b5d47694225a187d588bac9b5e78d",
}


def verify():
    for name, digest in EXPECTED.items():
        builder.check((runner.DOCS / name).read_bytes(), digest, name)
    print("88d03e3c: 4/4 arquivos conferidos", flush=True)


def extract(dest):
    text = REPORT.read_text(encoding="utf8")
    if REV not in text or runner.RECEIPT.read_text(encoding="utf8") not in text:
        raise ValueError("referência ou manifesto ausente no relatório")
    for group, digest in builder.PATCHES.items():
        marker = f"## Diff integral: {group}\n\n````diff\n"
        if text.count(marker) != 1:
            raise ValueError(group)
        raw = text.split(marker)[1].split("\n````\n", 1)[0].encode() + b"\n"
        builder.check(raw, digest, group)
        path = f"P0-6373062f-{group}.patch"
        if raw != (runner.DOCS / path).read_bytes():
            raise ValueError(path)
        (dest / path).write_bytes(raw)
        print("diff incorporado", group, len(raw), digest, flush=True)
    name = "VALIDACAO-P0-ATUAL.md"
    (dest / name).write_bytes((runner.DOCS / name).read_bytes())


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if mode not in {"check", *runner.COMMANDS}:
        raise SystemExit("check | core | matrix | suite | probe | base")
    verify()
    with tempfile.TemporaryDirectory(dir=runner.ROOT / ".git") as tmp:
        extract(Path(tmp))
        # O reconstrutor aplica somente os diffs extraídos do anexo.
        builder.DOCS = Path(tmp)
        runner.REV = REV
        runner.main(mode)
    verify()
