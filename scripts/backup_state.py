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

Escopo (auditoria R2; bordas P5): backup de ESTADO, nunca snapshot
de codigo. Quando o state dir e/ou contem a raiz do repo, ficam
FORA do zip:
- diretorios de codigo/artefatos: docs, muse, scripts, tests, .github,
  agx (primeiro componente do caminho) e, em qualquer nivel, .git,
  __pycache__, .venv, venv, node_modules, caches, execucoes-falha-ci,
  backups, resultados;
- arquivos de codigo/config/doc soltos NA RAIZ: extensoes .py, .md,
  .toml, .yml, .yaml, .bat, .cmd, .ps1, .sh, .png; nomes exatos
  .gitignore, .dockerignore, Dockerfile, LICENSE; requirements*.txt.
Arquivos de ESTADO (.db, .json, .jsonl, .txt de credenciais/cookies,
gateway-*, sessions, ledger etc.) continuam entrando.
Trade-off da exclusao (P5.5, consciente): a comparacao de nomes e
casefold() — Docs/, TESTS/ e dockerfile NAO escapam num FS
case-insensitive. Em troca: (a) codigo ANINHADO entra (sub/server.py
fica: so a raiz e as entradas nomeadas sao excluidas, subdiretorio
generico e tratado como estado); (b) estado legitimo com cara de
codigo NA RAIZ sai (notas .md, config .toml, requirements*.txt na
raiz nao viajam — mova para subdiretorio ou use --extra-file);
(c) um arquivo de estado chamado docs/tests na raiz tambem sai.

Snapshot consistente (A3, auditoria 21/12; R2): cada arquivo e lido
UMA vez — os bytes lidos sao EXATAMENTE os que entram no zip e no
manifest (antes: leitura para checksum + SEGUNDA leitura para o zip;
atualizacao entre elas produzia manifest de uma versao e conteudo de
outra, com ok=true publicado). responses_store.db E os overrides
externos que sejam SQLite (MUSE_RESPONSES_DB/--extra-file, detectados
pelo header de 16 bytes) viajam pelo MESMO pipeline: backup API do
SQLite (ponto-no-tempo consistente com escrita WAL concorrente;
sidecars -wal/-shm nao viajam junto porque o snapshot e auto-contido).
Extras nao-SQLite (cookies etc.) sao copiados como bytes vivos. Antes
de publicar, as linhas de cada tabela de usuario de cada snapshot
SQLite sao contadas nos bytes ARQUIVADOS e gravadas no manifest
(sqlite_linhas; tabelas > 200000 viram null e entram em
row_counts_omitidas). O manifest tambem registra em externos a origem
e o papel de cada override (nunca o conteudo). Antes de publicar
sucesso, o zip temporario e reverificado byte a byte contra o proprio
manifest; falha aborta sem renomear nada.

Avisos (P5.1/P5.2): MUSE_RESPONSES_DB apontando arquivo inexistente
ou viajando em modo raw (nao-SQLite, 0 bytes ou corrompido) NAO falha
o backup — o operador pode ter movido de proposito — mas NUNCA sai
ok silencioso: o JSON de saida (e o manifest) traz "avisos" com o
papel e o nome. Externo em raw leva os sidecars -wal/-shm junto como
evidencia (P5.3), igual ao interno em raw. Colisao so de caixa com
arquivo ja incluido (interno Outro.db x externo outro.db, FS
case-insensitive) RECUSA o externo com aviso, em vez de gerar zip que
colide na restauracao.

Restauracao: verifica TODOS os checksums do manifest antes de extrair
um byte; extrai para diretorio TEMPORARIO irmao do destino, roda
PRAGMA quick_check nos dbs SQLite snapshotados quando presentes,
reconta as linhas e recusa divergencia contra sqlite_linhas
(continuidade de registros: "<arquivo>.<tabela>") e valida JSON do
ledger/sessions; so apos TODAS as validacoes move os arquivos para o
destino (P5.7: recusa nao deixa destino sujo nem bloqueia o retry;
com --force, arquivos preexistentes nao sao tocados numa recusa).
Recusa destino nao-vazio sem --force. A saida lista "externos"
(arquivo/origem/papel) com instrucao de reapontamento (P5.4): o
externo restaura em <into>/<arquivo>, NAO volta sozinho para a origem
— reapointe MUSE_RESPONSES_DB/--extra-file ou copie; a flag
--restaurar-externos-na-origem (OFF por default) faz essa copia de
volta para a origem registrada, sobrescrevendo o que estiver la.
Nao inicie um servico restaurado apontando aos cookies/ledger ATIVOS
do servico principal: use --into em diretorio NOVO.

