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
credenciais. Overrides respeitados: MUSE_RESPONSES_DB (db fora do dir),
--extra-file (fonte externa generica, ex.: cookies) e --extra-db
(externo declarado como banco SQLite pelo operador).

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
manifest; falha aborta sem publicar o nome final. Colisao de nome
(mesmo segundo e mesma label): o ZIP verificado e publicado por
hardlink exclusivo (os.link) com sufixo deterministico -1, -2, ...
quando o nome base ja existe; dois backups no mesmo segundo/label
nunca se sobrescrevem, inclusive entre processos concorrentes. Requer
sistema de arquivos com hardlink no diretorio de saida (NTFS/POSIX);
sem suporte o backup falha alto em vez de substituir. Queda abrupta
(energia/kill) entre syscalls nao e simulada: um temporario pode ficar
orfao, mas o nome final so aponta para ZIP completo e reverificado.

Avisos e papéis (A07): MUSE_RESPONSES_DB/--extra-db inexistente ou em
modo raw (nao-SQLite, 0 bytes ou corrompido) NAO falha o backup — o
operador pode ter movido/mantido evidencia — mas NUNCA sai ok silencioso:
o JSON de saida, o manifest e as saidas de --verify/--restore trazem os
avisos do backup (`avisos_backup`, separados de `avisos_operacao` da
operacao atual). --extra-file inexistente gera aviso proprio; --extra-file
legitimo nao-SQLite (cookie etc.) e copia raw normal, SEM aviso falso de
banco. O papel vem da configuracao: MUSE_RESPONSES_DB/--extra-db = banco,
--extra-file = generico. Deduplicacao e por caminho resolvido (casefold
no Windows): os bytes entram UMA vez no zip, mas a associacao papel ->
membro e preservada em `externos` mesmo quando o arquivo ja estava no
state dir (sem copia `externo/`). Externo em raw leva os sidecars -wal/
-shm junto como evidencia (P5.3), igual ao interno em raw. Sidecar raw
omitido por colisao de nome fica em `avisos` e em `sidecars_colididos`
(manifest e saida). Colisao so de caixa com arquivo ja incluido (interno
Outro.db x externo outro.db) RECUSA o externo com aviso, em vez de gerar
zip ambiguo.

Restauracao (A01/A02/A03): caminhos de membros seguem formato canonico
portatil (relativos POSIX, sem `..`/`.`/vazio, sem barra invertida,
absolutos, drive/UNC, `:`, caracteres invalidos/controle, nomes reservados
Windows inclusive CON.txt/COM1/COM¹, componentes com ponto ou espaco
final, nem alias de manifest.json). Unicode e permitido, mas nomes
equivalentes no Windows sao proibidos em qualquer plataforma (comparacao
casefold de membros e prefixos ancestrais, colisoes arquivo/diretorio,
membros duplicados, entradas symlink no ZIP e membros extras sem registro
no manifest sao recusados ANTES de extrair). Referencias de
sqlite_snapshot/sqlite_linhas/externos[].arquivo tem de apontar a membros
do inventario. Dados sao validados no schema antes do uso; JSON, ZIP,
SQLite e filesystem esperados viram recusa estruturada (exit 1, sem
traceback). A extracao ocorre em staging temporario privado irmao do
destino, com limpeza sempre tentada em finally e falhas explicitadas
em erro_limpeza; recusa de validacao nao cria destino nem toca sentinelas.
Validacoes SQLite usam conexao read-only (URI ?mode=ro)
e recusam arquivo canonico vazio/corrompido, quick_check != ok, linhas
divergentes de sqlite_linhas e JSON invalido de ledger/sessions; arquivo
raw nao declarado banco permanece evidencia restauravel. Publicacao em
destino NOVO e rename atomico sem substituir do diretorio validado no
mesmo volume (Windows: os.rename; Linux: renameat2/RENAME_NOREPLACE;
macOS: renamex_np/RENAME_EXCL; sem primitiva exclusiva, falha fechada,
nunca fallback POSIX que possa substituir diretorio vazio alheio).
Antes do rename, identidade do staging e intencao sao registradas no
journal para que interrupcao apos o syscall reverta somente a arvore
conhecida (colisao/incerteza preserva recuperacao e declara parcial).
A identidade do journal e validada antes e depois de cada escrita nele
e a intencao e criada exclusivamente, sem sobrescrever arquivo alheio;
journal substituido aborta antes do rename. Interrupcao capturavel na
inspecao/verificacao do rollback declara parcial e preserva os residuos.
Destino EXISTENTE com --force usa diario de rollback arquivo a arquivo e
informa `modo_publicacao`/estado; falha nunca produz ok=true. Sidecars
-wal/-shm preexistentes no destino para banco SQLite snapshotado sao
recusados (nao herdar WAL/SHM antigo); isso e check-then-use, sem lock
global, e nao promete protecao contra troca concorrente de links por
outro processo. Symlinks/junctions/reparse points preexistentes no
destino sao recusados; a fronteira e verificada por resolucao real, nao
prefixo textual. Um arquivo nao-SQLite sem papel de banco continua
restauravel.

Destino externo (A03): restore padrao escreve SOMENTE dentro de --into e
lista `externos`/`externos_no_destino` com instrucao de reapontamento
(MUSE_RESPONSES_DB/--extra-file/--extra-db). `externos[].origem` do
manifest e metadado historico, NUNCA autorizacao de escrita. A flag
antiga `--restaurar-externos-na-origem` e recusada com mensagem de
migracao. Escrita externa exige `--restaurar-externo MEMBRO=CAMINHO`
(repetivel), associando explicitamente cada membro externo a um destino
local; `--sobrescrever-externos` e opt-in separado e nunca implicado por
--force do destino principal. Externo SQLite mapeado exige
`--servico-parado` (confirmacao operacional do operador: pare o servico
antes; a existencia do arquivo nao detecta servico ativo) e snapshot
via backup API nao herda sidecars antigos (preexistentes recusados).
Principal + sidecars do externo raw sao tratados como conjunto com
rollback; a saida lista `externos_restaurados` e `externos_recusados`.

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
      [--extra-file CAMINHO]... [--extra-db CAMINHO]...
  python scripts\backup_state.py --verify ARQUIVO.zip  (checksum/schema)
  python scripts\backup_state.py --restore ARQUIVO.zip --into D [--force]
      [--restaurar-externo MEMBRO=CAMINHO]... [--sobrescrever-externos]
      [--servico-parado]

Exit code: 0 ok (com avisos quando aplicavel) / 1 falha operacional ou
recusa de dados/uso semanticamente invalido (excecao documentada: restore
sem --into, e flag antiga --restaurar-externos-na-origem, usam 1) /
2 argumento invalido segundo argparse. Saida em JSON de uma linha; nomes
de arquivo aparecem, CONTEUDO de arquivo nunca. A restauracao nao altera
ACLs por chamadas de configuracao; arquivos substituidos podem herdar as
regras do diretorio. Rollback conserva o objeto original via rename no
mesmo volume (incluindo ADS/atributos), sem escrita in-place atraves de links.
Falha de rollback preserva originais e journal para recuperacao explicita;
parcial do rename principal preserva tambem o staging, e identidade
incerta (st_ino=0/falha de captura) nunca autoriza apagar/mover: o
material fica preservado e reportado (staging_recuperacao/
journal_recuperacao/erro_limpeza) com exit 1.
Falhas recuperaveis de publicacao revertem e removem staging/journal/residuos;
queda abrupta/energia entre syscalls nao tem garantia de durabilidade (sem
fsync do diario) e pode deixar staging, journal ou .restore-original-* para
recuperacao manual. A fronteira e do usuario/processo.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib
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
MODOS_SQLITE = frozenset(("sqlite_backup_api", "raw"))
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_BASE_RESERVADA_WINDOWS = frozenset(s.casefold() for s in (
    "CON", "PRN", "AUX", "NUL", "CLOCK$", "CONIN$", "CONOUT$",
)) | frozenset(
    f"{p}{s}".casefold() for p in ("COM", "LPT")
    for s in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
              "\u00b9", "\u00b2", "\u00b3"))
_CARACTERES_INVALIDOS_WINDOWS = frozenset('<>:"|?*')


_ATTR_REPARSE_WINDOWS = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
_CHARS_PROIBIDOS_COMPONENTE = frozenset('<>:"/\\|?*')


