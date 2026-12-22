#!/usr/bin/env python
r"""Backup e restauracao VERIFICAVEIS do estado do muse-gateway (P10).

Backup: zip do diretorio de estado com manifest.json contendo
sha256/size por arquivo. Cookies/credenciais ENTRAM no zip de garantia
DE PROPOSITO: o arquivo nunca vai pro git (backups/ ignorado) e nunca
deve ser compartilhado.

Diretorio de estado (A2, auditoria 21/12): a MESMA resolucao do
servico (server._state_file) — MUSE_STATE_DIR, senao a RAIZ DO REPO
(ao lado do server.py). O default antigo %LOCALAPPDATA%\muse-gateway e
a pasta de LOGS do launcher, nao o estado do servico: um backup dali
saida so com logs/watchdog e fingia sucesso sem db, ledger, sessoes ou
credenciais. Overrides respeitados: MUSE_RESPONSES_DB (db fora do dir)
e --extra-file (cookies ou estado em caminho externo).

Snapshot consistente (A3, auditoria 21/12): cada arquivo e lido UMA
vez — os bytes lidos sao EXATAMENTE os que entram no zip e no
manifest (antes: leitura para checksum + SEGUNDA leitura para o zip;
atualizacao entre elas produzia manifest de uma versao e conteudo de
outra, com ok=true publicado). responses_store.db viaja pelo backup
API do SQLite (ponto-no-tempo consistente com escrita WAL concorrente;
sidecars -wal/-shm nao viajam junto porque o snapshot e
auto-contido). Antes de publicar sucesso, o zip temporario e
reverificado byte a byte contra o proprio manifest; falha aborta sem
renomear nada.

Restauracao: verifica TODOS os checksums do manifest antes de extrair
um byte; roda PRAGMA quick_check no responses_store.db quando presente
e valida JSON do ledger/sessions; recusa destino nao-vazio. Nao inicie
um servico restaurado apontando aos cookies/ledger ATIVOS do servico
principal: use --into em diretorio NOVO.

Limites explicitos (P10): memoria do processo (incl. o ledger de
evidencias da revisao, A5 — in-memory com LRU), conexoes WSS e validade
temporal dos cookies NAO sao recuperadas pelo ZIP — o que ele devolve
e ESTADO EM DISCO (db de respostas, ledger de tarefas, cookies, mapas).
"Retorno so
de codigo" = restaurar sem o diretorio de estado: estado recomeca
zerado e as sessoes reabrem on-demand.

Uso:
  python scripts\backup_state.py [--state-dir D] [--out D] [--label LBL]
      [--extra-file CAMINHO]...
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
import time
import zipfile
from pathlib import Path

MANIFEST = "manifest.json"

# A2: arquivos de estado que um backup do servico PRECISA conter (quando
# existem). A saida do backup/restore lista quem foi incluido — um zip
# so de logs nunca mais se parece com "estado do servico".
ESTADO_ESPERADO = (
    "responses_store.db",   # store de previous_response_id (P01)
    "gateway-tasks.json",   # ledger de tarefas (P05)
    "sessions.json",        # cache de sessoes por conversa (o ledger de
                            # evidencias da revisao e IN-MEMORY com LRU,
                            # fora deste arquivo — A5/P14)
    "gateway-api-key.txt",  # chave gerada do gateway
    "gateway-nodes.json",   # nodes registrados (presence)
)

# Diretorios que NAO sao estado (codigo/artefatos recuperaveis pelo git
# ou gerados por ferramenta): o state dir do servico pode SER a raiz do
# repo (sem MUSE_STATE_DIR), e arquivar .git/codigo inflaria o zip sem
# acrescentar recuperacao — backup de ESTADO, nao snapshot de codigo.
DIRETORIOS_FORA = frozenset((
    ".git", "__pycache__", ".venv", "venv", "node_modules",
    ".mypy_cache", ".ruff_cache", ".pytest_cache",
    "execucoes-falha-ci", "backups", "resultados",
))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _estado_padrao() -> Path:
    """MESMA resolucao do servico (server._state_file).

    MUSE_STATE_DIR vence; sem ele, o estado mora na RAIZ DO REPO (ao
    lado do server.py) — nao em %LOCALAPPDATA%, que e so a pasta de
    logs do launcher (A2). O script mora em scripts/, o repo e
    parent.parent, igual ao parent de server.py.
    """
    env = os.environ.get("MUSE_STATE_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent


def _arquivos_extra() -> list[Path]:
    """Overrides de caminho do servico que ficam FORA do state dir.

    MUSE_RESPONSES_DB (default_db_path do response_store) e o que o
    operador listar em --extra-file. Dedup por caminho resolvido: db
    dentro do state dir nao entra duas vezes.
    """
    extras: list[Path] = []
    env = (os.environ.get("MUSE_RESPONSES_DB") or "").strip()
    if env:
        extras.append(Path(env))
    return extras


def _ler_bytes_vivo(p: Path, tentativas: int = 8) -> bytes:
    """Leitura de arquivo VIVO com retry curto em PermissionError.

    No Windows, outro processo pode negar a leitura TRANSITORIAMENTE
    (sharing violation: db em WAL, -shm mapeado, log sendo escrito).
    Servico de backup: re-tentar e o comportamento correto, nao
    mascara — quem falha em todas as tentativas levanta o OSError
    original (ValueError no chamador), nunca ok fingido.
    """
    ultimo: OSError | None = None
    for i in range(tentativas):
        try:
            return p.read_bytes()
        except OSError as e:  # PermissionError incluido (e filha de OSError)
            ultimo = e
            time.sleep(0.025 * (i + 1))
    assert ultimo is not None
    raise ultimo


def _snapshot_db(db: Path) -> tuple[bytes, str]:
    """Bytes CONSISTENTES de um db SQLite vivo.

    Backup API (src.backup(dst)): ponto-no-tempo incluido o WAL —
    copia bruta de db+wal+shm separados NAO e atomico (A3). Corrompido
    demais para abrir: bytes brutos preservados como EVIDENCIA
    (modo "raw"), nunca mascarado como snapshot valido.
    """
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        src = sqlite3.connect(str(db), timeout=5)
        try:
            src.execute("PRAGMA busy_timeout=5000")
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return _ler_bytes_vivo(Path(tmp)), "sqlite_backup_api"
    except sqlite3.Error:
        # db corrompido/ilegivel: preserva os bytes brutos (e os
        # sidecars, la no chamador) em vez de falhar o backup inteiro
        try:
            return _ler_bytes_vivo(db), "raw"
        except OSError as e:
            raise ValueError(f"ilegivel: {db.name}: {e}") from None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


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
    """PRAGMA quick_check no db restaurado. None se nao ha db no
    backup."""
    if not db.is_file():
        return None
    con = sqlite3.connect(str(db))
    try:
        row = con.execute("PRAGMA quick_check").fetchone()
        return str(row[0]) if row else None
    finally:
        con.close()


def _validar_json_estado(into: Path) -> list[str]:
    """Ledger/sessions restaurados TEM de parsear (continuidade): um
    JSON corrompido no zip e falha da restauracao, nao ok=fingido."""
    erros: list[str] = []
    for nome in ("gateway-tasks.json", "sessions.json"):
        p = into / nome
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                erros.append(f"{nome}: raiz nao e objeto")
        except (ValueError, OSError) as e:
            erros.append(f"{nome}: {type(e).__name__}")
    return erros


def cmd_backup(state_dir: Path, out_dir: Path, label: str,
               extras: list[Path] | None = None) -> int:
    if not state_dir.is_dir():
        print(json.dumps({"ok": False,
                          "erro": f"diretorio de estado inexistente: "
                                  f"{state_dir.name}",
                          "estado": str(state_dir)}))
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    zpath = out_dir / f"muse-gateway-estado-{stamp}-{label or 'sem-label'}.zip"

    # ---- A3: snapshot em UMA leitura por arquivo ----
    # bytes_no_zip[nome] e o unico par (bytes, modo) de cada arquivo:
    # manifest e zip sao escritos dos MESMOS bytes; nenhum re-read.
    bytes_no_zip: dict[str, bytes] = {}
    modos: dict[str, str] = {}
    ja_incluidos: set[Path] = set()
    arquivos: list[tuple[Path, str]] = []
    for p in sorted(state_dir.rglob("*")):
        if not p.is_file():
            continue
        try:
            rel = p.relative_to(state_dir).as_posix()
        except ValueError:
            continue
        # fora do conceito de estado: codigo/artefatos (DIRETORIOS_FORA
        # em qualquer nivel) e bytecode
        if any(parto in DIRETORIOS_FORA for parto in rel.split("/")[:-1]) \
                or rel.endswith(".pyc"):
            continue
        arquivos.append((p, rel))
    # dbs primeiro: o modo do snapshot decide o destino dos sidecars
    for p, rel in arquivos:
        if p.suffix != ".db":
            continue
        data, modo = _snapshot_db(p)
        modos[rel] = modo
        bytes_no_zip[rel] = data
        ja_incluidos.add(p.resolve())
    for p, rel in arquivos:
        if p.suffix == ".db":
            continue
        # snapshot auto-contido (backup API): o -wal/-shm do db VIVO
        # nem e LIDO — seria de outra versao dos dados e no Windows o
        # outro processo pode negar a leitura do arquivo mapeado
        if rel.endswith(("-wal", "-shm")) \
                and modos.get(rel[:-4]) == "sqlite_backup_api":
            continue
        bytes_no_zip[rel] = _ler_bytes_vivo(p)
    # overrides fora do state dir (MUSE_RESPONSES_DB / --extra-file)
    for extra in list(extras or []) + _arquivos_extra():
        if not extra.is_file():
            continue
        if extra.resolve() in ja_incluidos:
            continue  # ja dentro do state dir
        rel = extra.name
        if rel in bytes_no_zip:
            rel = "externo/" + rel
        bytes_no_zip[rel] = extra.read_bytes()
        ja_incluidos.add(extra.resolve())
    # sidecars -wal/-shm de db em modo raw viajam juntos (mesma
    # evidencia); em modo backup_api o snapshot e auto-contido e os
    # sidecars do db VIVO seriam de outra versao — ficam de fora
    excluidos: list[str] = []
    for rel, modo in list(modos.items()):
        if modo != "sqlite_backup_api":
            continue
        for suf in ("-wal", "-shm"):
            side = rel + suf
            if side in bytes_no_zip:
                bytes_no_zip.pop(side, None)
                excluidos.append(side)
    manifest = {"created_at": _dt.datetime.now()
                .astimezone().isoformat(timespec="seconds"),
                "label": label, "generator": "backup_state.py",
                "files": {rel: {"sha256": _sha256_bytes(data),
                                "size": len(data)}
                          for rel, data in bytes_no_zip.items()},
                "sqlite_snapshot": modos,
                "sidecars_excluidos": sorted(excluidos)}
    esperado = {nome: nome in bytes_no_zip for nome in ESTADO_ESPERADO}
    # grava no temp do OUT e re-verifica ANTES de publicar: zip parcial
    # ou inconsistente nunca ganha o nome final nem ok=true (A3)
    fd, tmp = tempfile.mkstemp(suffix=".zip", dir=str(out_dir))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, data in bytes_no_zip.items():
                zf.writestr(rel, data)
            zf.writestr(MANIFEST, json.dumps(manifest, indent=1,
                                             sort_keys=True))
        _verificar_zip(Path(tmp))  # bytes arquivados == manifest
        os.replace(tmp, zpath)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(json.dumps({"ok": True, "zip": zpath.name,
                      "arquivos": len(bytes_no_zip),
                      "bytes": sum(len(d) for d in bytes_no_zip.values()),
                      "estado": str(state_dir),
                      "esperados": esperado,
                      "sqlite": modos or None,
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
    erros_json = _validar_json_estado(into)
    if erros_json:
        print(json.dumps({"ok": False, "erro": "estado restaurado "
                                               "invalido: " + "; ".join(erros_json)}))
        return 1
    esperado = {nome: (into / nome).is_file() for nome in ESTADO_ESPERADO}
    print(json.dumps({"ok": True, "destino": str(into.name),
                      "arquivos": len(arquivos),
                      "sqlite": sqlite_status or "sem-db",
                      "esperados": esperado}))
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
    ap.add_argument("--extra-file", type=Path, action="append", default=None,
                    help="arquivo de estado FORA do state dir (ex.: "
                         "cookies em outro caminho); repetivel")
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
                      args.out or Path.cwd(), args.label,
                      args.extra_file)


if __name__ == "__main__":
    sys.exit(main())