--verify (P5.6, decisao consciente): valida SO manifest + checksum/
tamanho de cada arquivo — e a checagem barata de integridade do zip
contra o proprio manifest. NAO roda quick_check nem reconta
sqlite_linhas: isso e papel do --restore, que tem o destino para
validar. Cegueira conhecida e aceita: manifest adulterado em
sqlite_linhas passa no --verify (e recusado no restore), e tabela
acima de 200000 linhas e null nos dois lados (null == null passa
mesmo com variacao grande acima do limiar). A saida declara
"verificacao": "checksum_apenas" para ninguem confundir com restore.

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
  python scripts\backup_state.py --verify ARQUIVO.zip  (so checksum)
  python scripts\backup_state.py --restore ARQUIVO.zip --into D [--force]
      [--restaurar-externos-na-origem]

Exit code: 0 ok / 1 falha. Saida em JSON de uma linha; nomes de arquivo
aparecem, CONTEUDO de arquivo nunca.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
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
# DIRETORIOS_FORA vale em QUALQUER nivel; ENTRADAS_FORA_RAIZ vale pelo
# primeiro componente do caminho relativo (docs, muse, scripts, tests,
# .github, agx). Soltos na raiz, apenas codigo/config/doc saem (ver
# SUFIXOS_CODIGO_RAIZ/NOMES_CODIGO_RAIZ/_e_codigo_raiz): estado (.db,
# .json, .jsonl, .txt de credenciais/cookies, gateway-*, etc.) entra.
DIRETORIOS_FORA = frozenset((
    ".git", "__pycache__", ".venv", "venv", "node_modules",
    ".mypy_cache", ".ruff_cache", ".pytest_cache",
    "execucoes-falha-ci", "backups", "resultados",
))
ENTRADAS_FORA_RAIZ = frozenset((
    "docs", "muse", "scripts", "tests", ".github", "agx",
))
SUFIXOS_CODIGO_RAIZ = frozenset((
    ".py", ".md", ".toml", ".yml", ".yaml", ".bat", ".cmd",
    ".ps1", ".sh", ".png",
))
# P5.5: conjuntos comparados com casefold() — nomes aqui ja em caixa
# baixa (dockerfile/license casam Dockerfile/LICENSE e vice-versa).
NOMES_CODIGO_RAIZ = frozenset((
    ".gitignore", ".dockerignore", "dockerfile", "license",
))

# Header de 16 bytes que identifica um banco SQLite (independente do
# nome/extensao do arquivo externo).
SQLITE_HEADER = b"SQLite format 3\x00"
# Limiar de contagem de linhas por tabela no manifest: tabelas acima
# disso viram null em sqlite_linhas + entrada em row_counts_omitidas
# para nao pagar COUNT O(n) gigante a cada backup/restore.
LIMIAR_CONTAGEM_LINHAS = 200000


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


def _extras_com_papel(extras: list[Path] | None) -> list[tuple[Path, str]]:
    """Pares (caminho, papel) na ordem historica: --extra-file primeiro,
    MUSE_RESPONSES_DB depois. O papel vai para o manifest (externos)."""
    itens: list[tuple[Path, str]] = [(Path(p), "extra_file")
                                     for p in (extras or [])]
    itens.extend((p, "MUSE_RESPONSES_DB") for p in _arquivos_extra())
    return itens


def _e_codigo_raiz(rel: str) -> bool:
    """Arquivo solto na raiz do state dir que e codigo/config/doc do
    repo (nunca estado). Estado na raiz (.db/.json/.jsonl/.txt de
    credenciais/cookies/gateway-*) retorna False e entra no zip.

    P5.5: comparacao casefold() (dockerfile, REQUIREMENTS.TXT,
    README.MD saem igual as grafias canonicas). Trade-off: so a RAIZ
    e filtrada — codigo aninhado (sub/server.py) retorna False e
    entra, e estado legitimo .md/.toml/requirements*.txt na raiz sai
    (documentado no docstring do modulo)."""
    if "/" in rel:
        return False
    nome = rel.casefold()
    if nome in NOMES_CODIGO_RAIZ:
        return True
    if nome.startswith("requirements") and nome.endswith(".txt"):
        return True
    return Path(nome).suffix in SUFIXOS_CODIGO_RAIZ