def _rename_sem_substituir(src: Path, dst: Path) -> None:
    """Rename de diretorio que nunca substitui um destino existente.

    Usado somente na publicacao principal e no seu rename reverso.
    Windows: os.rename ja falha se o destino existe. Linux:
    renameat2(AT_FDCWD, src, AT_FDCWD, dst, RENAME_NOREPLACE). macOS:
    renamex_np(src, dst, RENAME_EXCL). Sem primitiva exclusiva, falha
    fechado com OSError; nunca usa os.rename POSIX como fallback, pois
    ele pode substituir um diretorio vazio alheio criado apos o lexists.
    """
    if os.name == "nt":
        os.rename(src, dst)
        return
    if sys.platform.startswith("linux"):
        biblioteca_nome, simbolo = "libc.so.6", "renameat2"
    elif sys.platform == "darwin":
        biblioteca_nome, simbolo = "libSystem.dylib", "renamex_np"
    else:
        raise OSError(
            errno.ENOTSUP,
            "rename sem substituir indisponivel nesta plataforma",
            str(src), None, str(dst))

    import ctypes

    try:
        biblioteca = ctypes.CDLL(biblioteca_nome, use_errno=True)
    except (OSError, NotImplementedError) as primeiro_erro:
        try:
            # Mesmo simbolo exclusivo via libc ja carregada no processo
            # (ex.: Linux sem libc.so.6); nao e fallback de rename.
            biblioteca = ctypes.CDLL(None, use_errno=True)
        except (OSError, NotImplementedError) as e:
            raise OSError(
                getattr(e, "errno", None)
                or getattr(primeiro_erro, "errno", None)
                or errno.ENOSYS,
                f"primitiva exclusiva indisponivel: {simbolo}",
                str(src), None, str(dst)) from e
    try:
        funcao = getattr(biblioteca, simbolo)
    except (AttributeError, NotImplementedError) as e:
        raise OSError(
            errno.ENOSYS,
            f"primitiva exclusiva indisponivel: {simbolo}",
            str(src), None, str(dst)) from e
    if funcao is None:
        raise OSError(
            errno.ENOSYS,
            f"primitiva exclusiva indisponivel: {simbolo}",
            str(src), None, str(dst))
    try:
        if simbolo == "renameat2":
            funcao.argtypes = [
                ctypes.c_int, ctypes.c_char_p,
                ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        else:
            funcao.argtypes = [
                ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        funcao.restype = ctypes.c_int
    except (AttributeError, TypeError, NotImplementedError) as e:
        raise OSError(
            errno.ENOSYS,
            f"primitiva exclusiva indisponivel: {simbolo}",
            str(src), None, str(dst)) from e
    ctypes.set_errno(0)
    try:
        if simbolo == "renameat2":
            # AT_FDCWD=-100; RENAME_NOREPLACE=1.
            resultado = funcao(
                -100, os.fsencode(src), -100, os.fsencode(dst), 1)
        else:
            # RENAME_EXCL=0x00000004.
            resultado = funcao(
                os.fsencode(src), os.fsencode(dst), 0x00000004)
    except NotImplementedError as e:
        raise OSError(
            errno.ENOTSUP,
            f"primitiva exclusiva indisponivel: {simbolo}",
            str(src), None, str(dst)) from e
    if resultado != 0:
        codigo = ctypes.get_errno() or errno.EIO
        raise OSError(codigo, os.strerror(codigo), str(src), None, str(dst))


def _json_sem_duplicados(pares):
    """object_pairs_hook: chave repetida em QUALQUER objeto JSON e recusa.

    json.loads padrao silenciosamente mantem a ultima ocorrencia; num
    manifest isso permite esconder `files`/`sqlite_snapshot` ambiguos."""
    obj = {}
    for chave, valor in pares:
        if chave in obj:
            raise ValueError(f"chave JSON duplicada: {chave}")
        obj[chave] = valor
    return obj


def _carregar_json_texto(texto: str):
    def recusar_constante(valor):
        raise ValueError(f"constante JSON invalida: {valor}")
    try:
        return json.loads(texto, object_pairs_hook=_json_sem_duplicados,
                          parse_constant=recusar_constante)
    except RecursionError:
        raise ValueError("JSON excede profundidade suportada") from None


def _carregar_json_bytes(data: bytes, rotulo: str):
    try:
        texto = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"{rotulo}: UTF-8 invalido ({e.reason})") from None
    try:
        return _carregar_json_texto(texto)
    except ValueError as e:
        raise ValueError(f"{rotulo}: JSON invalido ({e})") from None


def _validar_componente_membro(comp: str) -> None:
    if not comp or comp in (".", ".."):
        raise ValueError(f"componente de caminho invalido: {comp!r}")
    if comp.endswith((".", " ")):
        raise ValueError(
            f"componente ambiguo no Windows (ponto/espaco final): {comp!r}")
    for ch in comp:
        if ord(ch) < 32 or ord(ch) == 127:
            raise ValueError(
                f"caractere de controle no caminho: {comp!r}")
        if ch in _CHARS_PROIBIDOS_COMPONENTE:
            raise ValueError(
                f"caractere invalido/separador em membro: {comp!r}")
    base = comp.split(".", 1)[0].rstrip(" .").casefold()
    if base in _BASE_RESERVADA_WINDOWS:
        raise ValueError(f"nome reservado do Windows: {comp!r}")


def _validar_caminho_membro(nome: str, *,
                           permitir_manifest: bool = False) -> tuple[str, ...]:
    """Formato canonico portatil: relativo POSIX em componentes seguros.

    Recusa absolutos (POSIX/UNC/drive/dispositivo), `..`/`.`, barra
    invertida, vazio, `:`, caracteres invalidos/controle, nomes
    reservados Windows (inclusive COM¹), ponto/espaco final e alias
    reservado de manifest.json. Nao "corrige" o nome: recusa o ZIP."""
    if not isinstance(nome, str) or not nome:
        raise ValueError("caminho de membro vazio ou nao textual")
    if "\\" in nome:
        raise ValueError(
            f"barra invertida nao permitida em caminho canonico: {nome!r}")
    if nome.startswith("/") or nome.endswith("/") or "//" in nome:
        raise ValueError(f"caminho absoluto ou vazio em membro: {nome!r}")
    partes = tuple(nome.split("/"))
    for i, comp in enumerate(partes):
        _validar_componente_membro(comp)
        if i == 0 and comp.casefold() == MANIFEST.casefold():
            if not (permitir_manifest and len(partes) == 1):
                raise ValueError(
                    f"nome de caminho alias de {MANIFEST}: {nome!r}")
    return partes


def _chave_portatil(nome: str) -> str:
    """Colisao portatil: normalizacao Unicode NFC + casefold Windows."""
    return unicodedata.normalize("NFC", nome).casefold()


def _validar_arvore_caminhos(nomes: list[str]) -> None:
    """Valida cada nome, duplicatas/casefold e conflito arquivo x diretorio."""
    vistos: set[str] = set()
    arquivos_cf: set[str] = set()
    todos_ancestrais: set[str] = set()
    for nome in nomes:
        partes = _validar_caminho_membro(nome)
        chave = "/".join(_chave_portatil(p) for p in partes)
        if chave in vistos:
            raise ValueError(f"membro duplicado/colisao de caixa: {nome!r}")
        vistos.add(chave)
        arquivos_cf.add(chave)
        for i in range(1, len(partes)):
            todos_ancestrais.add(
                "/".join(_chave_portatil(p) for p in partes[:i]))
    conflito = sorted(arquivos_cf & todos_ancestrais)
    if conflito:
        raise ValueError(
            f"conflito arquivo/diretorio em caminho: {conflito[0]!r}")


def _validar_zip_entradas(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Inspeciona TODOS os headers antes de ler/extrair qualquer byte."""
    infos = zf.infolist()
    nomes: list[str] = []
    vistos_cf: set[str] = set()
    manifest_count = 0
    for info in infos:
        nome = info.filename
        if info.orig_filename != nome:
            raise ValueError("nome bruto ZIP ambiguo/truncado (NUL)")
        if info.is_dir() or info.external_attr & 0x10:
            raise ValueError(f"entrada de diretorio inesperada no ZIP: {nome!r}")
        if nome == MANIFEST:
            manifest_count += 1
        # alias de manifest.json tambem e recusado nos demais membros
        _validar_caminho_membro(nome, permitir_manifest=(nome == MANIFEST))
        chave = _chave_portatil(nome)
        if chave in vistos_cf:
            raise ValueError(f"membro ZIP duplicado/colisao: {nome!r}")
        vistos_cf.add(chave)
        tipo = stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)
        if tipo == stat.S_IFLNK:
            raise ValueError(f"entrada symlink nao permitida no ZIP: {nome!r}")
        if tipo not in (0, stat.S_IFREG):
            raise ValueError(f"entrada ZIP nao regular: {nome!r}")
        if info.flag_bits & 0x1:
            raise ValueError(f"membro ZIP criptografado nao suportado: {nome!r}")
        nomes.append(nome)
    if manifest_count == 0:
        raise ValueError(f"{MANIFEST} ausente no backup")
    if manifest_count > 1:
        raise ValueError(f"{MANIFEST} duplicado no ZIP")
    return infos


def _ler_membro_zip(zf: zipfile.ZipFile, nome: str) -> bytes:
    """Leitura de membro com transformacao ESTRUTURADA de erros do ZIP."""
    try:
        return zf.read(nome)
    except KeyError:
        raise ValueError(f"membro ausente no ZIP: {nome!r}") from None
    except (RuntimeError, NotImplementedError, zlib.error) as e:
        raise ValueError(
            f"membro ZIP nao suportado ({type(e).__name__}): {nome!r}") from None
    except (zipfile.BadZipFile, EOFError) as e:
        raise ValueError(
            f"membro ZIP corrompido ({type(e).__name__}): {nome!r}") from None


def _validar_manifest(manifest) -> None:
    """Schema explicito A02 + referencias A01 (inventario unico)."""
    if not isinstance(manifest, dict):
        raise ValueError("manifest.json invalido: raiz nao e objeto")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("manifest.json invalido: files deve ser objeto")
    _validar_arvore_caminhos(list(files.keys()))
    for nome, meta in files.items():
        if not isinstance(meta, dict):
            raise ValueError(
                f"manifest.json invalido: files[{nome!r}] nao e objeto")
        sha = meta.get("sha256")
        if not isinstance(sha, str) or not SHA256_RE.fullmatch(sha):
            raise ValueError(
                f"manifest.json invalido: sha256 de {nome!r}")
        size = meta.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError(
                f"manifest.json invalido: size de {nome!r}")
    permitidos = set(files)

    snap = manifest.get("sqlite_snapshot", {})
    if not isinstance(snap, dict):
        raise ValueError("manifest.json invalido: sqlite_snapshot deve ser objeto")
    for rel, modo in snap.items():
        if rel not in permitidos:
            raise ValueError(
                f"sqlite_snapshot referencia membro fora do inventario: {rel!r}")
        if not isinstance(modo, str) or modo not in MODOS_SQLITE:
            raise ValueError(
                f"manifest.json invalido: modo SQLite de {rel!r}")

    linhas = manifest.get("sqlite_linhas", {})
    if not isinstance(linhas, dict):
        raise ValueError("manifest.json invalido: sqlite_linhas deve ser objeto")
    for rel, contagens in linhas.items():
        if rel not in permitidos:
            raise ValueError(
                f"sqlite_linhas referencia membro fora do inventario: {rel!r}")
        if not isinstance(contagens, dict):
            raise ValueError(
                f"manifest.json invalido: sqlite_linhas[{rel!r}]")
        for tabela, n in contagens.items():
            if not isinstance(tabela, str) or not tabela:
                raise ValueError(
                    f"manifest.json invalido: tabela em sqlite_linhas[{rel!r}]")
            if n is not None and (isinstance(n, bool)
                                  or not isinstance(n, int) or n < 0):
                raise ValueError(
                    f"manifest.json invalido: contagem de {rel!r}.{tabela!r}")

    externos = manifest.get("externos", [])
    if not isinstance(externos, list):
        raise ValueError("manifest.json invalido: externos deve ser lista")
    for i, ext in enumerate(externos):
        if not isinstance(ext, dict):
            raise ValueError(
                f"manifest.json invalido: externos[{i}] nao e objeto")
        arquivo = ext.get("arquivo")
        if not isinstance(arquivo, str) or arquivo not in permitidos:
            raise ValueError(
                f"externos[{i}].arquivo referencia membro fora do inventario: "
                f"{arquivo!r}")
        if not isinstance(ext.get("origem"), str):
            raise ValueError(
                f"manifest.json invalido: externos[{i}].origem deve ser texto")
        if "papel" in ext and not isinstance(ext["papel"], str):
            raise ValueError(
                f"manifest.json invalido: externos[{i}].papel deve ser texto")
        if "modo" in ext and (
                not isinstance(ext["modo"], str)
                or ext["modo"] not in MODOS_SQLITE):
            raise ValueError(
                f"manifest.json invalido: externos[{i}].modo")

    avisos = manifest.get("avisos", [])
    if (not isinstance(avisos, list)
            or not all(isinstance(a, str) for a in avisos)):
        raise ValueError("manifest.json invalido: avisos deve ser lista de texto")
    for campo in ("avisos_backup", "row_counts_omitidas",
                  "sidecars_excluidos", "sidecars_colididos"):
        valor = manifest.get(campo)
        if campo in manifest and (
                not isinstance(valor, list)
                or not all(isinstance(v, str) for v in valor)):
            raise ValueError(
                f"manifest.json invalido: {campo} deve ser lista de texto")


def _resolver_absoluto(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return Path(os.path.abspath(str(path)))


def _resolver_real(caminho: Path) -> Path:
    """Resolve o caminho real usando o ancestral existente.

    Expande aliases de sistema de arquivos (8.3 no Windows, por exemplo)
    mesmo quando o ultimo componente ainda nao existe. Nao cai em
    comparacao textual em caso de erro: OSError sobe para o chamador
    transformar em recusa estruturada.
    """
    atual = Path(os.path.abspath(str(caminho)))
    pendentes: list[str] = []
    while not os.path.lexists(atual):
        pai = atual.parent
        if pai == atual:
            break
        pendentes.append(atual.name)
        atual = pai
    base = atual.resolve(strict=True)
    for nome in reversed(pendentes):
        base = base / nome
    return base


def _resolver_real_rotulado(caminho: Path, rotulo: str) -> Path:
    try:
        return _resolver_real(caminho)
    except OSError as e:
        raise ValueError(
            f"{rotulo}: resolucao real falhou ({type(e).__name__})") from None


def _chave_real(caminho: Path) -> tuple[str, ...]:
    """Componentes comparaveis do caminho real (casefold/NFC por parte)."""
    return tuple(_chave_portatil(p) for p in caminho.parts)


def _contido_em(caminho: Path, raiz: Path) -> bool:
    chave_c = _chave_real(caminho)
    chave_r = _chave_real(raiz)
    return (len(chave_c) >= len(chave_r)
            and chave_c[:len(chave_r)] == chave_r)


def _sobrepoe(a: Path, b: Path) -> bool:
    """True se os caminhos reais sao iguais ou um contem o outro."""
    return _contido_em(a, b) or _contido_em(b, a)


def _chave_fs(path: Path) -> str:
    return os.path.normcase(str(_resolver_absoluto(path)))


def _validar_label(label: str) -> None:
    if not label:
        return
    if any(ch in '/\\:*?"<>|' or ord(ch) < 32 or ord(ch) == 127
           for ch in label):
        raise ValueError(f"label invalido (separador/caractere proibido): "
                         f"{label!r}")
    if ".." in label or label in (".",) or label.endswith((".", " ")):
        raise ValueError(f"label invalido (traversal/ambiguo): {label!r}")


def _sqlite_uri_ro(db: Path) -> str:
    try:
        base = Path(os.path.abspath(str(db))).as_uri()
    except ValueError as e:
        raise ValueError(f"caminho SQLite invalido: {e}") from None
    return base + "?mode=ro"


def _abrir_sqlite_ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(_sqlite_uri_ro(db), uri=True, timeout=5)


def _eh_reparse_st(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _ATTR_REPARSE_WINDOWS)


def _validar_sem_reparse(caminho: Path, *, rotulo: str) -> None:
    """Recusa symlink/junction/reparse em qualquer componente existente."""
    abs_path = Path(os.path.abspath(str(caminho)))
    anchor = Path(abs_path.anchor)
    partes = abs_path.parts[1:] if abs_path.anchor else abs_path.parts
    if str(anchor) and os.path.lexists(anchor):
        try:
            st_anchor = os.lstat(anchor)
            if _eh_reparse_st(st_anchor):
                raise ValueError(f"{rotulo}: raiz/reparse point recusado")
        except OSError:
            pass
    atual = anchor if str(anchor) else Path()
    for comp in partes:
        atual = atual / comp
        if not os.path.lexists(atual):
            break
        try:
            st = os.lstat(atual)
        except OSError as e:
            raise ValueError(f"{rotulo}: ilegivel ({type(e).__name__})") from None
        if _eh_reparse_st(st):
            raise ValueError(
                f"{rotulo}: symlink/junction/reparse point recusado "
                f"({comp!r})")
        # componente intermediario existente deve ser diretorio
        if atual != abs_path and not stat.S_ISDIR(st.st_mode):
            raise ValueError(
                f"{rotulo}: ancestral nao e diretorio ({comp!r})")


def _verificar_contencao_real(raiz: Path, caminho: Path,
                             rotulo: str) -> Path:
    """Contencao por caminho resolvido (nunca prefixo textual)."""
    try:
        raiz_real = raiz.resolve(strict=True)
        alvo_real = caminho.resolve(strict=False)
    except OSError as e:
        raise ValueError(f"{rotulo}: resolucao falhou ({type(e).__name__})") from None
    try:
        alvo_real.relative_to(raiz_real)
    except ValueError:
        raise ValueError(
            f"{rotulo}: caminho escapa da raiz autorizada") from None
    return alvo_real


def _caminho_membro_em(raiz: Path, rel: str) -> Path:
    partes = _validar_caminho_membro(rel)
    return raiz.joinpath(*partes)


def _criar_dir_seguro(raiz: Path, partes: tuple[str, ...], *,
                      rotulo: str, criados: list[Path] | None = None) -> Path:
    """Cria subdiretorios dentro de raiz validando reparse em cada passo."""
    atual = raiz
    for comp in partes:
        atual = atual / comp
        if os.path.lexists(atual):
            try:
                st = os.lstat(atual)
            except OSError as e:
                raise ValueError(f"{rotulo}: ilegivel ({type(e).__name__})") from None
            if _eh_reparse_st(st):
                raise ValueError(f"{rotulo}: symlink/reparse no destino")
            if not stat.S_ISDIR(st.st_mode):
                raise ValueError(
                    f"{rotulo}: conflito arquivo/diretorio em {comp!r}")
        else:
            atual.mkdir()
            if criados is not None:
                criados.append(atual)
        _verificar_contencao_real(raiz, atual, rotulo)
    return atual


def _garantir_diretorio(caminho: Path, *, rotulo: str,
                        criados: list[Path] | None = None) -> None:
    """Garante diretorio absoluto criando apenas componentes ausentes,
    validando symlink/junction/reparse e tipo de cada existente."""
    abs_path = Path(os.path.abspath(str(caminho)))
    anchor = Path(abs_path.anchor)
    partes = abs_path.parts[1:] if abs_path.anchor else abs_path.parts
    atual = anchor if str(anchor) else Path()
    for comp in partes:
        atual = atual / comp
        if os.path.lexists(atual):
            try:
                st = os.lstat(atual)
            except OSError as e:
                raise ValueError(f"{rotulo}: ilegivel ({type(e).__name__})") from None
            if _eh_reparse_st(st):
                raise ValueError(
                    f"{rotulo}: symlink/junction/reparse point recusado")
            if not stat.S_ISDIR(st.st_mode):
                raise ValueError(f"{rotulo}: componente nao e diretorio")
        else:
            atual.mkdir()
            if criados is not None:
                criados.append(atual)


def _existe_sidecar(caminho: Path) -> bool:
    """Detecta sidecar preexistente, inclusive alias de caixa no diretorio."""
    if os.path.lexists(caminho):
        return True
    parent = caminho.parent
    if not parent.is_dir():
        return False
    alvo_cf = caminho.name.casefold()
    try:
        return any(e.name.casefold() == alvo_cf for e in parent.iterdir())
    except OSError:
        return True  # ilegivel: conservador, recusa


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


def _extras_com_papel(extras: list[Path] | None,
                      extras_db: list[Path] | None = None
                      ) -> list[tuple[Path, str]]:
    """Pares (caminho, papel): --extra-file generico, --extra-db banco,
    MUSE_RESPONSES_DB banco. O papel vai para o manifest (externos)."""
    itens: list[tuple[Path, str]] = [(Path(p), "extra_file")
                                     for p in (extras or [])]
    itens.extend((Path(p), "extra_db") for p in (extras_db or []))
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
        if db.stat().st_size == 0:
            # SQLite aceita arquivo de 0 bytes como banco vazio, mas para
            # respostas/estado isso e evidencia ilegivel, nao snapshot
            # valido; preserva raw e o restore recusa (A02).
            return _ler_bytes_vivo(db), "raw"
        src = _abrir_sqlite_ro(db)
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
    """Valida headers/caminhos/schema do manifest e checksums do ZIP.

    Tudo acontece antes de qualquer extracao/escrita. Erros esperados de
    ZIP/JSON/schema viram ValueError com nome do membro (conteudo nunca
    impresso); nao usa `except Exception`."""
    try:
        with zipfile.ZipFile(zpath) as zf:
            infos = _validar_zip_entradas(zf)
            manifest_bytes = _ler_membro_zip(zf, MANIFEST)
            manifest = _carregar_json_bytes(manifest_bytes, MANIFEST)
            _validar_manifest(manifest)
            arquivos = manifest["files"]
            nomes_zip = {info.filename for info in infos} - {MANIFEST}
            faltando = sorted(set(arquivos) - nomes_zip)
            if faltando:
                raise ValueError(
                    f"arquivos ausentes no zip: {faltando[:3]}")
            extras = sorted(nomes_zip - set(arquivos))
            if extras:
                raise ValueError(
                    f"membros nao declarados no manifest: {extras[:3]}")
            for nome, meta in sorted(arquivos.items()):
                data = _ler_membro_zip(zf, nome)
                if _sha256_bytes(data) != meta["sha256"]:
                    raise ValueError(f"checksum divergiu: {nome}")
                if len(data) != meta["size"]:
                    raise ValueError(f"tamanho divergiu: {nome}")
    except zipfile.BadZipFile as e:
        raise ValueError(f"ZIP invalido/truncado: {e}") from None
    except EOFError as e:
        raise ValueError(f"ZIP truncado: {type(e).__name__}") from None
    return manifest


def _quick_check_sqlite(db: Path) -> str | None:
    """PRAGMA quick_check read-only (mode=ro) no db restaurado.

    Retorna None se nao ha db; qualquer SQLite/IO esperado vira string de
    erro (nunca excecao que escape da validacao). Arquivo de 0 bytes e
    recusado explicitamente: SQLite aceita como banco vazio, mas nao e
    snapshot valido para retomada (A02)."""
    if not db.is_file():
        return None
    try:
        if db.stat().st_size == 0:
            return "arquivo vazio (0 bytes): SQLite invalido"
        con = _abrir_sqlite_ro(db)
        try:
            row = con.execute("PRAGMA quick_check").fetchone()
            return str(row[0]) if row else "quick_check sem resultado"
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError) as e:
        return f"erro SQLite ({type(e).__name__})"


def _validar_json_estado(into: Path) -> list[str]:
    """Ledger/sessions restaurados TEM de parsear sem chaves duplicadas."""
    erros: list[str] = []
    for nome in ("gateway-tasks.json", "sessions.json"):
        p = into / nome
        if not p.is_file():
            continue
        try:
            data = _carregar_json_texto(p.read_text(encoding="utf-8"))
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
    if path.stat().st_size == 0:
        raise sqlite3.DatabaseError("arquivo SQLite vazio (0 bytes)")
    con = _abrir_sqlite_ro(path)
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
        try:
            p = _caminho_membro_em(into, rel)
        except ValueError:
            erros.append(f"continuidade de registros divergiu: {rel}")
            continue
        if not p.is_file():
            for tabela in sorted(esperado):
                erros.append(
                    f"continuidade de registros divergiu: {rel}.{tabela}")
            continue
        try:
            atual, _omit = _contar_linhas_db_path(p, limiar)
        except (sqlite3.Error, OSError, ValueError) as e:
            erros.append(f"continuidade de registros divergiu: {rel} "
                         f"({type(e).__name__})")
            continue
        for tabela in sorted(set(esperado) | set(atual)):
            if esperado.get(tabela, _AUSENTE) != atual.get(tabela, _AUSENTE):
                erros.append(
                    f"continuidade de registros divergiu: {rel}.{tabela}")
    return erros


def cmd_backup(state_dir: Path, out_dir: Path, label: str,
               extras: list[Path] | None = None,
               extras_db: list[Path] | None = None) -> int:
    _validar_label(label)
    if not state_dir.is_dir():
        print(json.dumps({"ok": False,
                          "erro": f"diretorio de estado inexistente: "
                                  f"{state_dir.name}",
                          "estado": str(state_dir)}))
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    base_nome = f"muse-gateway-estado-{stamp}-{label or 'sem-label'}"

    # ---- A3: snapshot em UMA leitura por arquivo ----
    # bytes_no_zip[nome] e o unico par (bytes, modo) de cada arquivo:
    # manifest e zip sao escritos dos MESMOS bytes; nenhum re-read.
    bytes_no_zip: dict[str, bytes] = {}
    modos: dict[str, str] = {}
    modos_arquivo: dict[str, str] = {}
    arquivos_para_rel: dict[str, str] = {}
    ja_incluidos: set[str] = set()
    arquivos: list[tuple[Path, str]] = []
    externos: list[dict] = []
    avisos: list[str] = []
    vistos_registros: set[tuple[str, str]] = set()
    sidecars_colididos: list[str] = []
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
        chave = _chave_fs(p)
        if chave in arquivos_para_rel:
            continue
        data, modo = _snapshot_db(p)
        modos[rel] = modo
        modos_arquivo[rel] = modo
        bytes_no_zip[rel] = data
        ja_incluidos.add(chave)
        arquivos_para_rel[chave] = rel
        if modo == "raw":
            avisos.append(
                f"arquivo SQLite esperado em modo raw "
                f"(nao-SQLite/0 bytes/ilegivel): {rel}")
    for p, rel in arquivos:
        if p.suffix.casefold() == ".db":
            continue
        chave = _chave_fs(p)
        if chave in arquivos_para_rel:
            continue
        # snapshot auto-contido (backup API): o -wal/-shm do db VIVO
        # nem e LIDO — seria de outra versao dos dados e no Windows o
        # outro processo pode negar a leitura do arquivo mapeado.
        # Interno em modo raw: sidecars entram como evidencia (P5.3).
        if rel.casefold().endswith(("-wal", "-shm")) \
                and modos.get(rel[:-4]) == "sqlite_backup_api":
            continue
        bytes_no_zip[rel] = _ler_bytes_vivo(p)
        modos_arquivo[rel] = "raw"
        ja_incluidos.add(chave)
        arquivos_para_rel[chave] = rel
    # overrides fora do state dir (MUSE_RESPONSES_DB / --extra-file /
    # --extra-db): MESMO pipeline SQLite dos internos — header de 16
    # bytes decide; SQLite passa por backup API (WAL incluido), nao-SQLite
    # por copia viva de bytes. A deduplicacao e por caminho resolvido
    # (sem apagar o papel): externo que ja esta no state dir associa o
    # papel ao membro existente em vez de sumir.
    def _rotulo_papel(papel: str) -> str:
        if papel == "MUSE_RESPONSES_DB":
            return "MUSE_RESPONSES_DB"
        if papel == "extra_db":
            return "--extra-db"
        return "--extra-file"

    def _aviso_raw_se_banco(papel: str, rel: str) -> None:
        if papel in ("MUSE_RESPONSES_DB", "extra_db"):
            avisos.append(
                f"{_rotulo_papel(papel)} em modo raw "
                f"(nao-SQLite/0 bytes/ilegivel): {rel}")

    def _registrar_externo(rel: str, resolvido: Path, papel: str,
                           modo: str) -> None:
        chave_reg = (rel, papel)
        if chave_reg in vistos_registros:
            return
        vistos_registros.add(chave_reg)
        externos.append({"arquivo": rel,
                         "origem": str(resolvido),
                         "papel": papel,
                         "modo": modo})

    for extra, papel in _extras_com_papel(extras, extras_db):
        if not extra.is_file():
            # P5.1/A07: fonte explicitamente pedida/configurada ausente
            # nunca e sucesso silencioso (mas nao falha o backup inteiro)
            avisos.append(f"{_rotulo_papel(papel)} inexistente: {extra.name}")
            continue
        resolvido = _resolver_absoluto(extra)
        chave = _chave_fs(extra)
        if chave in ja_incluidos:
            rel_exist = arquivos_para_rel.get(chave)
            if rel_exist is None:
                # fallback defensivo: nao deveria ocorrer
                rel_exist = extra.name
            modo_exist = modos_arquivo.get(rel_exist, "raw")
            if modo_exist == "raw":
                _aviso_raw_se_banco(papel, rel_exist)
            _registrar_externo(rel_exist, resolvido, papel, modo_exist)
            continue
        ja_incluidos.add(chave)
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
        _validar_caminho_membro(rel)
        if _eh_sqlite(extra):
            data, modo = _snapshot_db(extra)
            modos[rel] = modo
            bytes_no_zip[rel] = data
        else:
            modo = "raw"
            bytes_no_zip[rel] = _ler_bytes_vivo(extra)
        modos_arquivo[rel] = modo
        arquivos_para_rel[chave] = rel
        if modo == "raw":
            _aviso_raw_se_banco(papel, rel)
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
                    sidecars_colididos.append(side)
                    continue
                bytes_no_zip[side] = _ler_bytes_vivo(side_src)
                modos_arquivo[side] = "raw"
        _registrar_externo(rel, resolvido, papel, modo)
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
                "avisos_backup": list(avisos),
                "sidecars_excluidos": sorted(excluidos),
                "sidecars_colididos": sorted(set(sidecars_colididos))}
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
        _verificar_zip(Path(tmp))  # bytes/schema, nao validade SQLite
        # Hardlink exclusivo: publicar bytes ja verificados sem substituir
        # backup anterior, inclusive quando processos disputam o mesmo nome.
        # Ambos os caminhos estao no mesmo out_dir/volume; unlink do temp
        # deixa o link final independente.
        for contador in range(100000):
            sufixo = f"-{contador}" if contador else ""
            zpath = out_dir / f"{base_nome}{sufixo}.zip"
            try:
                os.link(tmp, zpath)
                break
            except FileExistsError:
                continue
        else:
            raise ValueError("limite de nomes de backup no mesmo segundo")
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
                      "avisos_backup": list(avisos),
                      "sidecars_colididos":
                          sorted(set(sidecars_colididos)) or None,
                      "label": label}))
    return 0


def cmd_restore(zpath: Path, into: Path, force: bool,
                restaurar_externos_na_origem: bool = False,
                *, restaurar_externos: list[str] | None = None,
                sobrescrever_externos: bool = False,
                servico_parado: bool = False) -> int:
    avisos_backup: list[str] = []
    externos_membros: list[str] = []
    solicitados = [item.partition("=")[0] for item in restaurar_externos or []
                   if isinstance(item, str) and "=" in item]

    def _emitir_erro(erro: str, **extra) -> int:
        payload = {"ok": False, "erro": erro,
                    "avisos_backup": avisos_backup,
                    "avisos_operacao": [],
                    "externos_restaurados": [],
                    "externos_recusados": solicitados,
                    "externos_no_destino": [],
                    "externos_planejados": externos_membros}
        payload.update(extra)
        print(json.dumps(payload))
        return 1

    if restaurar_externos_na_origem:
        return _emitir_erro(
            "--restaurar-externos-na-origem foi removida (gravava na "
            "origem do manifest); use --restaurar-externo MEMBRO=CAMINHO "
            "e, se o arquivo existir, --sobrescrever-externos; para "
            "SQLite externo exija --servico-parado")
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile, OSError, EOFError) as e:
        return _emitir_erro(str(e) or type(e).__name__)
    avisos_backup = list(manifest.get("avisos") or [])
    arquivos = manifest["files"]
    nomes_arquivos = list(arquivos.keys())
    sqlite_snapshot = manifest.get("sqlite_snapshot") or {}
    externos_manifest = manifest.get("externos") or []
    for ext in externos_manifest:
        arq = ext["arquivo"]
        if arq not in externos_membros:
            externos_membros.append(arq)
    externos_set = set(externos_membros)

    # A03: origem gravada no manifest e metadado historico; escrita
    # externa SO por associacao explicita MEMBRO=CAMINHO da CLI.
    mapa_externos: dict[str, Path] = {}
    for item in restaurar_externos or []:
        if not isinstance(item, str) or "=" not in item:
            return _emitir_erro(
                "--restaurar-externo exige MEMBRO=CAMINHO")
        membro, _sep, caminho_txt = item.partition("=")
        if not membro or not caminho_txt:
            return _emitir_erro(
                "--restaurar-externo exige MEMBRO=CAMINHO")
        try:
            _validar_caminho_membro(membro)
        except ValueError as e:
            return _emitir_erro(f"--restaurar-externo invalido: {e}")
        if membro not in externos_set:
            return _emitir_erro(
                f"--restaurar-externo aponta membro que nao e externo "
                f"do manifest: {membro}")
        if membro in mapa_externos:
            return _emitir_erro(
                f"--restaurar-externo duplicado para {membro}")
        if "\x00" in caminho_txt:
            return _emitir_erro("caminho de --restaurar-externo invalido")
        mapa_externos[membro] = Path(os.path.abspath(caminho_txt))

    destino_original = Path(os.path.abspath(str(into)))
    modo_publicacao: str | None = None
    estado_publicacao = "nao_iniciada"
    publicados_principais: list[str] = []
    externos_publicados: list[dict] = []
    rollback_erros: list[str] = []
    cleanup_erros: list[str] = []
    alvos_ext_plano: list[tuple[str, Path, list[dict], bool, list[str]]] = []
    staging: Path | None = None
    journal: Path | None = None
    criados_pais: list[Path] = []
    ops_principais: list[tuple[Path, Path | None]] = []
    ops_externos: list[tuple[Path, Path | None]] = []
    originais: list[tuple[Path, Path]] = []
    identidades_originais: dict[Path, tuple[int, int]] = {}
    identidades_temporarias: dict[Path, tuple[int, int]] = {}
    alvos_nao_revertidos: list[str] = []
    alvos_revertidos: set[str] = set()
    staging_identidade: tuple[int, int] | None = None
    journal_identidade: tuple[int, int] | None = None
    principal_identidade: tuple[int, int] | None = None
    principal_intencao = False
    sqlite_status: str | None = None
    esperado: dict[str, bool] = {}
    erro: str | None = None
    propagar: BaseException | None = None

    try:
        existia = os.path.lexists(destino_original)
        if existia:
            st_dest = os.lstat(destino_original)
            if _eh_reparse_st(st_dest) or not stat.S_ISDIR(st_dest.st_mode):
                raise ValueError(
                    "destino existente nao e diretorio regular (symlink/"
                    "reparse/arquivo recusado)")
            _validar_sem_reparse(destino_original, rotulo="destino")
            entradas = list(destino_original.iterdir())
            if entradas and not force:
                raise ValueError(
                    "destino nao vazio (use --force ou diretorio novo — "
                    "nunca apontar ao estado ativo do servico)")
            modo_publicacao = "rollback_arquivo_a_arquivo"
        else:
            _validar_sem_reparse(destino_original, rotulo="destino")
            modo_publicacao = "rename_atomico"

        # A03: toda comparacao de fronteira usa o caminho real (expande
        # aliases 8.3, junctions e diferencas de caixa), nunca abspath
        # textual. Isso vale para --into, membros do ZIP, externos e o
        # proprio arquivo de backup.
        destino_real = _resolver_real_rotulado(destino_original, "destino")
        zpath_real = _resolver_real_rotulado(zpath, "backup")
        alvos_principais_reais: dict[str, Path] = {}
        chaves_principais: dict[str, str] = {}
        for rel in nomes_arquivos:
            partes = _validar_caminho_membro(rel)
            alvo_txt = destino_original.joinpath(*partes)
            alvo_real = _resolver_real_rotulado(alvo_txt, "destino")
            esperado_real = destino_real.joinpath(*partes)
            if _chave_real(alvo_real) != _chave_real(esperado_real):
                raise ValueError(
                    f"caminho real de membro diverge/usa alias: {rel}")
            if not _contido_em(alvo_real, destino_real):
                raise ValueError(
                    f"caminho real de membro escapa do destino: {rel}")
            chave = _chave_real(alvo_real)
            if chave in chaves_principais:
                raise ValueError(
                    f"colisao de caminho real no destino: {rel} "
                    f"(com {chaves_principais[chave]})")
            if _sobrepoe(alvo_real, zpath_real):
                raise ValueError(
                    f"membro sobrescreveria o proprio ZIP: {rel}")
            chaves_principais[chave] = rel
            alvos_principais_reais[rel] = alvo_real

        # A03/P5.7: sidecars preexistentes no destino para alvos SQLite
        # snapshotados (inclusive canonico) sao recusados antes de escrever.
        if existia:
            alvos_sqlite = set(sqlite_snapshot)
            if "responses_store.db" in arquivos:
                alvos_sqlite.add("responses_store.db")
            for rel in sorted(alvos_sqlite):
                base_side = _caminho_membro_em(destino_original, rel)
                for suf in ("-wal", "-shm"):
                    if _existe_sidecar(Path(str(base_side) + suf)):
                        raise ValueError(
                            f"sidecar preexistente no destino recusado: "
                            f"{rel}{suf}")
            # preflight de cada alvo do backup no destino existente
            for rel in nomes_arquivos:
                partes = _validar_caminho_membro(rel)
                atual = destino_original
                for comp in partes[:-1]:
                    atual = atual / comp
                    if os.path.lexists(atual):
                        st = os.lstat(atual)
                        if _eh_reparse_st(st) or not stat.S_ISDIR(st.st_mode):
                            raise ValueError(
                                "caminho de destino inseguro/nao-diretorio: "
                                f"{rel}")
                final = atual / partes[-1]
                if os.path.lexists(final):
                    st = os.lstat(final)
                    if _eh_reparse_st(st) or not stat.S_ISREG(st.st_mode):
                        raise ValueError(
                            f"conflito/symlink no destino para {rel}")
                _verificar_contencao_real(destino_original, final,
                                          "destino")

        # preflight dos mapeamentos externos explicitos
        alvos_externos_reservados: list[tuple[Path, str]] = []

        def _verificar_colisao_externa(caminho_real: Path,
                                       rotulo: str) -> None:
            if _sobrepoe(caminho_real, destino_real):
                raise ValueError(
                    f"{rotulo} nao pode apontar para dentro/sobre --into")
            if _sobrepoe(caminho_real, zpath_real):
                raise ValueError(
                    f"{rotulo} nao pode apontar para o proprio backup ZIP")
            for rel_main, real_main in alvos_principais_reais.items():
                if _sobrepoe(caminho_real, real_main):
                    raise ValueError(
                        f"{rotulo} colide com o alvo principal: {rel_main}")
            for real_anterior, rotulo_anterior in alvos_externos_reservados:
                if _sobrepoe(caminho_real, real_anterior):
                    raise ValueError(
                        f"{rotulo} colide com {rotulo_anterior} no "
                        f"caminho real")
            alvos_externos_reservados.append((caminho_real, rotulo))

        for membro, alvo in mapa_externos.items():
            rotulo_ext = f"--restaurar-externo {membro}"
            _validar_sem_reparse(alvo, rotulo="destino externo")
            if os.path.lexists(alvo):
                st_alvo = os.lstat(alvo)
                if _eh_reparse_st(st_alvo) or not stat.S_ISREG(st_alvo.st_mode):
                    raise ValueError(
                        f"destino externo existente invalido: {membro}")
                if not sobrescrever_externos:
                    raise ValueError(
                        f"destino externo ja existe (use "
                        f"--sobrescrever-externos): {membro}")
            parent_alvo = alvo.parent
            _validar_sem_reparse(parent_alvo, rotulo="destino externo")
            if os.path.lexists(parent_alvo):
                st_par = os.lstat(parent_alvo)
                if _eh_reparse_st(st_par) or not stat.S_ISDIR(st_par.st_mode):
                    raise ValueError(
                        f"diretorio do destino externo invalido: {membro}")
            alvo_real = _resolver_real_rotulado(alvo, "destino externo")
            _verificar_colisao_externa(alvo_real, rotulo_ext)
            registros = [e for e in externos_manifest
                         if e["arquivo"] == membro]
            papeis = {str(e.get("papel")) for e in registros}
            modos_ext = {e.get("modo") for e in registros}
            if membro in sqlite_snapshot:
                modos_ext.add(sqlite_snapshot[membro])
            eh_db = ("sqlite_backup_api" in modos_ext
                     or membro in sqlite_snapshot
                     or bool(papeis & {"MUSE_RESPONSES_DB", "extra_db"}))
            if eh_db and not servico_parado:
                raise ValueError(
                    "--servico-parado obrigatorio para restaurar SQLite "
                    f"externo: {membro}")
            sides: list[str] = []
            for suf in ("-wal", "-shm"):
                side_membro = membro + suf
                alvo_side = Path(str(alvo) + suf)
                if _existe_sidecar(alvo_side):
                    if os.path.lexists(alvo_side):
                        st_side = os.lstat(alvo_side)
                        if (_eh_reparse_st(st_side)
                                or not stat.S_ISREG(st_side.st_mode)):
                            raise ValueError(
                                "sidecar externo existente invalido: "
                                f"{side_membro}")
                    if side_membro in arquivos:
                        if eh_db:
                            raise ValueError(
                                "sidecar externo preexistente recusado "
                                f"para SQLite: {side_membro}")
                        if not sobrescrever_externos:
                            raise ValueError(
                                "sidecar externo ja existe (use "
                                f"--sobrescrever-externos): {side_membro}")
                    elif eh_db:
                        raise ValueError(
                            "sidecar externo preexistente recusado: "
                            f"{side_membro}")
                if side_membro in arquivos:
                    sides.append(suf)
                    side_real = _resolver_real_rotulado(
                        alvo_side, "destino externo")
                    _verificar_colisao_externa(
                        side_real, f"{rotulo_ext}{suf}")
            alvos_ext_plano.append(
                (membro, alvo, registros, eh_db, sides))

        # staging privado irmao do destino (mesmo volume p/ rename)
        _garantir_diretorio(destino_original.parent, rotulo="destino",
                            criados=criados_pais)
        staging = Path(tempfile.mkdtemp(
            prefix=".restore-staging-", dir=str(destino_original.parent)))
        try:
            _st_staging = os.lstat(staging)
        except OSError:
            _st_staging = None  # identidade incerta: preservar, nao apagar
        if _st_staging is not None and _st_staging.st_ino:
            staging_identidade = (_st_staging.st_dev, _st_staging.st_ino)

        # extracao validada em staging; nenhum byte vai ao destino ainda
        with zipfile.ZipFile(zpath) as zf:
            for rel in nomes_arquivos:
                data = _ler_membro_zip(zf, rel)
                partes = _validar_caminho_membro(rel)
                _criar_dir_seguro(staging, partes[:-1], rotulo="staging")
                alvo_stage = staging.joinpath(*partes)
                _verificar_contencao_real(staging, alvo_stage, "staging")
                if os.path.lexists(alvo_stage):
                    raise ValueError(f"colisao no staging: {rel}")
                alvo_stage.write_bytes(data)

        # A02: banco canonico sempre validado; vazio/corrompido e recusa
        # estruturada, nunca traceback; demais SQLite snapshotados idem.
        db = _caminho_membro_em(staging, "responses_store.db")
        sqlite_status = (_quick_check_sqlite(db)
                         if "responses_store.db" in arquivos else None)
        if sqlite_status is not None and sqlite_status != "ok":
            raise ValueError(f"sqlite quick_check: {sqlite_status}")
        bancos_declarados = set(sqlite_snapshot)
        bancos_declarados.update(manifest.get("sqlite_linhas") or {})
        bancos_declarados.update(
            e["arquivo"] for e in externos_manifest
            if e.get("papel") in ("extra_db", "MUSE_RESPONSES_DB")
            or e.get("modo") == "sqlite_backup_api")
        for rel in sorted(bancos_declarados):
            if rel == "responses_store.db":
                continue
            status = _quick_check_sqlite(
                _caminho_membro_em(staging, rel))
            if status is not None and status != "ok":
                raise ValueError(f"sqlite quick_check: {rel}: {status}")
        erros_linhas = _comparar_linhas_sqlite(manifest, staging)
        if erros_linhas:
            raise ValueError(erros_linhas[0])
        erros_json = _validar_json_estado(staging)
        if erros_json:
            raise ValueError("estado restaurado invalido: "
                             + "; ".join(erros_json))
        esperado = {}
        for nome in ESTADO_ESPERADO:
            try:
                esperado[nome] = _caminho_membro_em(staging, nome).is_file()
            except ValueError:
                esperado[nome] = False

        # publicacao transacional: novo destino = rename do conjunto;
        # existente --force = backup/rollback por arquivo (nunca chamado
        # de atomico); principal + externos mapeados revertem juntos.
        journal = Path(tempfile.mkdtemp(
            prefix=".restore-journal-", dir=str(destino_original.parent)))
        try:
            _st_journal = os.lstat(journal)
        except OSError:
            _st_journal = None  # identidade incerta: preservar, nao apagar
        if _st_journal is not None and _st_journal.st_ino:
            journal_identidade = (_st_journal.st_dev, _st_journal.st_ino)
        criados_publicacao: list[Path] = []
        recuperacao_identidade: tuple[int, int] | None = None
        estado_publicacao = "em_publicacao"

        def _identidade(path: Path) -> tuple[int, int]:
            st = os.lstat(path)
            return st.st_dev, st.st_ino

        def _validar_journal() -> None:
            # A identidade capturada na criacao e a unica prova do journal:
            # diretorio substituido/reparse no mesmo caminho nunca recebe
            # escrita nem autoriza prosseguir com a publicacao.
            if journal is None or journal_identidade is None \
                    or not journal_identidade[1]:
                raise ValueError("filesystem nao informa identidade do journal")
            st = os.lstat(journal)
            if ((st.st_dev, st.st_ino) != journal_identidade
                    or not stat.S_ISDIR(st.st_mode)
                    or _eh_reparse_st(st)):
                raise ValueError("journal substituido antes da publicacao")
            _validar_sem_reparse(journal, rotulo="journal")

        def _escrever_journal(nome: str, texto: str, *,
                              exclusivo: bool) -> None:
            # Escrita somente no journal provado, antes E depois: troca
            # durante a escrita aborta antes do rename/publicacao. Criacao
            # exclusiva nunca sobrescreve arquivo alheio com o mesmo nome;
            # atualizacao (recuperacao.json) exige a identidade do arquivo
            # criado por esta operacao.
            nonlocal recuperacao_identidade
            _validar_journal()
            caminho = journal / nome
            dados = texto.encode("utf-8")
            if exclusivo or not os.path.lexists(caminho):
                fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                             0o600)
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or not st.st_ino:
                        raise ValueError(
                            "filesystem nao informa identidade do journal")
                    identidade_arquivo = (st.st_dev, st.st_ino)
                    with os.fdopen(fd, "wb") as fh:
                        fd = -1
                        fh.write(dados)
                finally:
                    if fd >= 0:
                        os.close(fd)
                if not exclusivo:
                    recuperacao_identidade = identidade_arquivo
            else:
                st = os.lstat(caminho)
                if (recuperacao_identidade is None
                        or (st.st_dev, st.st_ino) != recuperacao_identidade
                        or not stat.S_ISREG(st.st_mode)
                        or _eh_reparse_st(st)):
                    raise ValueError("journal substituido antes da publicacao")
                # Nao truncar antes de provar o descritor: o caminho pode
                # ter sido trocado depois do lstat (inclusive seu pai).
                fd = os.open(caminho, os.O_WRONLY
                             | getattr(os, "O_NOFOLLOW", 0))
                try:
                    st = os.fstat(fd)
                    if ((st.st_dev, st.st_ino) != recuperacao_identidade
                            or not stat.S_ISREG(st.st_mode)):
                        raise ValueError(
                            "journal substituido antes da publicacao")
                    os.ftruncate(fd, 0)
                    with os.fdopen(fd, "wb") as fh:
                        fd = -1
                        fh.write(dados)
                finally:
                    if fd >= 0:
                        os.close(fd)
            _validar_journal()

        def _preparar_alvo(target: Path, ops: list) -> None:
            # Rename no MESMO diretorio/volume conserva o objeto original:
            # ADS, atributos, ACL, timestamps e identidade de hardlink.
            # Nunca restaura copiando bytes atraves de um link existente.
            bak = None
            if os.path.lexists(target):
                _validar_sem_reparse(target, rotulo="publicacao")
                identidade = _identidade(target)
                if not identidade[1]:
                    raise ValueError("filesystem nao informa identidade do original")
                fd, nome_bak = tempfile.mkstemp(
                    prefix=".restore-original-", dir=str(target.parent))
                os.close(fd)
                bak = Path(nome_bak)
                identidades_originais[bak] = identidade
                identidades_temporarias[bak] = _identidade(bak)
                originais.append((target, bak))
            ops.append((target, bak))
            _escrever_journal(
                "recuperacao.json",
                json.dumps([{"destino": str(t), "backup": str(b),
                             "identidade_original": identidades_originais[b]}
                            for t, b in originais]), exclusivo=False)
            # Diario em memoria e no disco preparado ANTES do rename. Se um
            # sinal chegar logo apos o syscall, a identidade permite saber
            # se o original ainda esta no alvo ou ja foi para o backup.
            if bak is not None:
                os.replace(target, bak)

        def _rollback_ops(ops: list[tuple[Path, Path | None]]) -> list[str]:
            falhas: list[str] = []
            for target, bak in reversed(ops):
                try:
                    if bak is not None:
                        esperado_id = identidades_originais[bak]
                        if os.path.lexists(bak) and _identidade(bak) == esperado_id:
                            os.replace(bak, target)
                        elif os.path.lexists(target) \
                                and _identidade(target) == esperado_id:
                            if os.path.lexists(bak):
                                if _identidade(bak) != identidades_temporarias[bak]:
                                    raise OSError("backup com identidade inesperada")
                                bak.unlink()  # placeholder: original nunca moveu
                        else:
                            raise OSError("original preservado ausente")
                    elif os.path.lexists(target):
                        if stat.S_ISDIR(os.lstat(target).st_mode):
                            raise OSError("alvo inesperado diretorio")
                        os.unlink(target)
                    alvos_revertidos.add(str(target))
                except (OSError, ValueError, KeyboardInterrupt) as re:
                    falhas.append(f"{target.name}: {type(re).__name__}")
                    alvos_nao_revertidos.append(str(target))
            return falhas

        def _rollback_principal() -> bool:
            """Reverte o rename principal pela identidade, nao por flag.

            Retorna True quando o estado final nao pode ser declarado
            revertido (falha do rename reverso, colisao ou incerteza).
            Arvore com identidade desconhecida nunca e movida/apagada.
            """
            nonlocal publicados_principais
            if (modo_publicacao != "rename_atomico"
                    or not principal_intencao or staging is None):
                return False
            if principal_identidade is None or not principal_identidade[1]:
                # st_ino=0/ausente nao e prova: igualdade (dev, 0) nunca
                # autoriza mover nem declarar reversao completa.
                publicados_principais = []
                rollback_erros.append(
                    "rename reverso: identidade principal indisponivel")
                if str(destino_original) not in alvos_nao_revertidos:
                    alvos_nao_revertidos.append(str(destino_original))
                return True

            def _ids() -> tuple[tuple[int, int] | None,
                                tuple[int, int] | None]:
                id_staging = (_identidade(staging)
                              if os.path.lexists(staging) else None)
                id_destino = (_identidade(destino_original)
                              if os.path.lexists(destino_original) else None)
                return id_staging, id_destino

            def _seguro(path: Path) -> bool:
                # Identidade igual nao basta: conversao para junction/
                # reparse no Windows pode manter o fileid. So move/
                # declara revertido diretorio regular sem reparse.
                try:
                    st = os.lstat(path)
                except OSError:
                    return False
                if not stat.S_ISDIR(st.st_mode) or _eh_reparse_st(st):
                    return False
                try:
                    _validar_sem_reparse(path, rotulo="rollback principal")
                except (OSError, ValueError):
                    return False
                return True

            def _ancestrais_seguros(path: Path) -> bool:
                try:
                    _validar_sem_reparse(path, rotulo="rollback principal")
                except (OSError, ValueError):
                    return False
                return True

            def _falha(mensagem: str,
                       id_destino: tuple[int, int] | None) -> bool:
                nonlocal publicados_principais
                publicados_principais = (
                    list(nomes_arquivos)
                    if id_destino is not None and id_destino[1]
                    and id_destino == principal_identidade else [])
                rollback_erros.append(mensagem)
                if str(destino_original) not in alvos_nao_revertidos:
                    alvos_nao_revertidos.append(str(destino_original))
                return True

            def _falha_interrupcao(mensagem: str) -> bool:
                # Interrupcao capturavel na inspecao/verificacao nao escapa
                # sem relatorio: nao tenta mover nada depois dela, apenas
                # reinspeciona (best-effort) para listar o que de fato
                # ficou publicado e declara parcial com os residuos reais
                # preservados pelo cleanup (staging/journal/destino).
                try:
                    _id_staging, id_destino = _ids()
                except BaseException:
                    id_destino = None
                return _falha(mensagem, id_destino)

            try:
                id_staging, id_destino = _ids()
            except KeyboardInterrupt as re:
                return _falha_interrupcao(
                    f"rename reverso: inspecao {type(re).__name__}")
            except OSError as re:
                return _falha(
                    f"rename reverso: inspecao {type(re).__name__}", None)
            if ((id_staging is not None and not id_staging[1])
                    or (id_destino is not None and not id_destino[1])):
                return _falha(
                    "rename reverso: identidade atual indisponivel",
                    id_destino)
            if (id_staging == principal_identidade and id_destino is None
                    and _seguro(staging)):
                publicados_principais = []
                return False
            if id_destino == principal_identidade and id_staging is None:
                publicados_principais = list(nomes_arquivos)
                try:
                    # Reinspeciona imediatamente antes de mover: se o
                    # estado mudou, nao tocar em arvore desconhecida.
                    id_staging, id_destino = _ids()
                    if (id_staging is not None
                            or id_destino != principal_identidade
                            or not _seguro(destino_original)
                            or not _ancestrais_seguros(staging)):
                        raise OSError(
                            "estado principal mudou/tipo inseguro")
                    _rename_sem_substituir(destino_original, staging)
                except BaseException as re:
                    try:
                        id_staging, id_destino = _ids()
                    except KeyboardInterrupt:
                        return _falha_interrupcao(
                            "rename reverso: inspecao apos "
                            f"{type(re).__name__}: KeyboardInterrupt")
                    except OSError:
                        return _falha(
                            "rename reverso: inspecao apos "
                            f"{type(re).__name__}", None)
                    if (id_staging == principal_identidade
                            and id_destino is None and _seguro(staging)):
                        publicados_principais = []
                        return False
                    return _falha(
                        f"rename reverso: {type(re).__name__}", id_destino)
                try:
                    id_staging, id_destino = _ids()
                except KeyboardInterrupt as re:
                    return _falha_interrupcao(
                        f"rename reverso: verificacao {type(re).__name__}")
                except OSError as re:
                    return _falha(
                        f"rename reverso: verificacao {type(re).__name__}",
                        None)
                if (id_staging == principal_identidade
                        and id_destino is None and _seguro(staging)):
                    publicados_principais = []
                    return False
                return _falha(
                    "rename reverso: verificacao divergiu", id_destino)
            return _falha(
                "rename reverso: estado principal incerto/colisao",
                id_destino)

        try:
            # Prepare TODO o diario de reversao antes da primeira escrita
            # publicada. Os originais ficam em arquivos irmaos no mesmo
            # volume; um erro nesta fase tambem percorre o rollback abaixo.
            if modo_publicacao != "rename_atomico":
                for rel in nomes_arquivos:
                    partes = _validar_caminho_membro(rel)
                    _criar_dir_seguro(destino_original, partes[:-1],
                                      rotulo="publicacao",
                                      criados=criados_publicacao)
                    target = _caminho_membro_em(destino_original, rel)
                    _verificar_contencao_real(destino_original, target,
                                              "publicacao")
                    _preparar_alvo(target, ops_principais)
            for membro, alvo, _registros, _eh_db, sides in alvos_ext_plano:
                for target_ext in [alvo] + [
                        Path(str(alvo) + suf) for suf in sides]:
                    _garantir_diretorio(
                        target_ext.parent, rotulo="publicacao externa",
                        criados=criados_publicacao)
                    _validar_sem_reparse(target_ext.parent,
                                          rotulo="publicacao externa")
                    _preparar_alvo(target_ext, ops_externos)
            if modo_publicacao == "rename_atomico":
                # F4: identidade/intencao ANTES do rename. Um sinal pode
                # chegar depois que o syscall efetiva a publicacao e antes
                # de qualquer flag em memoria; o rollback inspeciona o
                # estado real e so move a arvore com esta identidade.
                # So a identidade capturada na criacao prova a arvore;
                # recaptura tardia poderia adotar staging substituido.
                principal_identidade = staging_identidade
                principal_intencao = True
                if principal_identidade is None or not principal_identidade[1]:
                    raise ValueError(
                        "filesystem nao informa identidade do staging")
                if journal_identidade is None or not journal_identidade[1]:
                    raise ValueError(
                        "filesystem nao informa identidade do journal")
                _id_staging_atual = _identidade(staging)
                if not _id_staging_atual[1] or _id_staging_atual != principal_identidade:
                    raise ValueError("staging substituido antes da publicacao")
                _validar_sem_reparse(staging, rotulo="publicacao")
                _escrever_journal(
                    "publicacao-principal.json",
                    json.dumps({
                        "destino": str(destino_original),
                        "staging": str(staging),
                        "identidade_staging": principal_identidade,
                        "arquivos": nomes_arquivos}), exclusivo=True)
                # Troca de staging/journal durante a escrita da intencao
                # aborta antes do rename; nada alheio e publicado/apagado.
                _id_staging_atual = _identidade(staging)
                if not _id_staging_atual[1] or _id_staging_atual != principal_identidade:
                    raise ValueError("staging substituido antes da publicacao")
                _validar_sem_reparse(staging, rotulo="publicacao")
                _validar_journal()
                # O helper falha se o nome ja existe em qualquer
                # plataforma suportada; nunca substituir um destino
                # criado entre preflight/lexists e a primitiva.
                if os.path.lexists(destino_original):
                    raise ValueError("destino apareceu antes da publicacao")
                _rename_sem_substituir(staging, destino_original)
                publicados_principais = list(nomes_arquivos)
            else:
                for rel in nomes_arquivos:
                    src = _caminho_membro_em(staging, rel)
                    target = _caminho_membro_em(destino_original, rel)
                    os.replace(src, target)
                    publicados_principais.append(rel)

            for membro, alvo, _registros, _eh_db, sides in alvos_ext_plano:
                fontes: list[tuple[Path, Path]] = [
                    (alvo, _caminho_membro_em(destino_original, membro))]
                for suf in sides:
                    fontes.append((
                        Path(str(alvo) + suf),
                        _caminho_membro_em(destino_original,
                                           membro + suf)))
                for target_ext, source in fontes:
                    fd_tmp, tmp_ext = tempfile.mkstemp(
                        prefix=".restore-ext-",
                        dir=str(target_ext.parent))
                    os.close(fd_tmp)
                    try:
                        shutil.copyfile(source, tmp_ext)
                        os.replace(tmp_ext, target_ext)
                    finally:
                        if os.path.lexists(tmp_ext):
                            try:
                                os.unlink(tmp_ext)
                            except OSError:
                                pass
                externos_publicados.append(
                    {"arquivo": membro, "destino": str(alvo)})
            estado_publicacao = "publicado"
        except BaseException as e:
            # Segurança de ciclo de vida: tambem interrompimentos e erros
            # inesperados desfazem a publicacao. Erros de programacao e
            # SystemExit voltam ao chamador DEPOIS do rollback/finally.
            if not isinstance(e, (ValueError, OSError, shutil.Error,
                                  KeyboardInterrupt)):
                propagar = e
            erro = f"falha na publicacao: {type(e).__name__}: {e}"
            rb_ext = _rollback_ops(ops_externos)
            rb_pri = _rollback_ops(ops_principais)
            rollback_erros.extend(rb_ext)
            rollback_erros.extend(rb_pri)
            publicados_principais = [
                rel for rel in publicados_principais
                if str(_caminho_membro_em(destino_original, rel))
                not in alvos_revertidos]
            externos_publicados = [
                item for item in externos_publicados
                if str(Path(item["destino"])) not in alvos_revertidos]
            try:
                rename_reverso_falhou = _rollback_principal()
            except KeyboardInterrupt:
                # Rede de seguranca: interrupcao em qualquer inspecao do
                # rollback principal (ex.: _seguro) vira parcial reportado,
                # com staging/journal/destino preservados pelo cleanup.
                rollback_erros.append("rename reverso: KeyboardInterrupt")
                if str(destino_original) not in alvos_nao_revertidos:
                    alvos_nao_revertidos.append(str(destino_original))
                rename_reverso_falhou = True
            for d in reversed(criados_publicacao):
                try:
                    d.rmdir()
                except KeyboardInterrupt:
                    rollback_erros.append(
                        "rollback: KeyboardInterrupt ao remover diretorio")
                    break
                except OSError:
                    pass
            if not rb_pri and not rename_reverso_falhou:
                publicados_principais = []
            if not rb_ext:
                externos_publicados = []
            estado_publicacao = (
                "parcial" if (rollback_erros or rename_reverso_falhou)
                else "revertido")
    except (ValueError, OSError, sqlite3.Error, zipfile.BadZipFile, EOFError) as e:
        erro = str(e) or type(e).__name__
    finally:
        pode_descartar_originais = (
            not rollback_erros
            and estado_publicacao in ("publicado", "revertido"))

        def _cleanup_temp(path, identidade, rotulo, preservar):
            # So apaga arvore provada: identidade original conhecida
            # (st_ino != 0), igual a atual, diretorio regular sem reparse.
            # Desconhecida/diferente/reparse/falha de inspecao preserva e
            # reporta; preservar=True e a retencao intencional de material
            # de recuperacao (sem erro se a identidade for a conhecida).
            if path is None:
                return
            try:
                if not os.path.lexists(path):
                    return
                st = os.lstat(path)
            except (OSError, KeyboardInterrupt) as e:
                cleanup_erros.append(
                    f"{rotulo}: identidade indisponivel preservada "
                    f"({type(e).__name__})")
                return
            atual = (st.st_dev, st.st_ino)
            if (identidade is None or not identidade[1] or not atual[1]
                    or atual != identidade
                    or not stat.S_ISDIR(st.st_mode)
                    or _eh_reparse_st(st)):
                cleanup_erros.append(
                    f"{rotulo}: identidade incerta/inesperada preservada")
                return
            if preservar:
                return
            try:
                _validar_sem_reparse(path, rotulo=rotulo)
                st = os.lstat(path)
                if ((st.st_dev, st.st_ino) != identidade
                        or not stat.S_ISDIR(st.st_mode)
                        or _eh_reparse_st(st)):
                    cleanup_erros.append(
                        f"{rotulo}: identidade mudou, preservada")
                    return
                shutil.rmtree(path)
            except (OSError, ValueError, KeyboardInterrupt) as e:
                cleanup_erros.append(f"{rotulo}: {type(e).__name__}")

        # Parcial do rename principal preserva o staging (conhecido ou
        # nao) como material de recuperacao; parcial arquivo-a-arquivo
        # mantem o contrato antigo de limpar o staging conhecido.
        _cleanup_temp(
            staging, staging_identidade, "staging",
            preservar=(modo_publicacao == "rename_atomico"
                       and estado_publicacao == "parcial"))
        if pode_descartar_originais:
            for _target, bak in originais:
                if os.path.lexists(bak):
                    try:
                        bak.unlink()
                    except (OSError, KeyboardInterrupt) as e:
                        cleanup_erros.append(
                            f"original preservado {bak}: {type(e).__name__}")
        _cleanup_temp(
            journal, journal_identidade, "journal",
            preservar=(not pode_descartar_originais or bool(cleanup_erros)))
        if erro is not None and estado_publicacao != "publicado":
            for d in reversed(criados_pais):
                try:
                    d.rmdir()
                except (OSError, KeyboardInterrupt):
                    pass

    if propagar is not None:
        raise propagar
    limpeza = ("falhou" if cleanup_erros else
               "preservada_para_recuperacao" if rollback_erros else "ok")
    if cleanup_erros and erro is None:
        erro = "falha na limpeza apos publicacao; consulte estado_publicacao"
    if erro is not None:
        extra = {
            "modo_publicacao": modo_publicacao,
            "estado_publicacao": estado_publicacao,
            "arquivos_publicados": publicados_principais,
            "externos_restaurados": externos_publicados,
            "externos_no_destino": [
                m for m in externos_membros if m in publicados_principais],
            "alvos_nao_revertidos": alvos_nao_revertidos,
            "limpeza": limpeza,
        }
        if rollback_erros:
            extra["erro_rollback"] = rollback_erros
        if cleanup_erros:
            extra["erro_limpeza"] = cleanup_erros
        if staging is not None and os.path.lexists(staging):
            extra["staging_recuperacao"] = str(staging)
        if journal is not None and os.path.lexists(journal):
            extra["journal_recuperacao"] = str(journal)
        extra["originais_preservados"] = [
            {"destino": str(t), "backup": str(b)}
            for t, b in originais if b.exists()]
        return _emitir_erro(erro, **extra)

    instrucao = None
    if externos_membros:
        instrucao = ("externos restaurados dentro do destino; reapontar "
                     "MUSE_RESPONSES_DB/--extra-file/--extra-db para "
                     "<destino>/<arquivo>; copia externa controlada por "
                     "--restaurar-externo MEMBRO=CAMINHO")
    print(json.dumps({
        "ok": True,
        "destino": destino_original.name,
        "arquivos": len(arquivos),
        "sqlite": sqlite_status or "sem-db",
        "esperados": esperado,
        "externos": externos_manifest,
        "instrucao_externos": instrucao,
        "restaurados_na_origem":
            [e["arquivo"] for e in externos_publicados] or None,
        "externos_restaurados": externos_publicados,
        "externos_recusados": [],
        "externos_nao_mapeados": [
            m for m in externos_membros if m not in mapa_externos],
        "externos_no_destino": externos_membros,
        "modo_publicacao": modo_publicacao,
        "estado_publicacao": estado_publicacao,
        "arquivos_publicados": publicados_principais,
        "avisos_backup": avisos_backup,
        "avisos_operacao": [],
        "limpeza": limpeza}))
    return 0


def cmd_verify(zpath: Path) -> int:
    try:
        manifest = _verificar_zip(zpath)
    except (ValueError, zipfile.BadZipFile, OSError, EOFError) as e:
        print(json.dumps({"ok": False, "erro": str(e),
                          "avisos_backup": [], "avisos_operacao": []}))
        return 1
    # P5.6: verify e SO checksum/tamanho contra o manifest — nao
    # roda quick_check nem reconta sqlite_linhas (papel do restore);
    # a saida declara isso para nao parecer validacao completa
    avisos_backup = list(manifest.get("avisos") or [])
    print(json.dumps({"ok": True,
                      "verificacao": "checksum_apenas",
                      "arquivos": len(manifest.get("files") or {}),
                      "label": manifest.get("label"),
                      "created_at": manifest.get("created_at"),
                      "avisos_backup": avisos_backup,
                      "avisos_operacao": []}))
    return 0


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--extra-file", type=Path, action="append", default=None,
                    help="arquivo de estado FORA do state dir, papel generico "
                         "(ex.: cookies); repetivel")
    ap.add_argument("--extra-db", type=Path, action="append", default=None,
                    help="arquivo externo declarado pelo operador como banco "
                         "SQLite (papel banco; raw gera aviso); repetivel")
    ap.add_argument("--verify", type=Path, default=None,
                    help="valida SO manifest+checksum/tamanho; NAO "
                         "roda quick_check nem reconta sqlite_linhas "
                         "(isso e papel do --restore; tabela >200000 "
                         "linhas e null nos dois lados)")
    ap.add_argument("--restore", type=Path, default=None)
    ap.add_argument("--into", type=Path, default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--restaurar-externo", action="append", default=None,
                    metavar="MEMBRO=CAMINHO",
                    help="autoriza explicitamente escrever UM membro externo "
                         "em CAMINHO local (repetivel); origem do manifest "
                         "nunca e destino implicito")
    ap.add_argument("--sobrescrever-externos", action="store_true",
                    help="permite sobrescrever destino de externo mapeado "
                         "(opt-in separado; --force do principal nao implica)")
    ap.add_argument("--servico-parado", action="store_true",
                    help="confirmacao operacional obrigatoria para restaurar "
                         "SQLite externo mapeado; pare o servico antes")
    ap.add_argument("--restaurar-externos-na-origem",
                    action="store_true",
                    help="REMOVIDA: nao grava na origem do manifest; migre "
                         "para --restaurar-externo MEMBRO=CAMINHO")
    args = ap.parse_args(argv)
    # P5.8/A02: erros operacionais conhecidos viram JSON {ok:false, erro}
    # e exit 1, nunca traceback; nao mascara erro de programacao.
    try:
        if args.restore is not None:
            if args.into is None:
                print(json.dumps({"ok": False,
                                  "erro": "--restore exige --into"}))
                return 1
            return cmd_restore(
                args.restore, args.into, args.force,
                args.restaurar_externos_na_origem,
                restaurar_externos=args.restaurar_externo,
                sobrescrever_externos=args.sobrescrever_externos,
                servico_parado=args.servico_parado)
        if args.verify is not None:
            return cmd_verify(args.verify)
        return cmd_backup(args.state_dir or _estado_padrao(),
                          args.out or Path.cwd(), args.label,
                          args.extra_file, extras_db=args.extra_db)
    except (ValueError, OSError, zipfile.BadZipFile, sqlite3.Error, EOFError) as e:
        print(json.dumps({"ok": False, "erro": str(e)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
