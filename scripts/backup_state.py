#!/usr/bin/env python
r"""Backup e restauracao VERIFICAVEIS do estado do muse-gateway (P10).

Backup: zip do diretorio de estado (MUSE_STATE_DIR ou
%LOCALAPPDATA%\muse-gateway) com manifest.json contendo sha256/size por
arquivo. Cookies/credenciais ENTRAM no zip de garantia DE PROPOSITO:
o arquivo nunca vai pro git (backups/ ignorado) e nunca deve ser
compartilhado.

Restauracao: verifica TODOS os checksums do manifest antes de extrair
um byte; roda PRAGMA quick_check no responses_store.db quando presente
(os sidecars -wal/-shm viajam no MESMO zip — nao reidratar WAL de outra
versao). Nao inicie um servico restaurado apontando aos cookies/ledger
ATIVOS do servico principal: use --into em diretorio NOVO.

Limites explicitos (P10): memoria do processo, conexoes WSS e validade
temporal dos cookies NAO sao recuperadas pelo ZIP — o que ele devolve
e ESTADO EM DISCO (db de respostas, ledger de tarefas, cookies, mapas).
"Retorno so de codigo" = restaurar sem o diretorio de estado: estado
recomeca zerado e as sessoes reabrem on-demand.

Uso:
  python scripts\backup_state.py [--state-dir D] [--out D] [--label LBL]
  python scripts\backup_state.py --verify ARQUIVO.zip
  python scripts\backup_state.py --restore ARQUIVO.zip --into D [--force]

Exit code: 0 ok / 1 falha. Saida em JSON de uma linha; nomes de arquivo
aparecem, CONTEUDO de arquivo nunca.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

MANIFEST = "manifest.json"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _estado_padrao() -> Path:
    env = os.environ.get("MUSE_STATE_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "muse-gateway"
    return Path.home() / ".local" / "share" / "muse-gateway"


def _verificar_zip(zpath: Path) -> dict:
    """Checksums do manifest contra os bytes do zip. Levanta ValueError
    com nome do arquivo divergente (conteudo nunca impresso)."""
    with zipfile.ZipFile(zpath) as zf:
        try:
            manifest = json.loads(zf.read(MANIFEST).decode("utf-8"))
        except KeyError:
            raise ValueError("manifest.json ausente no backup") from None
        arquivos = manifest.get("files") or {}
        nomes_zip = {n for n in zf.namelist() if n != MANIFEST}
        faltando = sorted(set(arquivos) - nomes_zip)
        if faltando:
            raise ValueError(f"arquivos ausentes no zip: {faltando[:3]}")
        for nome, meta in sorted(arquivos.items()):
            data = zf.read(nome)
            if _sha256_bytes(data) != meta.get("sha256"):
                raise ValueError(f"checksum divergiu: {nome}")
            if len(data) != meta.get("size"):
                raise ValueError(f"tamanho divergiu: {nome}")
    return manifest


def _quick_check_sqlite(db: Path) -> str | None:
    """PRAGMA quick_check no db restaurado (replay de WAL incluido — os
    sidecars viajaram juntos). None se nao ha db no backup."""
    if not db.is_file():
        return None
    con = sqlite3.connect(str(db))
    try:
        row = con.execute("PRAGMA quick_check").fetchone()
        return str(row[0]) if row else None
    finally:
        con.close()


def cmd_backup(state_dir: Path, out_dir: Path, label: str) -> int:
    if not state_dir.is_dir():
        print(json.dumps({"ok": False,
                          "erro": f"diretorio de estado inexistente: "
                                  f"{state_dir.name}"}))
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    zpath = out_dir / f"muse-gateway-estado-{stamp}-{label or 'sem-label'}.zip"
    arquivos: dict[str, dict] = {}
    for p in sorted(state_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(state_dir).as_posix()
        data = p.read_bytes()
        arquivos[rel] = {"sha256": _sha256_bytes(data), "size": len(data)}
    manifest = {"created_at": _dt.datetime.now()
                .astimezone().isoformat(timespec="seconds"),
                "label": label, "generator": "backup_state.py",
                "files": arquivos}
    # snapshot consistente de arquivos mutaveis: grava no temp do OUT e
    # renomeia (zip parcial nunca fica com o nome final)
    fd, tmp = tempfile.mkstemp(suffix=".zip", dir=str(out_dir))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, meta in arquivos.items():
                zf.writestr(rel, (state_dir / rel).read_bytes())
            zf.writestr(MANIFEST, json.dumps(manifest, indent=1,
                                             sort_keys=True))
        os.replace(tmp, zpath)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(json.dumps({"ok": True, "zip": zpath.name,
                      "arquivos": len(arquivos),
                      "bytes": sum(m["size"] for m in arquivos.values()),
                      "label": label}))
    return 0


def cmd_restore(zpath: Path, into: Path, force: bool) -> int:
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1
    into.mkdir(parents=True, exist_ok=True)
    ja_tem = [p for p in into.iterdir()]
    if ja_tem and not force:
        print(json.dumps({"ok": False,
                          "erro": "destino nao vazio (use --force ou "
                                  "diretorio novo — nunca apontar ao "
                                  "estado ativo do servico)"}))
        return 1
    arquivos = manifest.get("files") or {}
    with zipfile.ZipFile(zpath) as zf:
        for nome in arquivos:
            destino = into / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(zf.read(nome))
    db = into / "responses_store.db"
    sqlite_status = _quick_check_sqlite(db)
    if sqlite_status is not None and sqlite_status != "ok":
        print(json.dumps({"ok": False, "erro": f"sqlite quick_check: "
                                               f"{sqlite_status}"}))
        return 1
    print(json.dumps({"ok": True, "destino": str(into.name),
                      "arquivos": len(arquivos),
                      "sqlite": sqlite_status or "sem-db"}))
    return 0


def cmd_verify(zpath: Path) -> int:
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1
    print(json.dumps({"ok": True,
                      "arquivos": len(manifest.get("files") or {}),
                      "label": manifest.get("label"),
                      "created_at": manifest.get("created_at")}))
    return 0


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--verify", type=Path, default=None)
    ap.add_argument("--restore", type=Path, default=None)
    ap.add_argument("--into", type=Path, default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if args.restore is not None:
        if args.into is None:
            print(json.dumps({"ok": False,
                              "erro": "--restore exige --into"}))
            return 1
        return cmd_restore(args.restore, args.into, args.force)
    if args.verify is not None:
        return cmd_verify(args.verify)
    return cmd_backup(args.state_dir or _estado_padrao(),
                      args.out or Path.cwd(), args.label)


if __name__ == "__main__":
    sys.exit(main())