def _eh_sqlite(p: Path, tentativas: int = 8) -> bool:
    """Detecta banco SQLite pelo header de 16 bytes (nao pelo nome).
    Retry curto em OSError transitorio do Windows (arquivo vivo)."""
    ultimo: OSError | None = None
    for i in range(tentativas):
        try:
            with p.open("rb") as f:
                return f.read(len(SQLITE_HEADER)) == SQLITE_HEADER
        except OSError as e:
            ultimo = e
            time.sleep(0.025 * (i + 1))
    assert ultimo is not None
    raise ValueError(f"ilegivel: {p.name}: {ultimo}") from None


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


def _contar_linhas_conexao(
        con: sqlite3.Connection,
        limiar: int = LIMIAR_CONTAGEM_LINHAS,
) -> tuple[dict[str, int | None], list[str]]:
    """Conta linhas de cada tabela de usuario (sqlite_* fora). Tabela
    com contagem > limiar nao e contada inteira: registra None e o nome
    em omitidas (COUNT com LIMIT limiar+1 = O(limiar), nao O(n))."""
    nomes = [str(r[0]) for r in con.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name")]
    contagens: dict[str, int | None] = {}
    omitidas: list[str] = []
    for nome in nomes:
        ident = '"' + nome.replace('"', '""') + '"'
        n = int(con.execute(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM {ident} "
            f"LIMIT {int(limiar) + 1})").fetchone()[0])
        if n > limiar:
            contagens[nome] = None
            omitidas.append(nome)
        else:
            contagens[nome] = n
    return contagens, omitidas


def _contar_linhas_db_path(
        path: Path,
        limiar: int = LIMIAR_CONTAGEM_LINHAS,
) -> tuple[dict[str, int | None], list[str]]:
    con = sqlite3.connect(str(path))
    try:
        return _contar_linhas_conexao(con, limiar)
    finally:
        con.close()


def _contar_linhas_db_bytes(
        data: bytes,
        limiar: int = LIMIAR_CONTAGEM_LINHAS,
) -> tuple[dict[str, int | None], list[str]]:
    """Abre os BYTES ARQUIVADOS como db temporario e conta as tabelas.
    Contar o snapshot arquivado (nao a fonte viva) garante que o
    manifest descreve exatamente o que vai para o zip."""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        Path(tmp).write_bytes(data)
        return _contar_linhas_db_path(Path(tmp), limiar)
    finally:
        for sufixo in ("", "-wal", "-shm"):
            try:
                os.unlink(tmp + sufixo)
            except OSError:
                pass


_AUSENTE = object()


def _comparar_linhas_sqlite(
        manifest: dict,
        into: Path,
        limiar: int = LIMIAR_CONTAGEM_LINHAS,
) -> list[str]:
    """Reconta as tabelas dos dbs restaurados e compara com
    manifest["sqlite_linhas"]. Divergencia (tabela ausente, extra ou
    contagem diferente) vira erro de continuidade por arquivo.tabela.
    Backups antigos sem sqlite_linhas passam sem comparacao."""
    esperado_arquivos = manifest.get("sqlite_linhas") or {}
    erros: list[str] = []
    for rel in sorted(esperado_arquivos):
        esperado = esperado_arquivos.get(rel) or {}
        p = into / rel
        if not p.is_file():
            for tabela in sorted(esperado):
                erros.append(
                    f"continuidade de registros divergiu: {rel}.{tabela}")
            continue
        try:
            atual, _omit = _contar_linhas_db_path(p, limiar)
        except sqlite3.Error as e:
            erros.append(f"continuidade de registros divergiu: {rel} "
                         f"({type(e).__name__})")
            continue
        for tabela in sorted(set(esperado) | set(atual)):
            if esperado.get(tabela, _AUSENTE) != atual.get(tabela, _AUSENTE):
                erros.append(
                    f"continuidade de registros divergiu: {rel}.{tabela}")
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
        # em qualquer nivel + ENTRADAS_FORA_RAIZ pelo primeiro
        # componente + codigo solto na raiz) e bytecode
        partes = rel.split("/")
        # P5.5: casefold em toda comparacao de nome (Docs/, TESTS/,
        # Backups/ nao escapam num FS case-insensitive)
        if any(parto.casefold() in DIRETORIOS_FORA
               for parto in partes[:-1]) \
                or partes[0].casefold() in ENTRADAS_FORA_RAIZ \
                or rel.casefold().endswith(".pyc") \
                or _e_codigo_raiz(rel):
            continue
        arquivos.append((p, rel))
    # dbs primeiro: o modo do snapshot decide o destino dos sidecars
    for p, rel in arquivos:
        if p.suffix.casefold() != ".db":
            continue
        data, modo = _snapshot_db(p)
        modos[rel] = modo
        bytes_no_zip[rel] = data
        ja_incluidos.add(p.resolve())
    for p, rel in arquivos:
        if p.suffix.casefold() == ".db":
            continue
        # snapshot auto-contido (backup API): o -wal/-shm do db VIVO
        # nem e LIDO — seria de outra versao dos dados e no Windows o
        # outro processo pode negar a leitura do arquivo mapeado.
        # Interno em modo raw: sidecars entram como evidencia (P5.3).
        if rel.casefold().endswith(("-wal", "-shm")) \
                and modos.get(rel[:-4]) == "sqlite_backup_api":
            continue
        bytes_no_zip[rel] = _ler_bytes_vivo(p)
        ja_incluidos.add(p.resolve())
    # overrides fora do state dir (MUSE_RESPONSES_DB / --extra-file):
    # MESMO pipeline SQLite dos internos — header de 16 bytes decide;
    # SQLite passa por backup API (WAL incluido), nao-SQLite por copia
    # viva de bytes. Origem/papel ficam no manifest (nunca conteudo).
    externos: list[dict] = []
    avisos: list[str] = []
    vistos_extras: set[Path] = set()
    for extra, papel in _extras_com_papel(extras):
        if not extra.is_file():
            # P5.1: configuracao explicita de servico apontando para o
            # vazio nunca e sucesso silencioso (mas tambem nao falha:
            # o operador pode ter movido o db de proposito)
            if papel == "MUSE_RESPONSES_DB":
                avisos.append(
                    f"MUSE_RESPONSES_DB inexistente: {extra.name}")
            continue
        try:
            resolvido = extra.resolve()
        except OSError:
            resolvido = extra.absolute()
        if resolvido in ja_incluidos or resolvido in vistos_extras:
            continue  # ja dentro do state dir / duplicado
        vistos_extras.add(resolvido)
        rel = extra.name
        while rel in bytes_no_zip:
            rel = "externo/" + rel
        # colisao SO de caixa (interno Outro.db x externo outro.db):
        # num FS case-insensitive os dois viram o mesmo arquivo na
        # restauracao — recusar o externo com aviso, nao arquivar
        # ambiguo nem sobrescrever o interno em silencio
        colide = next((n for n in bytes_no_zip
                       if n != rel and n.casefold() == rel.casefold()),
                      None)
        if colide is not None:
            avisos.append(
                f"externo recusado por colisao de caixa: {rel} "
                f"(papel {papel}) colide com {colide} ja incluido")
            continue
        if _eh_sqlite(extra):
            data, modo = _snapshot_db(extra)
            modos[rel] = modo
            bytes_no_zip[rel] = data
        else:
            modo = "raw"
            bytes_no_zip[rel] = _ler_bytes_vivo(extra)
        if modo == "raw":
            # P5.2: db esperado mas bytes nao-SQLite/0 bytes/corrompido
            # viajando raw e destaque, nao ok mudo
            if papel == "MUSE_RESPONSES_DB":
                avisos.append(
                    f"MUSE_RESPONSES_DB em modo raw "
                    f"(nao-SQLite ou ilegivel): {rel}")
            # P5.3: sidecars do externo raw viajam como evidencia,
            # igual aos internos raw (antes: removidos/nunca lidos)
            for suf in ("-wal", "-shm"):
                side_src = Path(str(extra) + suf)
                if not side_src.is_file():
                    continue
                side = rel + suf
                if any(n.casefold() == side.casefold()
                       for n in bytes_no_zip):
                    avisos.append(
                        f"sidecar externo nao incluido por colisao "
                        f"de nome: {side}")
                    continue
                bytes_no_zip[side] = _ler_bytes_vivo(side_src)
        ja_incluidos.add(resolvido)
        externos.append({"arquivo": rel,
                         "origem": str(resolvido),
                         "papel": papel,
                         "modo": modo})
    # sidecars -wal/-shm de INTERNO em modo backup_api que ja tenham
    # sido lidos saem (snapshot auto-contido; sidecar do db VIVO seria
    # de outra versao). Interno raw mantem os seus (evidencia) e
    # externo raw teve os seus ADICIONADOS acima (P5.3); externo
    # backup_api nunca teve sidecar lido. modos cobre internos e
    # externos SQLite — o filtro abaixo so remove o que esta no zip.
    excluidos: list[str] = []
    for rel, modo in list(modos.items()):
        if modo != "sqlite_backup_api":
            continue
        for suf in ("-wal", "-shm"):
            side = rel + suf
            if side in bytes_no_zip:
                bytes_no_zip.pop(side, None)
                excluidos.append(side)
    # continuidade por registros: conta as tabelas dos bytes JA
    # ARQUIVADOS de cada snapshot SQLite, antes de publicar o zip
    sqlite_linhas: dict[str, dict[str, int | None]] = {}
    omitidas: list[str] = []
    for rel, modo in sorted(modos.items()):
        if modo != "sqlite_backup_api":
            continue
        data = bytes_no_zip.get(rel)
        if data is None:
            continue
        try:
            contagens, omit = _contar_linhas_db_bytes(data)
        except (sqlite3.Error, OSError, ValueError) as e:
            raise ValueError(
                f"contagem de linhas falhou no snapshot {rel}: "
                f"{type(e).__name__}") from None
        sqlite_linhas[rel] = contagens
        for tabela in omit:
            omitidas.append(f"{rel}.{tabela}")
    manifest = {"created_at": _dt.datetime.now()
                .astimezone().isoformat(timespec="seconds"),
                "label": label, "generator": "backup_state.py",
                "files": {rel: {"sha256": _sha256_bytes(data),
                                "size": len(data)}
                          for rel, data in bytes_no_zip.items()},
                "sqlite_snapshot": modos,
                "sqlite_linhas": sqlite_linhas,
                "row_counts_omitidas": sorted(omitidas),
                "externos": externos,
                "avisos": avisos,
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
                      "externos": externos or None,
                      "avisos": avisos,
                      "label": label}))
    return 0


