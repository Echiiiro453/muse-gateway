"""Store persistente de previous_response_id (SQLite).

Por que existe: o store em memoria do bridge Responses morria no
restart do gateway (queda de energia/internet, deploy) e o Codex
recebia 400 em previous_response_id, quebrando a continuidade da
thread mesmo com as sessoes Muse vivas em cache de disco. Persistir
o history convertido em SQLite faz o id de antes da queda continuar
valendo depois dela, com a MESMA politica do store antigo: FIFO de
200 entradas, teto de 2MB (por payload e no total) e TTL de 1h.

E so um atalho pra cliente incremental: falha de disco aqui NUNCA pode
derrubar um turno, entao put/get degradam pra False/None com log em
vez de levantar. Recuperacao CONSERVADORA (P01): quarentena
(.corrupt-<ts>) so para erro com marcador de corrupcao/schema real —
lock, acesso negado e I/O (OperationalError herda de DatabaseError!)
NAO provam corrupcao e degradam com o banco saudavel no lugar; o
fallback destrutivo (unlink na quarentena falha) foi removido: o
arquivo velho e movido pra .corrupt-<ts>, nunca apagado (pode ser a
unica pista da queda), e db/-wal/-shm sao movidos como conjunto.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

MAX_ENTRIES = 200
MAX_BYTES = 2 * 1024 * 1024
TTL_S = 3600


def _log(msg: str) -> None:
    print(f"[resilience] {msg}", flush=True)


def default_db_path() -> Path:
    """Onde o DB mora: MUSE_RESPONSES_DB, senao o state dir do repo.

    Segue o padrao de server._state_file (MUSE_STATE_DIR ou a raiz do
    repo, ao lado de sessions.json) pra o Docker com volume de estado
    persistir o store junto com o resto, sem config nova.
    """
    env = (os.environ.get("MUSE_RESPONSES_DB") or "").strip()
    if env:
        return Path(env)
    base = (os.environ.get("MUSE_STATE_DIR") or "").strip()
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root / "responses_store.db"


class ResponseStore:
    """response_id -> messages (history convertido), em SQLite/WAL.

    WAL + synchronous=FULL: o cenario alvo e queda de energia, entao o
    write precisa estar no disco quando o put retorna (custo: 1 write
    por round, desprezivel perto do turno). check_same_thread=False +
    lock porque o bridge chama do caminho async e de threads do pool.
    """

    def __init__(self, path=None, max_entries: int = MAX_ENTRIES,
                 max_bytes: int = MAX_BYTES, ttl_s: float = TTL_S):
        self.path = Path(path) if path is not None else default_db_path()
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.ttl_s = ttl_s
        self._lock = threading.RLock()
        self._recreated = False  # quarentena/recriacao: uma vez so
        # P01: diagnostico do motivo de store morto (conn=None) —
        # put/get degradam em silencio; a causa fica aqui e no log.
        self.degraded_reason: str | None = None
        self._conn = self._open()

    # ---------- abertura / recuperacao ----------

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            # busy_timeout: se um dia houver mais de um processo tocando
            # este DB (multi-worker, script externo), espera em vez de
            # tomar "database is locked" e degradar o atalho.
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS responses ("
                " seq INTEGER PRIMARY KEY AUTOINCREMENT,"
                " response_id TEXT NOT NULL UNIQUE,"
                " ts REAL NOT NULL,"
                " size INTEGER NOT NULL,"
                " payload TEXT NOT NULL)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_responses_ts "
                "ON responses(ts)")
            conn.commit()
        except Exception:
            conn.close()
            raise
        return conn

    def _open(self):
        """Abre o DB separando CORRUPCAO de INDISPONIBILIDADE (P01).

        - DatabaseError com marcador de corrupcao/schema ("not a
          database", "malformed", "file is encrypted", schema ausente)
          = quarentena (.corrupt-<ts>, evidencia preservada) + recria 1x.
        - Qualquer OUTRO sqlite3.DatabaseError — OperationalError de
          lock ("database is locked"), acesso negado, disco indisponivel
          ("disk I/O error", "unable to open database file") — NAO prova
          corrupcao: OperationalError HERDA de DatabaseError, e o
          caminho antigo mandava um banco SAUDAVEL pra quarentena por
          um lock momentaneo. Degrada: conn=None faz put/get
          devolverem False/None e o turno segue normal.
        - OSError (antivirus segurando o arquivo, permissao momentanea,
          rede sumindo) idem: degrada sem quarentena.
        """
        try:
            return self._connect()
        except sqlite3.DatabaseError as e:
            if self._is_schema_error(e):
                _log(f"responses_store.db corrompido/schema incompativel "
                     f"({e!r}); quarentena e recriando")
                return self._quarantine_and_reconnect()
            self.degraded_reason = repr(e)[:200]
            _log(f"responses_store.db indisponivel ({e!r}); degradando "
                 "sem quarentena (lock/acesso/IO nao provam corrupcao; "
                 "arquivo preservado no lugar)")
            return None
        except OSError as e:
            self.degraded_reason = repr(e)[:200]
            _log(f"responses_store.db inacessivel ({e!r}); "
                 "degradando sem quarentena (arquivo preservado)")
            return None

    def _quarantine_and_reconnect(self):
        """Move o CONJUNTO db/wal/shm pra .corrupt-<ts> e recria (P01).

        db, -wal e -shm sao um conjunto: mover so o db deixaria um WAL
        orfao colado no banco recriado. Falha de I/O em QUALQUER parte
        aborta a quarentena inteira — o fallback destrutivo (unlink do
        arquivo que nao moveu) foi REMOVIDO: evidencia nunca e apagada,
        o que ja saiu segue preservado como .corrupt-*, o resto fica no
        lugar e o store degrada com diagnostico (degraded_reason).

        A reconexao pos-quarentena tambem pode falhar (disco cheio,
        permissao): nunca levanta pro construtor/chamador — store
        morto (conn=None) com log, put/get devolvem False/None.
        """
        self._recreated = True
        stamp = time.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
        conjunto = [Path(str(self.path) + sfx) for sfx in ("", "-wal", "-shm")]
        conjunto = [f for f in conjunto if f.exists()]
        movidos = []
        for f in conjunto:
            try:
                os.replace(f, Path(str(f) + f".corrupt-{stamp}"))
                movidos.append(f.name)
            except OSError as e:
                # P01: nada de unlink — o arquivo corrompido/velho e a
                # unica pista da queda e fica onde esta.
                self.degraded_reason = (
                    f"quarentena abortada movendo {f.name}: {e!r} "
                    f"(movidos: {movidos or 'nenhum'}; evidencia "
                    "preservada no lugar)")
                _log(f"responses_store.db quarentena INCOMPLETA: "
                     f"{self.degraded_reason}; degradando sem recriar")
                return None
        try:
            return self._connect()
        except Exception as e:
            self.degraded_reason = f"recriacao pos-quarentena falhou: {e!r}"
            _log(f"responses_store.db nao recriou ({e!r}); "
                 "degradando (store morto)")
            return None

    @staticmethod
    def _is_schema_error(e: BaseException) -> bool:
        if not isinstance(e, sqlite3.DatabaseError):
            return False
        msg = str(e).lower()
        return any(marker in msg for marker in (
            "no such table", "no such column", "has no column",
            "malformed", "not a database", "file is encrypted"))

    def _recreate_once(self) -> bool:
        """Schema pre-existente incompativel: quarentena + recria 1x.

        Sem isto, put/get falhariam para sempre num DB cujo schema
        nao casa com o codigo (CREATE IF NOT EXISTS nao corrige).
        """
        if self._recreated:
            return False
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        self._conn = self._quarantine_and_reconnect()
        return self._conn is not None

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    # ---------- politica (FIFO / teto / TTL) ----------

    def _purge_expired(self, now: float) -> None:
        # mesmo criterio do store em memoria: expira se idade > TTL
        self._conn.execute("DELETE FROM responses WHERE ts < ?",
                           (now - self.ttl_s,))

    def _evict_fifo(self, response_id="") -> None:
        """FIFO ate caber nos tetos de entradas e de bytes totais."""
        while True:
            count, total = self._conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM responses"
            ).fetchone()
            if count <= self.max_entries and total <= self.max_bytes:
                return
            # seq = ordem de insercao; re-put apaga e reinsere, entao
            # vai pro fim da fila igual ao OrderedDict antigo
            if response_id.startswith("resp_") and len(response_id) == 54:
                # Under pressure, discard older snapshots of this chain
                # before evicting the last usable ID of another conversation.
                removed = self._conn.execute(
                    "DELETE FROM responses WHERE seq = (SELECT MIN(seq) FROM responses "
                    "WHERE substr(response_id,1,30)=? AND response_id<>?)",
                    (response_id[:30], response_id)).rowcount
                if removed:
                    continue
            self._conn.execute("DELETE FROM responses WHERE seq = (SELECT MIN(seq) FROM responses)")

    # ---------- API (contrato do store em memoria) ----------

    def put(self, response_id: str, messages: list,
            now: float | None = None) -> bool:
        """Guarda o history; False se grande demais ou disco falhou."""
        try:
            payload = json.dumps(messages, ensure_ascii=False)
        except Exception:
            return False
        size = len(payload.encode("utf-8"))
        if size > self.max_bytes:
            _log(f"history de {response_id} grande demais pro store "
                 f"({size} bytes); nao guardado")
            return False
        now = time.time() if now is None else now
        with self._lock:
            for attempt in (0, 1):
                if self._conn is None:
                    return False
                try:
                    self._purge_expired(now)
                    self._conn.execute(
                        "DELETE FROM responses WHERE response_id = ?",
                        (response_id,))
                    self._conn.execute(
                        "INSERT INTO responses "
                        "(response_id, ts, size, payload)"
                        " VALUES (?, ?, ?, ?)",
                        (response_id, now, size, payload))
                    self._evict_fifo(response_id)
                    self._conn.commit()
                    return True
                except Exception as e:
                    self._rollback_quiet()
                    if (attempt == 0 and self._is_schema_error(e)
                            and self._recreate_once()):
                        continue  # DB recriado: tenta uma vez mais
                    _log(f"falha gravando {response_id} no store: {e!r}")
                    return False
            return False

    def touch(self, response_id: str, now: float | None = None):
        """Renew only after owner validation; never revive expired history."""
        now = time.time() if now is None else now
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("UPDATE responses SET ts=? WHERE response_id=? AND ts>=?",
                                       (now, response_id, now - self.ttl_s))
                    self._conn.commit()
                except sqlite3.Error:
                    self._rollback_quiet()

    def get(self, response_id: str, now: float | None = None):
        """Messages guardadas ou None (desconhecido/expirado/falha).

        Retorna lista nova desserializada a cada chamada: o chamador
        pode mutar sem contaminar o store (o antigo fazia copia
        profunda via JSON na escrita; aqui a copia e na leitura).
        """
        now = time.time() if now is None else now
        row = None
        with self._lock:
            for attempt in (0, 1):
                if self._conn is None:
                    return None
                try:
                    self._purge_expired(now)
                    row = self._conn.execute(
                        "SELECT payload FROM responses "
                        "WHERE response_id = ?",
                        (response_id,)).fetchone()
                    self._conn.commit()
                    break
                except Exception as e:
                    self._rollback_quiet()
                    if (attempt == 0 and self._is_schema_error(e)
                            and self._recreate_once()):
                        continue
                    _log(f"falha lendo {response_id} do store: {e!r}")
                    return None
        if row is None:
            return None
        try:
            return json.loads(row[0])
        except Exception:
            # payload ilegivel nao pode virar 500: trata como expirado
            with self._lock:
                try:
                    self._conn.execute(
                        "DELETE FROM responses WHERE response_id = ?",
                        (response_id,))
                    self._conn.commit()
                except Exception:
                    self._rollback_quiet()
            return None

    def clear(self) -> None:
        with self._lock:
            if self._conn is None:
                return
            try:
                self._conn.execute("DELETE FROM responses")
                self._conn.commit()
            except Exception as e:
                self._rollback_quiet()
                _log(f"falha limpando o store: {e!r}")

    def __len__(self) -> int:
        with self._lock:
            if self._conn is None:
                return 0
            return self._conn.execute(
                "SELECT COUNT(*) FROM responses").fetchone()[0]

    def total_bytes(self) -> int:
        with self._lock:
            if self._conn is None:
                return 0
            return self._conn.execute(
                "SELECT COALESCE(SUM(size), 0) FROM responses"
            ).fetchone()[0]

    def _rollback_quiet(self) -> None:
        try:
            if self._conn is not None:
                self._conn.rollback()
        except Exception:
            pass
