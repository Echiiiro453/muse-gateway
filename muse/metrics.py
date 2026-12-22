"""Observabilidade do gateway (fase 3 do backlog): historico de
metricas, tripwire de drift de protocolo e watchdog interno.

Pecas:

1. MetricsHistory — JSONL rotativo no state dir (mesmo padrao do
   journal de resiliencia: append-only, rotacao por tamanho, falha de
   I/O NUNCA derruba o fluxo que registra). Dois tipos de registro:
   turn (fim de turno: duracao, ttft, outcome) e snapshot (pool,
   rescue, keepalive, media, protocolo, watchdog — tirado a cada probe
   do watchdog).
2. PROTOCOL_STATS/note_event — contador por nome de evento visto no
   parse do client + registro de eventos FORA do vocabulario conhecido
   (delta.*/task.*/client.*/media.*). O backend e reverse-engineered:
   se a muse renomear/sumir com um evento, aparece aqui ANTES de virar
   sintoma confuso (rescue looping, media 502).
3. watchdog_loop — probe barato (identity, sem geracao) a cada
   MUSE_WATCHDOG_S; N falhas consecutivas (MUSE_WATCHDOG_FAILS,
   default 3) = ALERTA: print alto + registro no historico. O probe
   interno cobre sessao/protocolo doente; o EXTERNO
   (scripts/watchdog.py + Scheduled Task) cobre processo travado
   (event loop bloqueado nao roda watchdog interno).

Tudo aqui e best-effort: nenhuma funcao levanta pro chamador.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections import deque
from pathlib import Path

# ---------- tripwire de drift de protocolo ----------

# Vocabulario conhecido (probes + codigo de parse). Prefixo novo no
# backend = entra em "desconhecidos" ate ser adicionado aqui de proposito.
# NOTA (muse M3 r-obs): RENAME dentro de prefixo conhecido
# (delta.text_append -> delta.texto_append) NAO entra em desconhecidos —
# o tripwire cobre prefixo NOVO e eventos de somimento via top_eventos.
# P09 (complemento do tripwire): nome novo DENTRO de prefixo conhecido
# agora tambem e visivel, em "novos_no_prefixo" (drift de familia sem
# virar desconhecido; mesmo teto anti-crescimento de _conta).
KNOWN_PREFIXES = ("delta.", "task.", "client.", "media.", "presence.",
                  "command.", "session.")
_MAX_EVENT_NAMES = 64  # teto anti-crecimento (payload adversario)
_MAX_EVENT_NAME_LEN = 64

PROTOCOL_STATS = {"total": 0, "eventos": {}, "desconhecidos": {},
                  "novos_no_prefixo": {},
                  "ultimo_desconhecido": None}


def _conta(ev: dict, name: str) -> None:
    """Incrementa `ev[name]` com teto de 64 nomes. muse M3 (r-obs): nome
    truncado a 64 chars antes de virar chave; com o teto CHEIO, o nome
    com menor contagem cede lugar ao NOVO (drift sempre entra — um cap
    cheio e estatico congelaria a deteccao depois do 64o nome)."""
    if len(name) > _MAX_EVENT_NAME_LEN:
        name = name[:_MAX_EVENT_NAME_LEN]
    if name in ev:
        ev[name] += 1
        return
    if len(ev) >= _MAX_EVENT_NAMES:
        del ev[min(ev, key=ev.get)]  # o NOVO nome fica visivel sempre
    ev[name] = 1


def note_event(name) -> None:
    """Conta um evento visto no parse; eventos fora do vocabulario
    conhecido vao para 'desconhecidos' (sinal de drift). Nunca levanta.
    """
    if not isinstance(name, str) or not name:
        return
    st = PROTOCOL_STATS
    st["total"] += 1
    _conta(st["eventos"], name)
    if name.startswith(KNOWN_PREFIXES):
        # P09: familia conhecida, nome possivelmente novo (rename do
        # backend). Nao e "desconhecido" (nao e familia nova), mas o
        # primeiro sighting precisa ficar visivel pra deteccao de drift.
        _conta(st["novos_no_prefixo"], name)
        return
    _conta(st["desconhecidos"], name)
    st["ultimo_desconhecido"] = {"event": name[:_MAX_EVENT_NAME_LEN],
                                 "ts": time.time()}


def protocol_summary() -> dict:
    """Resumo pro /healthz e snapshots: desconhecidos + top 8 eventos.
    Devolve COPIAS (muse baixa r-obs: caller que guarda/muta o retorno
    nao pode corromper o estado global)."""
    desc = dict(PROTOCOL_STATS["desconhecidos"])
    ev = dict(PROTOCOL_STATS["eventos"])
    top = sorted(ev.items(), key=lambda kv: -kv[1])[:8]
    return {"total": PROTOCOL_STATS["total"],
            "desconhecidos": desc,
            "novos_no_prefixo": dict(PROTOCOL_STATS["novos_no_prefixo"]),
            "ultimo_desconhecido": dict(PROTOCOL_STATS["ultimo_desconhecido"])
            if PROTOCOL_STATS["ultimo_desconhecido"] else None,
            "top_eventos": top}


# ---------- historico de metricas (JSONL rotativo) ----------


class MetricsHistory:
    """Append-only JSONL com rotacao por tamanho (.old). Falha de I/O
    vira print — o registrador (turno/probe) nunca derruba.

    muse M2 (r-obs): os ultimos `MEM_N` registros ficam tambem em
    memoria — tail() quase sempre le dali (O(1), zero I/O no event
    loop); o disco so e lido se a memoria esta vazia (primeira leitura
    apos restart). Retencao em disco: 2 geracoes de ~5MB (corrente +
    .old substituido) — ~12 dias em idle com snapshot a cada 120s.
    """

    MEM_N = 1000

    def __init__(self, path: Path, max_bytes: int = 5 * 1024 * 1024):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._mem: deque = deque(maxlen=self.MEM_N)
        # muse M2 (r-obs2): pre-carrega do disco — sem isso, o PRIMEIRO
        # append apos restart sombreava todo o historico em disco (tail
        # com mem nao-vazia nunca caia no fallback) e `truncado` mentia
        # false. Leitura sincrona no boot (lifespan), nao e hot path.
        try:
            self._mem.extend(self._tail_disk(self.MEM_N))
        except Exception as e:
            print(f"[metrics] pre-carga do historico falhou: {e!r}",
                  flush=True)

    def append(self, rec: dict) -> bool:
        if isinstance(rec, dict):
            self._mem.append(rec)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if (self.path.exists()
                    and self.path.stat().st_size > self.max_bytes):
                old = self.path.with_suffix(self.path.suffix + ".old")
                os.replace(self.path, old)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=True,
                                   default=str) + "\n")
            return True
        except Exception as e:
            print(f"[metrics] falha no historico: {e!r}", flush=True)
            return False

    def tail(self, n: int = 100) -> list[dict]:
        """Ultimos n registros (leitura resiliente: linha corrompida
        e pulada; nao-dict e filtrado — muse M2). muse B1 (r-obs2):
        n <= 0 (ou nao-inteiro truncando pra 0) devolve [] — o slice
        [-0:] devolvia a lista INTEIRA. Se chamado pelo endpoint, rodar
        via asyncio.to_thread quando o fallback a disco pode acontecer
        (arquivo ate 5MB)."""
        n = max(0, int(n))
        if not n:
            return []
        if self._mem:
            return list(self._mem)[-n:]
        return self._tail_disk(n)

    def _tail_disk(self, n: int = 100) -> list[dict]:
        n = max(0, int(n))
        if not n:
            return []
        out: list[dict] = []
        try:
            with self.path.open("r", encoding="utf-8",
                                errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(rec, dict):
                        out.append(rec)
        except FileNotFoundError:
            return []
        except Exception as e:
            print(f"[metrics] falha lendo historico: {e!r}", flush=True)
            return out
        return out[-n:]

    @property
    def mem_cheia(self) -> bool:
        """True quando a janela em memoria esta saturada — agregados
        do /metrics sobre a mem podem estar truncados (flag pro caller)."""
        return len(self._mem) >= self.MEM_N


# ---------- watchdog interno ----------

# Marcador visivel de alerta: o log so ajuda quem esta com o terminal
# aberto; um arquivo no state dir sobra para o usuario. 401 = sessao
# Muse (cookies) rejeitada: instrucao de re-export; outro erro:
# alerta generico. Marcadores somem no primeiro probe ok.
MARKER_ALERTA = "WATCHDOG-ALERTA.txt"
MARKER_SESSAO = "SESSAO-EXPIRADA.txt"
_MARKERS = (MARKER_ALERTA, MARKER_SESSAO)
_INSTR_SESSAO_401 = (
    "A sessao Muse foi rejeitada com 401 (cookies expirados ou invalidos).\n"
    "Re-exporte os cookies da conta Muse (formato Netscape) sobre o\n"
    "arquivo de cookies do gateway e reinicie o gateway (tarefa\n"
    "agendada ou iniciar_gateway.bat). Este arquivo some sozinho quando\n"
    "a sessao volta a responder.\n")
# P03: 403 nao e "expirado" — pode ser permissao ou estado da conta
# (ban/limite); instrucao propria em vez de mandar re-exportar cego.
_INSTR_SESSAO_403 = (
    "A sessao Muse foi rejeitada com 403 (permissao ou estado da conta —\n"
    "nao necessariamente cookies expirados). Verifique o estado da conta\n"
    "no navegador (ban, limites de uso) antes de re-exportar cookies;\n"
    "se os cookies realmente expirarem, re-exporte sobre o arquivo do\n"
    "gateway e reinicie. Este arquivo some sozinho quando a sessao volta\n"
    "a responder.\n")

# Sinal observado FORA do probe: 401/403 em qualquer chamada de API
# (keepalive, presence, prewarm, turno). O probe pode ver TimeoutError
# (conexao pendurada pos-401) e nunca ver o 401 no texto do erro —
# achado em campo 21/12: sessao morta gerou WATCHDOG-ALERTA.txt
# generico em vez de SESSAO-EXPIRADA.txt. O marcador de sessao cruza
# este sinal mesmo assim (janela: rejeicao recente basta).
# P03: categoria explícita (401 expirou x 403 permissao/estado de
# conta — instrucao de marcador diferente) e janela em time.monotonic
# (duracao entre observacoes; wall clock salta com NTP e uma janela de
# 900s mediria errado).
AUTH_REJEITADA = {"ultimo_ts": 0.0, "ultimo_status": None}
AUTH_REJEITADA_JANELA_S = 900.0


def note_auth_rejected(status=None, now=None):
    """Registra 401/403 observado fora do watchdog (client._api).

    `status` guarda a categoria (401 x 403) pra instrucao do marcador;
    `now` segue aceito pra testes — agora em relogio MONOTONICO por
    padrao (janela de duracao)."""
    AUTH_REJEITADA["ultimo_ts"] = (time.monotonic() if now is None
                                   else float(now))
    if status in (401, 403):
        AUTH_REJEITADA["ultimo_status"] = status


def note_auth_ok():
    """Sucesso autenticado observado (2xx em API protegida, renew de
    cookies OK): limpa o sinal de rejeicao EXPLICITAMENTE (P03) — um
    erro posterior dentro da janela nao herda classificacao antiga
    sem evidencia propria."""
    AUTH_REJEITADA["ultimo_ts"] = 0.0
    AUTH_REJEITADA["ultimo_status"] = None


def _auth_recente() -> bool:
    """Rejeicao de auth observada dentro da janela (relogio monotonic)."""
    ultimo = AUTH_REJEITADA["ultimo_ts"]
    # Zero significa sinal ausente/limpo, nao uma rejeicao no boot.
    # Em runners recem-iniciados monotonic() ainda pode ser < 900s.
    return ultimo > 0 and \
        0 <= time.monotonic() - ultimo < AUTH_REJEITADA_JANELA_S


def _marker_dir() -> Path:
    d = os.environ.get("MUSE_STATE_DIR")
    if not d:
        d = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "muse-gateway"
    return Path(d)


def _escrever_marker(nome: str, err: str) -> None:
    try:
        d = _marker_dir()
        d.mkdir(parents=True, exist_ok=True)
        instr = ""
        if nome == MARKER_SESSAO:
            # P03: 401 e 403 tem instrucoes diferentes (expirou x
            # permissao/estado de conta)
            instr = (_INSTR_SESSAO_403
                     if AUTH_REJEITADA.get("ultimo_status") == 403
                     else _INSTR_SESSAO_401)
        (d / nome).write_text(
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} — probe falhou: {err}\n"
            + instr,
            encoding="utf-8")
        # P03: o marcador e o estado ATUAL — escrever um tipo remove o
        # outro (dois marcadores contraditorios em disco confundem o
        # operador sobre qual alerta esta valendo).
        outro = MARKER_ALERTA if nome == MARKER_SESSAO else MARKER_SESSAO
        try:
            (d / outro).unlink()
        except OSError:
            pass
    except OSError:
        pass  # best-effort: sem I/O de marker, o fluxo segue


def _limpar_markers() -> None:
    for nome in _MARKERS:
        try:
            (_marker_dir() / nome).unlink()
        except OSError:
            pass


# Contadores expostos no /healthz ("watchdog") e nos snapshots.
# P03: ultimo_probe_busy distingue probe ok REAL (identity respondeu —
# prova de recovery, apaga marcador) de probe ok POR POOL OCUPADO
# (turnos legitimos em curso — NAO apaga evidencia de auth).
WATCHDOG = {"probes": 0, "falhas_consecutivas": 0, "alertas": 0,
            "ultimo_ok_ts": None, "ultimo_erro": None,
            "ultimo_probe_busy": False}


# P09 (observabilidade): separacao de tempos por fase — espera de POOL
# vs resposta do BACKEND. O /healthz amostro a cada probe (deploy,
# watchdog interno, monitor) e a rodada nova de geracao amostra a
# espera de pool. So numeros (ms): nenhum conteudo de conversa.
TIMING = {"samples": 0, "pool_wait_ms": 0.0, "backend_ms": 0.0,
          "pool_wait_ms_max": 0.0, "backend_ms_max": 0.0,
          "pool_wait_ms_ultimo": None, "backend_ms_ultimo": None}


def note_phase_timing(pool_wait_ms: float | None = None,
                      backend_ms: float | None = None) -> None:
    """Amostra tempos de fase em ms. pool_wait_ms presente abre amostra
    nova; backend_ms pode ser amostrado junto ou depois (probe)."""
    if pool_wait_ms is not None:
        TIMING["samples"] += 1
        TIMING["pool_wait_ms"] += pool_wait_ms
        TIMING["pool_wait_ms_max"] = max(TIMING["pool_wait_ms_max"],
                                         pool_wait_ms)
        TIMING["pool_wait_ms_ultimo"] = round(pool_wait_ms, 1)
    if backend_ms is not None:
        TIMING["backend_ms"] += backend_ms
        TIMING["backend_ms_max"] = max(TIMING["backend_ms_max"], backend_ms)
        TIMING["backend_ms_ultimo"] = round(backend_ms, 1)


def timing_summary() -> dict:
    """Medias/maximos por amostra (copia, sem exposer o dict mutavel)."""
    n = TIMING["samples"]
    return {**TIMING,
            "pool_wait_ms_media":
                round(TIMING["pool_wait_ms"] / n, 1) if n else None,
            "backend_ms_media":
                round(TIMING["backend_ms"] / n, 1) if n else None}


# P09 (sanitizacao): mensagens de excecao NAO podem levar segredo pra
# superficie compartilhavel (/healthz, /readyz, logs de script). Rodadas
# longas de token (valores de cookie, credenciais) sao redigidas; texto
# curto legitimo de diagnostico (vm_id, portas, contagens) passa.
_TOKEN_RUN_RE = re.compile(r"[A-Za-z0-9_+\-/=]{40,}")


def sanitize_exc(msg) -> str:
    return _TOKEN_RUN_RE.sub("[redacted]", str(msg or ""))


async def _probe_once(probe, timeout: float | None = None) -> tuple[
        bool, str | None, float]:
    """Roda um probe com teto de tempo proprio (muse M4 r-obs: sem
    teto externo, um pool saturado/conexao presa pendurava o loop do
    watchdog — probes e snapshots paravam ate liberar). Probe
    levantando (incl. TimeoutError do teto) e falha contada.
    Nunca levanta (exceto CancelledError).

    r-obs3: asyncio.timeout (3.11+) em vez de wait_for — wait_for tem
    race de cancelamento ate o 3.11 (GH-86296): cancelamento externo
    durante a janela do timeout pode ser ENGOLIDO e a task do watchdog
    volta pro while True sem nunca morrer (hang eterno do
    `await tarefa`; travou o job windows-3.11 do CI nos runs 69/70).
    asyncio.timeout trata cancelamento externo e timeout com o mesmo
    mecanismo sane (o wait_for do 3.12 foi reescrito sobre ele).
    """
    t0 = time.monotonic()
    try:
        coro = probe()
        if timeout is not None:
            async with asyncio.timeout(timeout):
                ok = bool(await coro)
        else:
            ok = bool(await coro)
        err = None if ok else "probe devolveu falso"
    except asyncio.CancelledError:
        raise
    except Exception as e:
        ok, err = False, repr(e)[:200]
    return ok, err, round((time.monotonic() - t0) * 1000)


async def watchdog_loop(probe, history: MetricsHistory | None,
                        snapshot_fn=None, interval: float | None = None,
                        max_fails: int | None = None) -> None:
    """Probe periodico (identity — barato, sem geracao) + snapshot no
    historico. Dorme PRIMEIRO: o startup ja exercita a sessao (prewarm/
    token), o probe importa na escala de minutos.

    N falhas CONSECUTIVAS (default 3) = alerta: print alto + registro
    "watchdog_alerta" no historico. O alerta dispara uma vez por rajada
    (na probe N, nao a cada falha seguinte) e o contador zera no
    primeiro ok. CancelledError encerra limpo (shutdown do lifespan).
    """
    if interval is None:
        # Env invalida/nao-finita/<=0 nao pode matar o watchdog na
        # partida: cai no default, igual ao probe_timeout abaixo.
        try:
            interval = float(os.environ.get("MUSE_WATCHDOG_S", "120"))
        except (TypeError, ValueError):
            interval = 120.0
        if not math.isfinite(interval) or interval <= 0:
            interval = 120.0
    elif not math.isfinite(interval):
        interval = 120.0
    elif interval <= 0:
        return  # desligado explicito pelo chamador
    if max_fails is None:
        try:
            max_fails = max(1, int(os.environ.get("MUSE_WATCHDOG_FAILS",
                                                  "3")))
        except ValueError:
            max_fails = 3
    try:
        probe_timeout = float(os.environ.get("MUSE_WATCHDOG_TIMEOUT_S",
                                             "30") or 0)
        # muse B2 (r-obs2): negativo = todo probe falha (alerta falso
        # permanente); inf/nan = o teto se desliga silenciosamente
        if not (probe_timeout >= 0 and math.isfinite(probe_timeout)):
            probe_timeout = 30.0
    except ValueError:
        probe_timeout = 30.0
    while True:
        await asyncio.sleep(interval)
        ok, err, dur_ms = await _probe_once(
            probe, timeout=probe_timeout or None)
        wd = WATCHDOG
        wd["probes"] += 1
        rec = {"ev": "snapshot", "ts": time.time(), "probe_ok": ok,
               "probe_ms": dur_ms, "erro": err}
        if ok:
            havia_falha = wd["falhas_consecutivas"] > 0
            busy = bool(wd.get("ultimo_probe_busy"))
            wd["falhas_consecutivas"] = 0
            wd["ultimo_ok_ts"] = time.time()
            wd["ultimo_erro"] = None
            wd["ultimo_probe_busy"] = False
            # P03: limpeza em recovery CONFIRMADO, inclusive pos-restart
            # (o contador em memoria comeca zerado e a condicao antiga
            # `havia_falha` deixava marcador velho da execucao anterior
            # para sempre no disco). Probe ok REAL = identity respondeu
            # = recovery provado. Probe ok POR POOL OCUPADO nao e prova
            # de recovery — nao apaga evidencia de auth (janela segue).
            if not busy:
                _limpar_markers()
        else:
            wd["falhas_consecutivas"] += 1
            wd["ultimo_erro"] = err
            erro_txt = str(err) or ""
            auth_recente = _auth_recente()
            if wd["falhas_consecutivas"] == max_fails:
                wd["alertas"] += 1
                print(f"[{_now()}] [watchdog] *** ALERTA *** probe falhou "
                      f"{max_fails}x consecutivas: {err}", flush=True)
                sessao = ("401" in erro_txt or "403" in erro_txt
                          or auth_recente)
                wd["marker_atual"] = MARKER_SESSAO if sessao \
                    else MARKER_ALERTA
                _escrever_marker(wd["marker_atual"], erro_txt)
                rec["ev"] = "watchdog_alerta"
                rec["falhas_consecutivas"] = wd["falhas_consecutivas"]
            elif wd["falhas_consecutivas"] > max_fails and auth_recente:
                # P03: auth aparecendo DEPOIS do alerta generico (ex.:
                # probe caiu por rede, o 401 so apareceu no log do
                # client depois) PROMOVE o marcador no mesmo episodio —
                # anti-spam: so reescreve se o atual nao e o de sessao.
                if wd.get("marker_atual") != MARKER_SESSAO:
                    wd["marker_atual"] = MARKER_SESSAO
                    _escrever_marker(MARKER_SESSAO, erro_txt)
        if snapshot_fn is not None:
            try:
                rec["stats"] = snapshot_fn()
            except Exception as e:
                rec["stats_err"] = repr(e)[:120]
        if history is not None:
            history.append(rec)


def _now() -> str:
    return time.strftime("%H:%M:%S")