def cmd_restore(zpath: Path, into: Path, force: bool,
                restaurar_externos_na_origem: bool = False) -> int:
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1
    into_existia = into.is_dir()
    into.mkdir(parents=True, exist_ok=True)
    ja_tem = [p for p in into.iterdir()]
    if ja_tem and not force:
        print(json.dumps({"ok": False,
                          "erro": "destino nao vazio (use --force ou "
                                  "diretorio novo — nunca apontar ao "
                                  "estado ativo do servico)"}))
        return 1
    arquivos = manifest.get("files") or {}
    # P5.7: extrai e valida num staging temporario IRMAO do destino;
    # so move para o destino apos TODAS as validacoes. Recusa
    # (quick_check/linhas/JSON) nao deixa arquivo no destino, nao
    # bloqueia o retry sem --force e, com --force, nao toca nos
    # preexistentes. Daqui em diante `into` e o staging.
    destino_final = into
    staging = Path(tempfile.mkdtemp(prefix=".restore-staging-",
                                     dir=str(into.parent)))
    into = staging

    def _recusa(erro: str) -> int:
        shutil.rmtree(staging, ignore_errors=True)
        if not into_existia:
            try:
                destino_final.rmdir()  # so remove se vazio
            except OSError:
                pass
        print(json.dumps({"ok": False, "erro": erro}))
        return 1

    with zipfile.ZipFile(zpath) as zf:
        for nome in arquivos:
            destino = into / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(zf.read(nome))
    db = into / "responses_store.db"
    sqlite_status = _quick_check_sqlite(db)
    if sqlite_status is not None and sqlite_status != "ok":
        return _recusa(f"sqlite quick_check: {sqlite_status}")
    # dbs SQLite restaurados fora do nome canonico (externos etc.)
    for rel, modo in sorted((manifest.get("sqlite_snapshot") or {}).items()):
        if rel == "responses_store.db" or modo != "sqlite_backup_api":
            continue
        status = _quick_check_sqlite(into / rel)
        if status is not None and status != "ok":
            return _recusa(f"sqlite quick_check: {rel}: {status}")
    # continuidade por registros: reconta e compara com o manifest
    erros_linhas = _comparar_linhas_sqlite(manifest, into)
    if erros_linhas:
        return _recusa(erros_linhas[0])
    erros_json = _validar_json_estado(into)
    if erros_json:
        return _recusa("estado restaurado invalido: "
                       + "; ".join(erros_json))
    esperado = {nome: (into / nome).is_file() for nome in ESTADO_ESPERADO}
    # validado: move do staging para o destino (os.replace sobrescreve
    # homonimos no --force; demais preexistentes ficam)
    for nome in arquivos:
        destino = destino_final / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.replace(into / nome, destino)
    shutil.rmtree(staging, ignore_errors=True)
    # P5.4: externos restauram em <destino>/<arquivo>, nao na origem —
    # a saida lista arquivo/origem/papel e diz o reapontamento
    externos = manifest.get("externos") or []
    restaurados_na_origem: list[str] = []
    if restaurar_externos_na_origem:
        for ext in externos:
            arquivo = str(ext.get("arquivo") or "")
            origem = Path(str(ext.get("origem") or ""))
            fonte = destino_final / arquivo
            # arquivo do manifest tem de estar dentro do destino
            if not arquivo or not fonte.is_file() \
                    or destino_final.resolve() \
                    not in fonte.resolve().parents:
                continue
            origem.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(fonte, origem)
            restaurados_na_origem.append(arquivo)
            # sidecars raw acompanham o externo de volta (evidencia)
            for suf in ("-wal", "-shm"):
                side = destino_final / (arquivo + suf)
                if side.is_file():
                    shutil.copyfile(side, Path(str(origem) + suf))
    instrucao = None
    if externos and not restaurar_externos_na_origem:
        instrucao = ("externos restaurados dentro do destino; "
                     "reapontar MUSE_RESPONSES_DB/--extra-file para "
                     "<destino>/<arquivo> ou copiar para a origem "
                     "registrada (ou repetir com "
                     "--restaurar-externos-na-origem)")
    print(json.dumps({"ok": True, "destino": str(destino_final.name),
                      "arquivos": len(arquivos),
                      "sqlite": sqlite_status or "sem-db",
                      "esperados": esperado,
                      "externos": externos,
                      "instrucao_externos": instrucao,
                      "restaurados_na_origem":
                          restaurados_na_origem or None}))
    return 0


def cmd_verify(zpath: Path) -> int:
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1
    # P5.6: verify e SO checksum/tamanho contra o manifest — nao
    # roda quick_check nem reconta sqlite_linhas (papel do restore);
    # a saida declara isso para nao parecer validacao completa
    print(json.dumps({"ok": True,
                      "verificacao": "checksum_apenas",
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
    ap.add_argument("--verify", type=Path, default=None,
                    help="valida SO manifest+checksum/tamanho; NAO "
                         "roda quick_check nem reconta sqlite_linhas "
                         "(isso e papel do --restore; tabela >200000 "
                         "linhas e null nos dois lados)")
    ap.add_argument("--restore", type=Path, default=None)
    ap.add_argument("--into", type=Path, default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--restaurar-externos-na-origem",
                    action="store_true",
                    help="apos restaurar, copia os externos de volta "
                         "para a origem registrada no manifest "
                         "(sobrescreve; OFF por default)")
    args = ap.parse_args(argv)
    # P5.8: ilegivel/contagem (ValueError) e erro operacional com
    # JSON {ok: false, erro} e exit != 0, nunca traceback
    try:
        if args.restore is not None:
            if args.into is None:
                print(json.dumps({"ok": False,
                                  "erro": "--restore exige --into"}))
                return 1
            return cmd_restore(
                args.restore, args.into, args.force,
                restaurar_externos_na_origem=
                args.restaurar_externos_na_origem)
        if args.verify is not None:
            return cmd_verify(args.verify)
        return cmd_backup(args.state_dir or _estado_padrao(),
                          args.out or Path.cwd(), args.label,
                          args.extra_file)
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
