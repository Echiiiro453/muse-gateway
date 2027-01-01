"""Client Muse: autenticacao, WebSocket Noise, RPC e chat.

v2: dispatcher com waiters (broadcast) — varias requests concurrentes
sem roubo de eventos; reconexao automatica; heartbeat.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import threading
import time
import uuid
from collections import deque
import hashlib
from urllib.parse import urlencode, urlparse

import requests
import websockets

from . import metrics
from .turn_policy import (
    _last_sentence_with_punct,
    _strip_non_prose,
    detect_promise,
)

# Broad action gerunds kept local to _CommentaryGate so they only defer
# streaming until a real boundary without triggering turn_policy recover().
_GATE_ACTION_GERUND_RE = re.compile(
    r"^\s*(?:chamando|executando|rodando|testando|"
    r"escrevendo|gravando|salvando|acessando|consultando|"
    r"abrindo|buscando|pesquisando|preparando|analisando|"
    r"editando|criando|validando)\s+",
    re.IGNORECASE,
)

from .noise import NoiseXX
from .transport import NoiseTransport, Response

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
GATEWAY = "hatch.metaaivm.com"
NOISE_PATH = "/v1/noise"
APP_ID = "hatch-web"
APP_VERSION = "2"
BASE = "https://muse.ai"

# Defaults de chat()/continue_turn() via env (QoS 15/12): deadline global
# do turno e idle de "pensando". Nunca dispararam em producao (0 no log
# inteiro), mas geracao lenta do backend nao deve exigir redeploy pra
# folgar. Parse seguro (achado 5 do review): string invalida / <= 0 /
# NaN cai no default em vez de crashar o import ou quebrar o loop.
def _env_pos_float(name: str, default: float) -> float:
    import math
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
    except ValueError:
        return default
    return val if math.isfinite(val) and val > 0 else default


CHAT_TIMEOUT_DEFAULT = _env_pos_float("MUSE_CHAT_TIMEOUT", 300.0)
CHAT_IDLE_DEFAULT = _env_pos_float("MUSE_CHAT_IDLE", 90.0)


def _now() -> str:
    """Timestamp local HH:MM:SS para as linhas de Invoke (pericia de
    timing da perna de retorno — node_invoke_timeout de 125s)."""
    return time.strftime("%H:%M:%S")
TOKEN_TTL_S = 25 * 60
HEARTBEAT_S = 20


# COOKIE-01..04 (docs/archive/reviews/PENDENCIAS.md): o jar e do dominio muse.ai;
# linhas de outro dominio nunca entram nele nem sao sobrescritas pela
# rotacao, e #HttpOnly_ e cookie (nao comentario).
_COOKIE_DOMAIN = "muse.ai"
_HTTPONLY_PREFIX = "#HttpOnly_"
_COOKIE_NAME_SEPS = set('()<>@,;:\"/[]?={}')

# ONETAP-01 (roubo muse2api, MIT czg86389-hub/muse2api): renovacao
# silenciosa via One-Tap nativo. hatch_sess vive ~30d (o GET
# /api/session so rotaciona o hatch_vml de ~48h), device ~30d e o
# __Host-hatch_one_tap ~90d; os thresholds abaixo abrem a janela de
# renovacao antes do vencimento. Cookies efemeros do handshake
# /api/auth/native/* nunca sao persistidos (janela de ~10min; no
# arquivo virariam residuo expirado). Gate: MUSE_ONETAP_RENEW=0
# desativa tudo, incluindo o retry apos 401 do keepalive.
ONE_TAP_COOKIE = "__Host-hatch_one_tap"
DEVICE_COOKIE = "hatch_native_auth_device"
EPHEMERAL_AUTH_COOKIES = frozenset({
    "hatch_native_auth_csrf",
    "hatch_native_auth_state",
    "hatch_native_auth_temp",
    "hatch_native_auth_save_login",
    "hatch_native_auth_provider_sso",
    "hatch_native_auth_provider_disclosure",
    "hatch_native_auth_provider_completion",
    "oauth_csrf_token",
    "hatch_post_login_oauth_url",
})
SESS_RENEW_THRESHOLD = 15 * 86400
DEVICE_RENEW_THRESHOLD = 15 * 86400
ONETAP_RENEW_THRESHOLD = 30 * 86400


def _onetap_enabled() -> bool:
    return (os.environ.get("MUSE_ONETAP_RENEW") or "1").strip() != "0"


def _drop_commentary_enabled() -> bool:
    return (os.environ.get("MUSE_DROP_COMMENTARY") or "1").strip() != "0"


def _commentary_hold_s() -> float:
    import math
    raw = (os.environ.get("MUSE_COMMENTARY_HOLD_S") or "").strip()
    if not raw:
        return 2.5
    try:
        val = float(raw)
    except ValueError:
        return 2.5
    return val if math.isfinite(val) and val >= 0 else 2.5


class _CommentaryGate:
    # Buffer por segmento: chunks iniciais podem ser commentary
    # (preambulo antes de tool/media). So uma borda decide o destino:
    # invoke/commentary done/task running descartam o segmento;
    # done real/presentation/task completed flusham; safety flush
    # por tempo evita segurar texto real. O stash so volta no fim
    # se o turno foi commentary-only (sem entregavel real).
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.enabled = _drop_commentary_enabled()
        self.hold_s = _commentary_hold_s()
        self.comm_buf: list[str] = []
        self.comm_stash: list[str] = []
        self.comm_hold = self.enabled
        self.comm_flushed = not self.enabled
        self.comm_got = False
        self.comm_since: float | None = None
        self.emitted_txt: list[str] = []
        self._task_edge_seen = False

    def _event(self, text: str) -> dict:
        return {"type": "event", "event": "delta.text_append",
                "payload": {"session_id": self.session_id,
                            "text": text}}

    def pending(self) -> bool:
        return bool(self.comm_buf or self.comm_stash)

    def _await_action_edge(self) -> bool:
        # A timeout is not evidence that an announced action is a delivery.
        # Keep promises until invoke/commentary/done resolves the segment.
        joined = "".join(self.comm_buf)
        if detect_promise(joined):
            return True
        cleaned = _strip_non_prose(joined)
        last, punct = _last_sentence_with_punct(cleaned)
        if not last or "?" in punct or last.endswith("?"):
            return False
        return bool(_GATE_ACTION_GERUND_RE.search(last))

    def offer(self, ev: dict, text: str) -> list[dict]:
        self.comm_got = True
        if not self.enabled or self.comm_flushed:
            self.emitted_txt.append(text)
            return [ev]
        if not self.comm_buf:
            self.comm_since = time.monotonic()
        self.comm_buf.append(text)
        if (time.monotonic() - (self.comm_since or 0) >= self.hold_s
                and not self._await_action_edge()):
            return self.flush()
        return []

    def already_emitted(self, txt: str) -> bool:
        """True se o texto do transcript ja saiu (chunks streamados ou
        safety flush). Bloqueador GPT-1: narracao safety-flushed NAO
        pode bloquear o texto REAL que chega so no transcript do done."""
        norm = (txt or "").strip()
        if not norm:
            return True  # nada novo a entregar
        joined = "".join(self.emitted_txt)
        return norm in joined

    def flush(self) -> list[dict]:
        if not self.enabled:
            return []
        if not self.comm_buf:
            # Bloqueador GPT-2: flush com buffer vazio NAO desarma o
            # gate nem apaga o stash (o stash e a recuperacao de texto
            # real stashed na borda running; apaga-lo aqui perdia o
            # texto definitivamente).
            return []
        events = [self._event(t) for t in self.comm_buf]
        self.emitted_txt.append("".join(self.comm_buf))
        self.comm_buf = []
        self.comm_stash = []
        self.comm_since = None
        self.comm_hold = False
        self.comm_flushed = True
        return events

    def _discard(self, *, stash: bool, rearm: bool,
                 clear_stash: bool = False) -> None:
        if stash:
            self.comm_stash.extend(self.comm_buf)
        elif clear_stash:
            # So quem TEM evidencia de narracao apaga o stash (invoke):
            # discard neutro preserva o stash — texto real guardado na
            # borda running de rodada mista nao pode morrer aqui.
            self.comm_stash = []
        self.comm_buf = []
        self.comm_since = None
        self.comm_hold = bool(rearm and self.enabled)
        self.comm_flushed = not self.comm_hold

    def commentary_done(self, transcript_text: str | None = None) -> None:
        if self.enabled:
            # Narracao confirmada (transcript recipient=commentary):
            # DESCARTA o buffer — e o preambulo que o usuario quer ver
            # sumir. Se o stash existente casa com ESTE transcript,
            # ele tambem era narracao: apaga. Stash divergente e
            # resposta real de rodada mista (texto antes do 1o
            # running): preserva, o end_flush devolve se nada real
            # sair depois.
            stashed = "".join(self.comm_stash).strip()
            if (transcript_text and stashed
                    and stashed in transcript_text.strip()):
                self.comm_stash = []
            self._discard(stash=False, rearm=True)

    def invoke_edge(self) -> None:
        if self.enabled:
            # Tool call = o texto antes era narracao: apaga stash tb.
            self._discard(stash=False, rearm=False, clear_stash=True)

    def task_edge(self, status: str | None) -> list[dict]:
        if not self.enabled:
            return []
        if status == "running":
            first = not self._task_edge_seen
            self._task_edge_seen = True
            if first and self.comm_buf:
                self._discard(stash=True, rearm=True)
            # running com buffer vazio nao libera o stream: o
            # commentary pode chegar DEPOIS dele (ordem do probe).
            return []
        if status in ("completed", "failed", "cancelled", "canceled"):
            return self.flush()
        return []

    def presentation_edge(self) -> list[dict]:
        return self.flush()

    def final_done(self) -> list[dict]:
        return self.flush()

    def intermediate_done(self, pre_text: str, tr_text: str) -> list[dict]:
        if not self.enabled:
            return []
        joined = "".join(self.comm_buf).strip()
        if joined and joined in (pre_text.strip(), tr_text.strip()):
            # Repeticao do preambulo da rodada do invoke: nao entrega
            # de novo; o segmento final volta a ser segurado.
            self._discard(stash=False, rearm=True)
            return []
        return self.flush()

    def cap_wait(self, wait_t: float) -> float:
        if (self.enabled and self.comm_buf and self.comm_since is not None
                and not self._await_action_edge()):
            rem = self.comm_since + self.hold_s - time.monotonic()
            return min(wait_t, max(0.001, rem))
        return wait_t

    async def receive(self, queue, wait_t):
        # A timer for buffered prose can wake just before its deadline.
        # Only the original transport deadline can signal an idle timeout.
        deadline = time.monotonic() + wait_t
        while True:
            window = self.cap_wait(wait_t)
            try:
                return await asyncio.wait_for(queue.get(), timeout=window)
            except asyncio.TimeoutError:
                if window >= wait_t or not self.comm_buf or self.comm_since is None:
                    raise
                now = time.monotonic()
                if now >= deadline or now - self.comm_since >= self.hold_s:
                    raise
                wait_t = deadline - now

    def safety_flush(self) -> list[dict]:
        if (self.enabled and self.comm_buf
                and self.comm_since is not None
                and not self._await_action_edge()
                and time.monotonic() - self.comm_since >= self.hold_s):
            return self.flush()
        return []

    def end_flush(self, got_text: bool,
                  allow_stash: bool = True) -> list[dict]:
        if not self.enabled:
            return []
        if self.comm_buf:
            return self.flush()
        if allow_stash and self.comm_stash and not got_text:
            events = [self._event(t) for t in self.comm_stash]
            self.comm_stash = []
            self.comm_hold = False
            self.comm_flushed = True
            return events
        return []


def _expiry_pos(valor) -> float | None:
    try:
        exp = float(valor)
    except (TypeError, ValueError):
        return None
    return exp if exp > 0 else None


def needs_one_tap_renewal(expires: dict | None, now=None,
                          cookies: dict | None = None) -> bool:
    """True se o One-Tap deve renovar agora (logica do store.py do
    muse2api). Requer o cookie one-tap presente e nao expirado;
    dispara sem hatch_sess, ou com hatch_sess/device a <15d do fim,
    ou one-tap a <30d. `expires` e nome->expiry unix (so >0, ver
    cookies_expiry); `cookies`, quando dado, e a fonte da PRESENCA
    (cookie de sessao com expiry 0 nao aparece em `expires` e nao
    pode ser confundido com ausente). Sem `cookies`, a presenca e
    inferida das chaves de `expires`."""
    exp = expires or {}
    if cookies is not None:
        if not cookies.get(ONE_TAP_COOKIE):
            return False
    elif ONE_TAP_COOKIE not in exp:
        return False
    agora = time.time() if now is None else float(now)
    ot_exp = _expiry_pos(exp.get(ONE_TAP_COOKIE))
    if ot_exp is not None and ot_exp <= agora:
        return False  # one-tap morto: renovar nao adianta
    if cookies is not None:
        if not cookies.get("hatch_sess"):
            return True
    elif "hatch_sess" not in exp:
        return True
    sess_exp = _expiry_pos(exp.get("hatch_sess"))
    if sess_exp is not None and sess_exp - agora < SESS_RENEW_THRESHOLD:
        return True
    if cookies is None or cookies.get(DEVICE_COOKIE):
        dev_exp = _expiry_pos(exp.get(DEVICE_COOKIE))
        if dev_exp is not None \
                and dev_exp - agora < DEVICE_RENEW_THRESHOLD:
            return True
    if ot_exp is not None and ot_exp - agora < ONETAP_RENEW_THRESHOLD:
        return True
    return False

# COOKIE-02 (concorrencia): lock de THREADS por arquivo de cookies,
# serializando o ciclo leitura-merge-escrita de write_cookies_atomic
# entre instancias/threads do MESMO processo (sem ele, dois escritores
# leem o mesmo snapshot e o ultimo replace apaga o update do outro:
# last-writer-wins). Chave = caminho real normalizado, entao clients
# distintos apontando pro mesmo arquivo compartilham o lock e arquivos
# distintos nao se bloqueiam. NAO resolve cross-process nem alias por
# hardlink (caminhos reais distintos) — limitacao registrada em
# docs/archive/reviews/PENDENCIAS.md. O registro cresce 1 entrada por caminho distinto
# ja visto (na pratica, o unico cookie file do gateway). RLock: load
# dentro de um trecho ja travado nao deadlocka.
_COOKIE_FILE_LOCKS: dict[str, threading.RLock] = {}
_COOKIE_FILE_LOCKS_GUARD = threading.Lock()


def _cookie_file_lock(path) -> threading.RLock:
    chave = os.path.normcase(os.path.realpath(str(path)))
    with _COOKIE_FILE_LOCKS_GUARD:
        return _COOKIE_FILE_LOCKS.setdefault(chave, threading.RLock())


def _motivo_cookie_invalido(name, value) -> str | None:
    """COOKIE-01: validador compartilhado (load/write/renew).

    Nome: string nao-vazia ASCII (< 0x7F) sem controles nem
    separadores de cookie (RFC 6265 token) — nome nao-ASCII
    (ex.: U+2028/U+0085) nao e token e quebraria o header Cookie.
    Valor: string (vazio permitido) sem controles < 0x20 nem 0x7F
    — \\t quebraria os 7 campos Netscape, \\r/\\n/NUL injetariam
    linha/campo; valor nao-ASCII (>= 0x80) e permitido (comum em
    cookie real, arquivo e UTF-8). Tipos nao-string sao
    rejeitados, nao coagidos.
    """
    if not isinstance(name, str) or not name:
        return "nome vazio ou nao-string"
    if any(ord(c) <= 0x20 or ord(c) >= 0x7F or c in _COOKIE_NAME_SEPS
           for c in name):
        return "nome com separador/controle/nao-ASCII"
    if not isinstance(value, str):
        return "valor nao-string"
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        return "valor com controle"
    return None


def _nome_seguro(name) -> str:
    """repr truncado p/ log sem quebrar: objeto hostil com __repr__
    que levanta nao pode derrubar o writer (que promete nunca
    quebrar por cookie invalido)."""
    try:
        return repr(name)[:64]
    except Exception:
        return "<repr-falhou>"


def _filtrar_cookies_validos(cookies, origem: str) -> dict:
    """Loga e pula o item invalido; nunca quebra o writer inteiro
    nem expoe o valor (segredo) no log."""
    validos = {}
    for name, value in (cookies or {}).items():
        motivo = _motivo_cookie_invalido(name, value)
        if motivo:
            print(f"[cookies] cookie rejeitado ({origem}): "
                  f"nome={_nome_seguro(name)} motivo={motivo}",
                  flush=True)
        else:
            validos[name] = value
    return validos


_HOST_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$")


def _dominio_seguro(domain) -> str | None:
    """Dominio normalizado p/ interpolar na linha Netscape, ou None.

    Rejeita tab/newline/espaco e qualquer caractere fora de hostname
    (injecao de campo/linha); IP e hostname de um rotulo valem."""
    if not isinstance(domain, str):
        return None
    alvo = domain.strip().lower().lstrip(".")
    if not alvo or len(alvo) > 253:
        return None
    try:
        return str(ipaddress.ip_address(alvo))
    except ValueError:
        pass
    return alvo if _HOST_RE.match(alvo) else None


def _eh_ip(valor: str) -> bool:
    try:
        ipaddress.ip_address(valor)
        return True
    except ValueError:
        return False


def _dominio_corresponde(campo: str, domain: str | None) -> bool:
    """COOKIE-03: domain-match RFC 6265 entre o campo da linha (com
    #HttpOnly_ opcional) e o host de origem: campo == host OU host
    termina em '.' + campo (linha .muse.ai vale p/ www.muse.ai;
    evil-muse.ai e muse.ai.evil.com nao). Campo vazio nunca casa
    (nao e host-only confiavel neste jar flat) e campo sem '.'
    tambem nao (sufixo publico/TLD tipo 'ai' casaria muse.ai).
    Origem/campo IP: so igualdade exata, sem sufixo (127.0.0.1 nao
    casa campo 0.0.1)."""
    if campo.startswith(_HTTPONLY_PREFIX):
        campo = campo[len(_HTTPONLY_PREFIX):]
    campo = campo.strip().lower().lstrip(".")
    if not campo or "." not in campo:
        return False
    host = (domain or _COOKIE_DOMAIN).strip().lower().lstrip(".")
    if campo == host:
        return True
    if _eh_ip(campo) or _eh_ip(host):
        return False  # IP envolvido e nao igual: sem domain-match
    return host.endswith("." + campo)


def load_cookies(path: str, domain: str | None = None) -> dict:
    # Entra no lock por arquivo (COOKIE-02): a leitura e curta e assim
    # nenhum os.replace acontece com o arquivo aberto (no Windows,
    # replace sobre arquivo aberto pode falhar) e o snapshot lido e
    # sempre uma versao completa, nunca o meio de um merge.
    with _cookie_file_lock(path):
        return _load_cookies_locked(path, domain)


def _load_cookies_locked(path: str, domain: str | None = None) -> dict:
    cookies = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            if line.startswith("#") and not line.startswith(
                    _HTTPONLY_PREFIX):
                continue  # comentario de verdade
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) != 7:
                continue
            if not _dominio_corresponde(parts[0], domain):
                continue  # outro dominio nao entra nem sobrescreve
            # Expiracao Netscape (campo 5, unix seconds): passado =
            # cookie morto, nao entra. 0 = session cookie (manter).
            # Path/secure (campos 3/4) seguem ignorados: o jar
            # canonico e flat nome->valor (limitacao mantida).
            try:
                expira = float(parts[4])
            except ValueError:
                expira = 0.0
            if expira > 0 and expira <= time.time():
                continue
            motivo = _motivo_cookie_invalido(parts[5], parts[6])
            if motivo:
                print(f"[cookies] cookie rejeitado (load): "
                      f"nome={_nome_seguro(parts[5])} motivo={motivo}",
                      flush=True)
                continue
            cookies[parts[5]] = parts[6]
    return cookies


class _ChatWriteUncertain(Exception):
    """A chat frame may have reached the peer before the send failed."""


class MuseError(Exception):
    """Erro do backend Muse.

    ``status``/``kind`` estruturam a classificacao no server (ex.: drop da
    conversa em erro de sessao invalida) sem depender so de parsing da
    mensagem. Ambos opcionais: raises antigos seguem funcionando.
    """

    def __init__(self, message: str = "", *, status: int | None = None,
                 kind: str | None = None):
        super().__init__(message)
        self.status = status
        self.kind = kind


def _jar_para_dict(jar) -> dict:
    """Jar (requests/dict/fake) -> dict SEM coagir tipos: quem
    valida e _filtrar_cookies_validos (COOKIE-01); str() aqui
    mascararia valor nao-string como valido."""
    if jar is None:
        return {}
    get_dict = getattr(jar, "get_dict", None)
    if callable(get_dict):
        try:
            return dict(get_dict())
        except Exception:
            pass
    if isinstance(jar, dict):
        return dict(jar)
    out = {}
    try:
        for c in jar:
            name = getattr(c, "name", None)
            if name is not None:
                out[name] = getattr(c, "value", None)
    except TypeError:
        pass
    return out


def _response_cookies(resp) -> dict:
    """Cookies Set-Cookie de uma resposta requests (ou fake de teste)."""
    return _jar_para_dict(getattr(resp, "cookies", None))


def _jar_canonico(cookies: dict, domain: str, secure: bool = True):
    """RequestsCookieJar novo com dominio/path reais (nunca o '' do
    update(dict), que expiracao com Domain= nao alcanca). Dominio =
    host de origem: casa o host e subdominios, nao dominios vizinhos."""
    from requests.cookies import RequestsCookieJar, create_cookie
    jar = RequestsCookieJar()
    alvo = _dominio_seguro(domain) or _COOKIE_DOMAIN
    for name, value in cookies.items():
        jar.set_cookie(create_cookie(name, value, domain=alvo,
                                     path="/", secure=secure))
    return jar


def _purgar_do_jar(jar, nomes) -> None:
    """Remove `nomes` do jar real em TODAS as variantes dominio/path
    (muse.ai, .muse.ai, www.muse.ai, '', /api, ...). O requests
    ja mergeou o Set-Cookie no jar durante o get(); sem purga,
    cookie invalido/expirado seguiria sendo enviado."""
    nomes = {n for n in nomes if isinstance(n, str) and n}
    if not nomes or jar is None:
        return
    if isinstance(jar, dict):
        for name in nomes:
            jar.pop(name, None)
        return
    try:
        entradas = list(jar)
    except TypeError:
        entradas = []
    for cookie in entradas:
        if getattr(cookie, "name", None) in nomes:
            try:
                jar.clear(domain=cookie.domain, path=cookie.path,
                          name=cookie.name)
            except Exception:
                pass
    # entradas sem objeto Cookie acessivel (fake parcial): tenta dict
    restantes = _jar_para_dict(jar)
    for name in nomes & set(restantes):
        try:
            del jar[name]
        except Exception:
            pass


def _set_cookie_headers(resp) -> list[str]:
    """Headers Set-Cookie crus da resposta (lista, sem combinar).

    Cookie expirado NAO aparece em resp.cookies (o cookiejar nao o
    adiciona) nem necessariamente remove a entrada do jar da sessao
    (Domain=muse.ai normaliza p/ .muse.ai e nao casa a entrada
    canonica) — a evidencia da expiracao so esta no header."""
    raw = getattr(resp, "raw", None)
    headers = getattr(raw, "headers", None)
    getlist = getattr(headers, "getlist", None)
    if callable(getlist):
        try:
            valores = getlist("Set-Cookie")
            if valores:
                return [v for v in valores if isinstance(v, str)]
        except Exception:
            pass
    headers = getattr(resp, "headers", None)
    if headers is not None:
        try:
            valor = headers.get("Set-Cookie")
        except Exception:
            valor = None
        if isinstance(valor, str) and valor:
            # Fallback: headers.get pode unir varios Set-Cookie com
            # ", " — sem dividir, o split(";") do parse absorveria o
            # 2o cookie como atributo do 1o (ex.: Max-Age=0 alheio
            # expirando o cookie errado). Heuristica conservadora:
            # so divide em ", " seguido de token-= (nome de cookie);
            # a virgula de Expires=Thu, 01 Jan ... nao casa (sem =).
            partes = _SET_COOKIE_UNIDO_RE.split(valor)
            if len(partes) > 1:
                print("[cookies] Set-Cookie unido no fallback "
                      f"dividido em {len(partes)} headers",
                      flush=True)
            return partes
    return []


_SET_COOKIE_UNIDO_RE = re.compile(
    r", (?=[!#$%&'*+\-.^_`|~0-9A-Za-z]+=)")


def _parse_set_cookies(resp, domain: str | None = None) -> tuple[dict, set, dict]:
    """(pares nome->valor, nomes expirados, expiries nome->unix) dos
    Set-Cookie crus.

    Max-Age <= 0 ou Expires no passado = expirado (remocao). Valor
    entre aspas e desembrulhado. Domain= que nao casa com o host
    de origem (_dominio_corresponde; sufixo publico sem ponto,
    ex.: Domain=ai, tambem nao) ignora o par inteiro — cookie de
    terceiro nao entra em pares nem expira o nosso. Expiracao com
    Path explicito != "/" idem (RFC 6265 expira so o trio
    nome/dominio/caminho; o jar canonico e Path=/): loga e ignora
    o par, sem tratar como remocao global. Sem header (fake de
    teste): ({}, set(), {}). O terceiro retorno carrega o vencimento
    futuro de cada cookie (Max-Age ou Expires) — o write usa para
    gravar o campo Netscape certo (o campo velho ficava obsoleto e
    o load descartava cookie vivo)."""
    from email.utils import parsedate_to_datetime
    pares: dict = {}
    expirados: set = set()
    expiries: dict = {}
    for header in _set_cookie_headers(resp):
        expira_ts = None
        partes = header.split(";")
        primeiro = partes[0].strip() if partes else ""
        if "=" not in primeiro:
            continue
        name, value = primeiro.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        if not name:
            continue
        expirado = False
        dominio_attr = caminho_attr = None
        for attr in partes[1:]:
            chave, _, attr_valor = attr.partition("=")
            chave, attr_valor = chave.strip().lower(), attr_valor.strip()
            if chave == "domain":
                dominio_attr = attr_valor
            elif chave == "path":
                caminho_attr = attr_valor
            elif chave == "max-age":
                try:
                    ma = int(attr_valor)
                except ValueError:
                    ma = 0
                if ma <= 0:
                    expirado = True
                else:
                    expira_ts = time.time() + ma
            elif chave == "expires" and attr_valor:
                try:
                    quando = parsedate_to_datetime(attr_valor)
                except (TypeError, ValueError):
                    quando = None
                if quando is not None:
                    if quando.timestamp() <= time.time():
                        expirado = True
                    else:
                        expira_ts = quando.timestamp()
        if dominio_attr is not None:
            campo = dominio_attr.strip().lower().lstrip(".")
            host = (domain or _COOKIE_DOMAIN).strip().lower().lstrip(".")
            if not campo or not _dominio_corresponde(dominio_attr, domain) \
                    or (campo != host and "." not in campo):
                print("[cookies] Set-Cookie ignorado (Domain nao "
                      f"casa): nome={_nome_seguro(name)} "
                      f"domain={_nome_seguro(dominio_attr)}", flush=True)
                continue  # par inteiro fora: nem pares, nem expirados
        if expirado and caminho_attr is not None \
                and caminho_attr.strip() != "/":
            print("[cookies] expiracao Set-Cookie ignorada (Path "
                  f"!= /): nome={_nome_seguro(name)} "
                  f"path={_nome_seguro(caminho_attr)}", flush=True)
            continue  # idem: valor vazio nao vira remocao global
        pares[name] = value
        # ultimo Set-Cookie do nome vence (re-set valido cancela a
        # expiracao anterior na mesma resposta)
        if expirado:
            expirados.add(name)
            expiries.pop(name, None)  # morto nao carrega expiry
        else:
            expirados.discard(name)
            expiries.pop(name, None)
            if expira_ts is not None:
                expiries[name] = expira_ts
    return pares, expirados, expiries


def write_cookies_atomic(path: str, updates: dict, removals=None,
                         domain: str | None = None,
                         expected: dict | None = None,
                         expiries: dict | None = None,
                         expected_expiries: dict | None = None) -> bool:
    """Merge de cookies rotacionados no arquivo Netscape, atomicamente.

    Preserva comentarios, ordem e os 7 campos de cada linha existente
    (valor e validade podem mudar, preservando #HttpOnly_). Cookie novo
    entra como linha do dominio do jar. So linhas desse dominio sao
    atualizadas/removidas (COOKIE-03); ``removals`` apaga a linha do
    cookie removido do jar (COOKIE-04). Invalidos sao logados e
    pulados ANTES de qualquer escrita (COOKIE-01): sem mudanca valida,
    o arquivo fica byte-identico. Tmp exclusivo (pid/thread/uuid,
    O_EXCL, 0o600 no POSIX; no Windows a ACL e a herdada do diretorio)
    no mesmo diretorio + fsync + os.replace (COOKIE-02): leitor
    concorrente (hot-reload por mtime) nunca ve arquivo parcial.
    Retorna True se algo mudou (e o arquivo foi regravado).

    O ciclo leitura-merge-escrita inteiro roda sob o lock de threads
    do arquivo (_cookie_file_lock): escritores concorrentes do mesmo
    processo serializam e nenhum update se perde; cross-process segue
    last-writer-wins (docs/archive/reviews/PENDENCIAS.md, LIMITACOES).

    ``expected`` (CAS do renew): snapshot nome->valor de antes do GET
    (sem o lock do arquivo durante a rede). Update/removal cujo valor
    ATUAL no arquivo divergir do esperado e pulado e logado: write
    concorrente no MESMO cookie durante o GET sobrevive ao merge
    final. Nome ausente no expected = esperado ausente (criacao
    concorrente do mesmo nome tambem e preservada).
    Se informado, expected_expiries compara tambem a validade do
    snapshot. Outro escritor pode renovar so a data durante a rede.
    """
    with _cookie_file_lock(path):
        return _write_cookies_atomic_locked(path, updates, removals,
                                            domain, expected, expiries,
                                            expected_expiries)


def _write_cookies_atomic_locked(path: str, updates: dict, removals=None,
                                 domain: str | None = None,
                                 expected: dict | None = None,
                                 expiries: dict | None = None,
                                 expected_expiries: dict | None = None) -> bool:
    updates = _filtrar_cookies_validos(updates, "write")
    remover: set[str] = set()
    for name in removals or []:
        motivo = _motivo_cookie_invalido(name, "")
        if motivo:
            print(f"[cookies] remocao rejeitada (write): "
                  f"nome={_nome_seguro(name)} motivo={motivo}",
                  flush=True)
        elif name not in updates:  # update presente vence remocao
            remover.add(name)
    if not updates and not remover:
        return False
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    newline = "\r\n" if "\r\n" in raw else "\n"
    # split("\n") e nao splitlines(): este ultimo quebra tambem em
    # \x0b/\x0c/\u2028 dentro do valor, inventando linha nova.
    lines = [ln[:-1] if ln.endswith("\r") else ln
             for ln in raw.split("\n")]
    if lines and lines[-1] == "":
        lines.pop()  # newline final nao e linha vazia extra
    if not raw:
        lines = []
    if expected is not None:
        # CAS: valor atual (linhas do dominio, ultima vence como no
        # load) vs snapshot de antes do GET do renew
        atual: dict[str, str] = {}
        prazos = {}
        for line in lines:
            parts = line.split("\t")
            if len(parts) == 7 and (not line.startswith("#")
                                    or line.startswith(_HTTPONLY_PREFIX)) \
                    and _dominio_corresponde(parts[0], domain):
                atual[parts[5]] = parts[6]
                prazos[parts[5]] = _expiry_pos(parts[4])

        def divergiu(nome):
            return (atual.get(nome) != expected.get(nome) or
                    (expected_expiries is not None and
                     prazos.get(nome) != expected_expiries.get(nome)))

        # Se o login mudou durante a rede, descartar em conjunto
        # os cookies de autenticacao da resposta antiga.
        if expected_expiries is not None:
            grupo = {"hatch_sess", "hatch_vml", ONE_TAP_COOKIE, DEVICE_COOKIE}
            if any(divergiu(k) for k in grupo):
                remover.difference_update(grupo)
                for k in grupo:
                    updates.pop(k, None)
        for name in list(updates):
            if divergiu(name):
                print("[cookies] cookie alterado durante renovacao, "
                      f"preservado: nome={_nome_seguro(name)}",
                      flush=True)
                del updates[name]
        for name in list(remover):
            if divergiu(name):
                print("[cookies] cookie alterado durante renovacao, "
                      f"preservado: nome={_nome_seguro(name)}",
                      flush=True)
                remover.discard(name)
        if not updates and not remover:
            return False
    seen: set[str] = set()
    changed = False
    out_lines = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) == 7 and (not line.startswith("#")
                                or line.startswith(_HTTPONLY_PREFIX)) \
                and _dominio_corresponde(parts[0], domain):
            name = parts[5]
            if name in remover:
                changed = True
                continue  # COOKIE-04: linha some junto com o jar
            if name in updates:
                seen.add(name)
                mudou_linha = False
                if parts[6] != updates[name]:
                    parts[6] = updates[name]
                    changed = True
                    mudou_linha = True
                # ONETAP-01: expiry do update substitui o campo velho —
                # sem isso o arquivo acumula vencimento obsoleto e o
                # load descarta cookie vivo (hatch_vml ficava "morto"
                # no disco enquanto vivo no jar).
                nova_exp = _expiry_pos((expiries or {}).get(name))
                if nova_exp is not None \
                        and _expiry_pos(parts[4]) != nova_exp:
                    parts[4] = str(int(nova_exp))
                    changed = True
                    mudou_linha = True
                if mudou_linha:
                    line = "\t".join(parts)
        out_lines.append(line)
    alvo = _dominio_seguro(_COOKIE_DOMAIN if domain is None else domain)
    for name, value in updates.items():
        if name not in seen:
            if alvo is None:
                # dominio com tab/newline/espaco injetaria campo/linha
                # Netscape: nao grava a linha nova (updates em linhas
                # existentes e removals seguem valendo).
                print("[cookies] dominio invalido p/ linha nova: "
                      f"{_nome_seguro(domain)}", flush=True)
                continue
            # IP nao leva ponto inicial (linha invalida p/ origem IP)
            prefixo = "" if _eh_ip(alvo) else "."
            exp_nova = _expiry_pos((expiries or {}).get(name))
            out_lines.append(
                f"{prefixo}{alvo}\tTRUE\t/\tTRUE\t"
                f"{int(exp_nova) if exp_nova is not None else 0}"
                f"\t{name}\t{value}")
            changed = True
    if not changed:
        return False
    tmp = (f"{path}.{os.getpid()}.{threading.get_ident()}."
           f"{uuid.uuid4().hex}.tmp")
    criado = substituido = False
    try:
        # O_EXCL: nunca segue tmp pre-criado por outro processo.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        criado = True
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(newline.join(out_lines) + newline)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        substituido = True
        # fsync do diretorio pos-replace: sem ele o rename pode nao
        # sobreviver a queda de energia mesmo com o arquivo fsyncado.
        # Best-effort: no Windows abrir/fsync de diretorio pode nao
        # aplicar; falha aqui e silenciosa (replace ja valeu).
        try:
            dir_fd = os.open(os.path.dirname(os.path.abspath(path)),
                             os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    finally:
        if criado and not substituido:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return True


def _event_session_id(ev: dict) -> str | None:
    """session_id do payload (direto ou via chat_context.chat_id)."""
    p = ev.get("payload")
    if not isinstance(p, dict):
        return None
    sid = p.get("session_id")
    if isinstance(sid, str) and sid:
        return sid
    ctx = p.get("chat_context")
    if isinstance(ctx, dict):
        cid = ctx.get("chat_id")
        if isinstance(cid, str) and cid:
            return cid
    return None


def _transcript_text(ev: dict) -> str:
    """Texto final do delta.message_done (payload.transcript.messages[-1]).
    muse B1: shape inesperado (transcript lista, messages dict, ultima msg
    string, content text nao-string) devolve \"\" — vizinho do
    _done_is_commentary nao pode derrubar o generator."""
    p = ev.get("payload")
    if not isinstance(p, dict):
        return ""  # muse B2 (validacao): payload lista/string truthy
    tr = p.get("transcript")
    msgs = tr.get("messages") if isinstance(tr, dict) else None
    if not isinstance(msgs, list) or not msgs:
        return ""
    last = msgs[-1]
    if not isinstance(last, dict):
        return ""
    content = last.get("content")
    if not isinstance(content, list):
        return ""
    parts = []
    for c in content:
        if isinstance(c, dict) and c.get("type") == "text":
            txt = c.get("text")
            if isinstance(txt, str) and txt:
                parts.append(txt)
    return "".join(parts)


def _res_has_media(res) -> bool:
    """True se o resources[] do done carrega ANEXO DE MEDIA (imagem/
    video). muse M4 (r6): resource de arquivo/codigo nao e entregavel
    de media — nao fecha a continuacao sozinho."""
    if not isinstance(res, list):
        return False
    for r in res:
        if not isinstance(r, dict):
            continue
        if str(r.get("kind") or "") in ("image", "video"):
            return True
        mt = str(r.get("mime_type") or r.get("mime") or "")
        if str(r.get("kind") or "").lower() == "audio" or mt.lower().startswith("audio/"):
            if not r.get("missing") and (not mt or mt.lower().startswith("audio/")):
                return True
        if mt.startswith(("image/", "video/")):
            return True
    return False


def _done_is_commentary(ev: dict) -> bool:
    """True se o message_done carrega SO commentary (o preambulo do turno
    de media: "Vou gerar..." — probe 16/12). Review muse M1: olhar SO a
    ULTIMA mensagem do transcript (se cumulativo, o historico anterior
    votaria contra); contents nao-texto nao votam; exige >=1 content de
    texto commentary e nenhum texto de outro recipient."""
    p = ev.get("payload")
    if not isinstance(p, dict):
        return False  # muse B2 (validacao): payload lixo
    tr = p.get("transcript")
    msgs = tr.get("messages") if isinstance(tr, dict) else None
    if not isinstance(msgs, list) or not msgs:
        return False
    m = msgs[-1]
    if not isinstance(m, dict):
        return False
    seen_content = False
    content = m.get("content")
    if not isinstance(content, list):
        content = []  # muse B2: content int/str nao gera TypeError
    for c in content:
        if not isinstance(c, dict):
            continue
        if c.get("type") != "text" or not c.get("text"):
            continue  # nao-texto/vazio nao vota (muse M1)
        seen_content = True
        if str(c.get("recipient") or "").lower() != "commentary":
            return False
    return seen_content


def _ws_alive(ws) -> bool:
    if ws is None:
        return False
    state = getattr(ws, "state", None)
    if state is not None:
        name = getattr(state, "name", None) or str(state)
        return name in ("OPEN", "State.OPEN", "1")
    return bool(getattr(ws, "open", False)) and getattr(ws, "close_code", None) is None


def _ndjson_lines(leftovers: dict, stream_id: int, body: bytes, *, presence=False) -> list[str]:
    partial = leftovers.pop(stream_id, b"")
    data = partial + body
    parts = data.split(b"\n")
    if len(data) > 16 * 1024**2 and any(len(p) > 16 * 1024**2 for p in parts):
        raise MuseError("NDJSON line limit", status=502, kind="stream_limit")
    if parts[-1]:
        if len(leftovers) >= 64 or len(parts[-1]) + sum(map(len, leftovers.values())) > 16 * 1024**2:
            raise MuseError("NDJSON buffer limit", status=502, kind="stream_limit")
        leftovers[stream_id] = parts[-1]
    lines = []
    for i, p in enumerate(parts[:-1]):
        if not presence and i and p == parts[i - 1]:
            if b'"delta.text_append"' not in p:
                continue
            # A complete sentence replayed immediately after a split is
            # ambiguous. Keep repeated token fragments, including punctuation.
            if i == 1 and partial:
                try:
                    text = json.loads(p)["payload"]["text"]
                except (ValueError, TypeError, KeyError, RecursionError):
                    text = None
                if (isinstance(text, str) and len(text.split(None, 1)) == 2
                        and text.rstrip().endswith((".", "!", "?", "。", "！", "？"))):
                    continue
        lines.append(p.decode("utf-8", "replace"))
    return lines


class _SubscriptionEvents:
    """Count identical text occurrences per subscription, emitting each ordinal once."""
    def __init__(self):
        self.counts = {}

    def accept(self, line, stream, event):
        key = hashlib.sha256(line.encode()).digest()
        if key not in self.counts and len(self.counts) >= 65536:
            raise MuseError("event limit", status=502, kind="stream_limit")
        counts = self.counts.setdefault(key, {})
        if counts and event != "delta.text_append":
            return False
        if stream not in counts and len(counts) >= 8:
            raise MuseError("subscription limit", status=502, kind="stream_limit")
        emitted = max(counts.values(), default=0)
        counts[stream] = counts.get(stream, 0) + 1
        return counts[stream] > emitted


class _Waiter:
    # Teto da fila: o reader faz broadcast de TODOS os frames p/
    # todos os waiters; sem teto, waiter lento/morto acumula sem
    # limite (N waiters x N frames). Com teto, frame excedente e
    # descartado e contado em dropped; o waiter morto sai da lista
    # no timeout/finally de quem o registrou. Reset disconnected e
    # terminal: se a fila estiver cheia, expulsa o mais velho p/
    # garantir a entrega do reset (senao o dono espera o timeout).
    QUEUE_MAX = 512

    def __init__(self, pred):
        self.pred = pred
        self.queue: asyncio.Queue[Response] = asyncio.Queue(
            maxsize=self.QUEUE_MAX)
        self.dropped = 0

    def offer(self, resp: Response) -> bool:
        """Enfileira sem bloquear; False se descartado por teto."""
        try:
            self.queue.put_nowait(resp)
            return True
        except asyncio.QueueFull:
            if resp.kind == "reset" and \
                    resp.reset_reason == "disconnected":
                try:
                    self.queue.get_nowait()
                    self.dropped += 1
                    self.queue.put_nowait(resp)
                    return True
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass
            self.dropped += 1
            return False

    def matches(self, resp: Response) -> bool:
        try:
            return self.pred(resp)
        except Exception:
            return False


class MuseClient:
    """Conexao Noise com a VM do Muse, com dispatcher de eventos."""

    # Janela apos o 1o client.invoke para coletar invokes PARALELOS da
    # mesma resposta (read+shell juntos) antes de encerrar o generator.
    # Sem isso o 2o invoke chegava com o generator ja fechado (sem waiter)
    # e era descartado silenciosamente -> timeout de ~125s no cliente
    # (dogfood muse 14/12: paralelo read+shell, um dos dois sumia).
    INVOKE_GRACE_S = 0.6

    # Invokes client.invoke que chegam SEM NENHUM waiter (fora de turno:
    # o backend segue trabalhando depois do message_done/fim do turno do
    # cliente — "sessao zumbi" da maratona 2: 21 invokes dropados em
    # ~53min; cada drop deixava o backend esperando node_invoke_timeout
    # (125s) sem pista e o ciclo expiry->purge->flatten quebrava a
    # continuacao — 5x "continuacao inviavel"). Nao descartam mais: fila
    # bounded por conexao, drenada no continue_turn seguinte; velhos
    # (> TTL) sao liberados com invoke-result result_unknown (o backend
    # solta a espera sem induzir retry cego de escrita).
    ORPHAN_TTL_S = 30.0
    ORPHAN_QUEUE_MAX = 8

    # Turno de MEDIA (probe RAW 16/12, imagem+video): o turno tem DOIS
    # message_done de assistente — o primeiro e o COMENTARIO ("Vou
    # gerar...", transcript com recipient="commentary") e o final chega
    # depois com delta.presentation (anexo: data.images[]/videos[] com
    # variants.original) + resources[]. Sem tail, o chat() fechava no
    # comentario e o gateway devolvia so o preambulo (P4/P5 da sonda).
    # Gap observado: +0.3s imagem, ~+25s video (clipe 10s final aos
    # 34.6s). task.status fica "running" durante a geracao e "completed"
    # so junto do done final — e o sinal de que o turno nao acabou.
    MEDIA_TAIL_MAX_S = 120.0
    TAIL_QUIET_S = 15.0  # status events chegam a cada ~7s na geracao
    # review muse ALTA 3: commentary done SEM task running visto (evento
    # perdido/coalescido ou running chegando DEPOIS do done) abre um tail
    # CURTO de graca — se o running chegar durante ele, o deadline sobe
    # pro teto cheio. Nao fica 120s pendurado num falso positivo.
    MEDIA_TAIL_GRACE_S = 8.0
    TOOL_TAIL_GRACE_S = 60.0

    def _commentary_grace(self, idle_timeout):
        # A tool call can arrive tens of seconds after the commentary.
        # Keep the same subscription; never submit a second generation.
        if self._reg_commands:
            return max(self.MEDIA_TAIL_GRACE_S, min(self.TOOL_TAIL_GRACE_S, idle_timeout))
        return self.MEDIA_TAIL_GRACE_S

    # open_session: o cancel do turno throwaway ("ok") emite um
    # delta.message_done residual (interrupted, texto vazio) que, sem
    # drain, o primeiro consumidor real da sessao nova ve como fim de
    # turno vazio (compactacao: 502 "resposta vazia" em ~1,5s, 3/7
    # reais). O drain espera esse done ANTES de devolver o sid.
    # Timeout curto: backend que nao emite nao trava a abertura (so
    # volta o risco residual). QUIET absorve a copia duplicada que as
    # 2 subscriptions (chat/stream + subscribe) podem entregar com
    # atraso pequeno (dedupe por linha do chat() e por turno, nao
    # cobre copia que chega depois do drain).
    OPEN_SESSION_DRAIN_TIMEOUT_S = 2.5
    OPEN_SESSION_DRAIN_QUIET_S = 0.2

    def __init__(self, cookies_file: str, vm_id: str | None = None,
                 origin: str = BASE, shared: dict | None = None):
        self._cookies_file = cookies_file
        self._origin = origin
        self._vm_id = vm_id
        # cache compartilhado de token/vm_id entre conexoes do pool:
        # {"lock": threading.Lock, "vm_id", "token", "notary", "at"}
        # evita repetir TLS + /api/session + /api/hatch/token por conexao.
        self._shared = shared
        self._cookies: dict = {}
        self._http = requests.Session()
        self._token = ""
        self._token_at = 0.0
        self._notary = ""
        self.ws = None
        self.transport: NoiseTransport | None = None
        self._lock = asyncio.Lock()
        # Serializa TODO _send (geracao de frames + envio): o nonce
        # TX do Noise incrementa na cifra; dois _send concorrentes
        # intercalando frames fora da ordem de nonce quebram o AEAD
        # no peer e zumbificam a conexao.
        self._send_lock = asyncio.Lock()
        self._http_closed = False
        # Geracoes realmente ativas por session_id (dentro do
        # _session_lock): guarda do _cancel_chat contra cancel
        # cruzado de request que ainda esperava o lock.
        self._active_sessions: set[str] = set()
        self._generation_tokens: dict[str, list] = {}
        self._waiters: list[_Waiter] = []
        self._bg_tasks: set = set()  # POSTs de resultado em background
        self._subscribed: set[str] = set()
        # pool modo auto: conexao DEDICADA a uma unica conversa (conv:*) —
        # qualquer invoke que chegar nela (sem psid divergente) e da dona,
        # venha no stream que vier (see _invoke_mine)
        self.dedicated = False
        # isolamento: lock POR SESSAO + roteamento de invokes por stream
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._stream_to_session: dict[int, str] = {}
        self._session_chat_stream: dict[str, int] = {}
        self._global_sub_stream: int | None = None
        self._primary_session_id: str | None = None
        self._routed_invokes: dict[str, None] = {}
        # invokes orfaos (chegaram sem nenhum waiter — fora de turno):
        # fila bounded por conexao + NDJSON parcial por stream + dedup
        self._orphan_invokes: deque = deque()
        self._orphan_leftovers: dict = {}
        self._orphan_seen: dict[str, float] = {}
        self._gen = 0
        self._global_subscribed = False
        self._known_sessions: set[str] = set()
        self._restoring = False
        # registro de device_commands por conexao (pool: 1 conversa por conn)
        self._reg_lock = asyncio.Lock()
        self._reg_gen = -1
        self._reg_commands: dict | None = None
        self._last_reg_args: tuple | None = None
        self._reg_inflight = False
        self._cookies_mtime: int = 0
        # COOKIE-02: serializa renew_session_cookies DESTA instancia
        # (jar/_cookies/_cookies_mtime sao estado dela); o arquivo em
        # si e protegido pelo lock por caminho (_cookie_file_lock),
        # adquirido dentro do renew — ordem fixa instancia -> arquivo,
        # nunca o inverso, sem deadlock com load/write avulsos.
        self._renew_lock = threading.RLock()
        # ONETAP-01: ultimo resultado do One-Tap e ultimo corpo
        # assigned do /api/session (expostos no /healthz via
        # keepalive_client). None ate a primeira tentativa/resposta.
        self.last_one_tap: dict | None = None
        self.last_session_info: dict | None = None
        self._heartbeat_task: asyncio.Task | None = None
        self._reader_task: asyncio.Task | None = None
        self._closed = False

    # ---------- HTTPS (autenticacao) ----------

    def _ensure_http(self) -> None:
        # Sob o lock da instancia (RLock: renew ja o segura e reentra
        # na mesma thread): stat->load->stat em loop. Se o mtime mudou
        # durante o load, o snapshot lido ja nasceu stale (write
        # concorrente no meio) e recarrega em vez de instalar
        # jar/_cookies velhos com o mtime novo escondendo o update.
        with self._renew_lock:
            self._ensure_http_locked()

    def _ensure_http_locked(self) -> None:
        try:
            hot = os.stat(self._cookies_file).st_mtime_ns \
                != self._cookies_mtime
        except OSError:
            hot = False
        if self._cookies and not hot:
            return
        self._install_cookies_from_disk_locked()

    def _install_cookies_from_disk_locked(self) -> None:
        # Instalacao incondicional a partir do DISCO (fonte da
        # verdade), sob _renew_lock: stat->load->stat em loop, set
        # _cookies/_cookies_mtime pos-load, swap do jar + headers.
        # Quem chama decide se vale a pena: _ensure_http_locked so
        # quando hot (mtime mudou) ou sem cookies; o renew chama
        # SEMPRE apos o write (resync forcado, ver la) porque mtime
        # sozinho nao garante deteccao (granularidade grossa do FS
        # pode colidir com o mtime do load inicial).
        domain = urlparse(self._origin).hostname or _COOKIE_DOMAIN
        cookies = self._cookies
        mtime = self._cookies_mtime
        for _ in range(10):
            try:
                mtime = os.stat(self._cookies_file).st_mtime_ns
            except OSError:
                mtime = self._cookies_mtime
            cookies = load_cookies(self._cookies_file, domain)
            try:
                mtime_depois = os.stat(self._cookies_file).st_mtime_ns
            except OSError:
                mtime_depois = mtime
            if mtime_depois == mtime:
                break
            mtime = mtime_depois
        else:
            # arquivo mudando sem parar: instala o ultimo snapshot mas
            # zera o mtime p/ a proxima chamada recarregar (nunca
            # esconde update atras de mtime sincronizado c/ snapshot
            # stale)
            mtime = 0
        self._cookies = cookies
        self._cookies_mtime = mtime
        # COOKIE-04: arquivo e a fonte — jar NOVO com dominio/path
        # reais, trocado de uma vez (swap atomico da referencia):
        # cookie removido no hot-reload nao segue no jar HTTP e
        # request concorrente nunca ve jar vazio/parcial.
        secure = urlparse(self._origin).scheme == "https"
        self._http.cookies = _jar_canonico(self._cookies, domain,
                                           secure=secure)
        self._http.headers.update({
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": f"{self._origin}/",
            "Origin": self._origin,
            "sec-fetch-dest": "empty", "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "Accept-Language": "pt-BR,pt;q=0.9",
        })

    def renew_session_cookies(self) -> tuple[int, bool]:
        """Keepalive da sessao logada: GET /api/session rotaciona os
        cookies de curta duracao via Set-Cookie (padrao muse2api
        renew_session). Sem isso a sessao expira em ~7 dias e so um
        arquivo de cookies novo resolve.

        200: merge dos Set-Cookie no jar + arquivo regravado
        atomicamente se algo mudou (os outros clients pegam pelo
        hot-reload de mtime; ESTA instancia resincroniza do disco
        apos o write, sem depender de mtime). 401/403: sessao
        rejeitada de verdade —
        retorna o status sem levantar, quem chama loga/conta.
        Retorna (status_http, cookies_mudaram). Sincrono (requests):
        chamar via asyncio.to_thread.

        Serializado por instancia (_renew_lock, COOKIE-02): dois
        renews concorrentes do mesmo client nao intercalam jar/
        _cookies. O lock do ARQUIVO so e tomado no load inicial e no
        write final (nao durante o GET): um write_cookies_atomic
        concorrente nao espera a rede e o merge final, sob o lock por
        caminho, preserva o update dele.
        """
        with self._renew_lock:
            return self._renew_session_cookies_locked()

    def _renew_session_cookies_locked(self) -> tuple[int, bool]:
        self._ensure_http()
        # ONETAP-01 (roubo muse2api): renovacao proativa do One-Tap
        # quando hatch_sess/device <15d ou one_tap <30d do fim. Sem
        # __Host-hatch_one_tap no jar isso e no-op (False rapido).
        tentou_onetap = False
        if _onetap_enabled():
            try:
                if needs_one_tap_renewal(self.cookies_expiry(),
                                         cookies=self._cookies):
                    tentou_onetap = True
                    self.renew_one_tap()
            except Exception:
                pass
        before = dict(self._cookies)
        expected, prazos = self._renew_snapshot()
        resp = self._renew_get()
        status = int(resp.status_code)
        # 401 com one_tap disponivel = hatch_sess venceu sem threshold
        # ter pegado (arquivo antigo, relogin externo): uma chance de
        # renovar via One-Tap e repetir o GET. muse2api renew_session.
        if (status == 401 and not tentou_onetap and _onetap_enabled()
                and ONE_TAP_COOKIE in self._cookies):
            ot = self.renew_one_tap()
            if ot.get("ok"):
                # O One-Tap ja pode ter trocado a sessao no disco.
                before = dict(self._cookies)
                expected, prazos = self._renew_snapshot()
                resp = self._renew_get()
                status = int(resp.status_code)
        if status != 200:
            return status, False
        # ONETAP-01: corpo assigned -> vm_state/wake (parse antes do
        # early-return de merge vazio: renew sem rotacao de cookies
        # ainda deve acordar VM adormecida e expor session_info).
        try:
            sj = resp.json()
        except Exception:
            sj = None
        acordar_vm = None
        if isinstance(sj, dict) and sj.get("status") == "assigned":
            vm_id = sj.get("vm_id")
            vm_state = sj.get("vm_state")
            self.last_session_info = {"vm_id": vm_id,
                                      "vm_state": vm_state,
                                      "at": time.time()}
            if (vm_state and vm_state != "RUNNING"
                    and vm_state != "DISABLED" and vm_id):
                # Wake so DEPOIS do merge de cookies (abaixo): o POST
                # deve sair com o hatch_vml rotacionado, nao o velho.
                acordar_vm = vm_id
        # O requests JA mergeou o Set-Cookie em self._http.cookies
        # durante o get() — validar so arquivo/_cookies nao basta:
        # invalido/expirado tem que sair do jar real (todas as
        # variantes dominio/path) antes de computar removals.
        domain = urlparse(self._origin).hostname or _COOKIE_DOMAIN
        secure = urlparse(self._origin).scheme == "https"
        pares_header, expirados, expiries = \
            _parse_set_cookies(resp, domain)
        raw_rotated = _response_cookies(resp)
        # header cru cobre o que resp.cookies perde (expirado some do
        # jar da resposta; invalido pode nem entrar nele)
        for name, value in pares_header.items():
            raw_rotated.setdefault(name, value)
        rotated = _filtrar_cookies_validos(raw_rotated, "renew")
        invalidos = {k for k in raw_rotated if k not in rotated}
        # COOKIE-04: expirado (header) ou rotacionado p/ vazio com
        # nome pre-existente = remocao, nao update p/ ''.
        vazios = {k for k, v in rotated.items()
                  if v == "" and k in before}
        removidos_explicitos = (expirados | vazios) & set(before)
        for name in expirados | removidos_explicitos:
            rotated.pop(name, None)  # expirado nunca volta como update
        updates = {k: v for k, v in rotated.items()
                   if before.get(k) != v or k in expiries}
        jar = getattr(self._http, "cookies", None)
        # purga invalido/expirado/vazio de todas as variantes; depois
        # restaura o valor antigo do invalido (rejeitar nao e apagar:
        # arquivo/_cookies preservam o OLD) e canoniza os rotacionados
        # validos (sem duplicata muse.ai + .muse.ai divergindo).
        _purgar_do_jar(jar, invalidos | expirados | vazios
                       | set(rotated))
        restaurar = {k: before[k] for k in invalidos
                     if k in before and k not in removidos_explicitos}
        if jar is not None and (restaurar or rotated):
            canonico = _jar_canonico({**restaurar, **rotated}, domain,
                                     secure=secure)
            if isinstance(jar, dict):
                jar.update(_jar_para_dict(canonico))
            else:
                for cookie in canonico:
                    try:
                        jar.set_cookie(cookie)
                    except Exception:
                        pass
        # COOKIE-04: nome que sumiu do jar (backend expirou) sai do
        # arquivo em vez de deixar linha orfa. So com evidencia (jar
        # populado, rotacao ou expiracao explicita), p/ jar vazio
        # espurio nao apagar o arquivo inteiro.
        jar_agora = _jar_para_dict(jar)
        if jar_agora or rotated or removidos_explicitos:
            removals = [k for k in before
                        if k not in jar_agora and k not in rotated]
        else:
            removals = []
        for name in removidos_explicitos:
            if name not in removals:
                removals.append(name)
        if not updates and not removals:
            self._wake_proativo(acordar_vm)
            return status, False
        for name in removals:
            self._cookies.pop(name, None)
        self._cookies.update(updates)
        # CAS com o snapshot `before`: write concorrente no MESMO
        # cookie durante o GET nao e sobrescrito/removido pelo merge
        changed = write_cookies_atomic(self._cookies_file, updates,
                                       removals=removals, domain=domain,
                                       expected=expected,
                                       expiries=expiries,
                                       expected_expiries=prazos)
        # Resync FORCADO do disco (sob _renew_lock), mudou ou nao:
        # o CAS pode ter pulado tudo (update vazio + removal
        # divergente do expected => sem regravar, mtime intacto) e
        # o _cookies/jar desta instancia ja foram mutados acima
        # (pop/update) — apostar no hot-reload por mtime do proximo
        # _ensure_http falha quando o mtime da escrita concorrente
        # colide com o do load inicial (granularidade grossa do FS,
        # CI windows-3.13): hot=False devolvia o in-memory stale
        # divergente do disco. Disco e a fonte da verdade: update
        # concorrente durante o GET, absorvido pelo CAS no arquivo,
        # entra agora tambem no in-memory/jar, e _cookies_mtime
        # fica o pos-load.
        self._install_cookies_from_disk_locked()
        self._wake_proativo(acordar_vm)
        return status, changed

    def _wake_proativo(self, vm_id) -> None:
        """Wake best-effort pos-renew (sem verify-GET extra: o
        proximo keepalive de 600s re-verifica o vm_state)."""
        if not vm_id:
            return
        try:
            self._api("POST", "/api/hatch/vm/wake",
                      {"vm_id": vm_id, "retry_count": 0,
                       "connect_attempt_id": uuid.uuid4().hex},
                      retries=1)
        except Exception as e:
            print(f"[keepalive] wake da VM falhou "
                  f"({type(e).__name__})", flush=True)

    def _renew_get(self):
        """GET /api/session do ciclo de renew (helper p/ o retry pos
        One-Tap). Mesmo contrato do GET anterior: timeout 20."""
        return self._http.get(f"{self._origin}/api/session", timeout=20)

    def cookies_expiry(self) -> dict:
        """Expiry unix por cookie (so >0) direto do arquivo Netscape
        (fonte da verdade), sob o lock de arquivo. O load normal
        descarta expirados e nao expõe vencimento; o One-Tap precisa
        dos dias restantes de hatch_sess/device/one_tap."""
        return self._renew_snapshot()[1]

    def _renew_snapshot(self) -> tuple[dict, dict]:
        """Valores e prazos para comparar o disco antes de gravar.

        Uma linha vencida fica no arquivo e falta no jar. Seu valor
        antigo serve apenas para comparar a linha, nunca para envio.
        O lock de arquivo e liberado antes de qualquer chamada de rede.
        """
        expected = dict(self._cookies)
        out: dict = {}
        domain = urlparse(self._origin).hostname or _COOKIE_DOMAIN
        try:
            with _cookie_file_lock(self._cookies_file):
                with open(self._cookies_file, encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        if line.startswith("#") and not line.startswith(
                                _HTTPONLY_PREFIX):
                            continue
                        parts = line.rstrip("\r\n").split("\t")
                        if len(parts) != 7:
                            continue
                        if not _dominio_corresponde(parts[0], domain):
                            continue
                        name = parts[5]
                        if _motivo_cookie_invalido(name, parts[6]):
                            continue
                        exp = _expiry_pos(parts[4])
                        if name not in self._cookies:
                            if exp is not None and exp <= time.time():
                                expected[name] = parts[6]
                            else:
                                expected.pop(name, None)
                        if exp is None:
                            out.pop(name, None)
                        else:
                            out[name] = int(exp) if exp.is_integer() else exp
        except OSError:
            pass
        return expected, out

    def _onetap_prune(self, motivo: str, expected: dict, prazos: dict) -> dict:
        """Remover apenas se o grupo de autenticação ainda for o do início da tentativa."""
        podado = False
        try:
            mudou = write_cookies_atomic(
                self._cookies_file, {}, removals=[ONE_TAP_COOKIE],
                domain=urlparse(self._origin).hostname or _COOKIE_DOMAIN,
                expected=expected, expected_expiries=prazos)
            # Recarregar também quando uma renovação concorrente impediu a poda.
            self._install_cookies_from_disk_locked()
            podado = mudou and ONE_TAP_COOKIE not in self._cookies
        except Exception:
            print("[onetap] falha ao confirmar poda no disco", flush=True)
        if podado:
            print("[onetap] cookie one_tap podado", flush=True)
        return {"ok": False, "reason": motivo, "pruned": podado}

    def renew_one_tap(self) -> dict:
        """Wrapper serializado do One-Tap: mesmo _renew_lock do
        keepalive (RLock, entao chamar de dentro do renew nao
        deadlocka). Registra last_one_tap {at, ok, reason, ...} em
        todos os desfechos, inclusive prune e gate desligado."""
        with self._renew_lock:
            try:
                resultado = self._renew_one_tap_locked()
            except Exception as e:
                resultado = {"ok": False, "reason": type(e).__name__}
            if not isinstance(resultado, dict):
                resultado = {"ok": False,
                             "reason": "resultado_invalido"}
            resultado.setdefault("ok", False)
            resultado.setdefault("reason", None)
            resultado["at"] = time.time()
            self.last_one_tap = resultado
            return resultado

    def _renew_one_tap_locked(self) -> dict:
        """ONETAP-01 (roubo muse2api, MIT): renovacao silenciosa da
        sessao via /api/auth/native/{restart,saved-accounts,
        one-tap-login} — reemite hatch_sess (+30d),
        __Host-hatch_one_tap (+90d) e device (+30d) sem relogin.
        Requer o cookie one_tap no jar; sem ele e no-op dormente.
        Nunca levanta; registra self.last_one_tap."""
        info = {"ok": False, "reason": None}
        self.last_one_tap = info
        if not _onetap_enabled():
            info["reason"] = "desativado (MUSE_ONETAP_RENEW=0)"
            return info
        self._ensure_http()
        if not self._cookies.get(ONE_TAP_COOKIE):
            info["reason"] = "sem __Host-hatch_one_tap no jar"
            return info
        expected, prazos = self._renew_snapshot()
        flow = {k: v for k, v in self._cookies.items()
                if v and k not in ("hatch_sess", "hatch_vml")
                and k not in EPHEMERAL_AUTH_COOKIES}
        # Sessao requests FRESCA com so o flow jar: os POSTs nativos
        # conflitam com hatch_sess/hatch_vml (muse2api limpa antes);
        # mandar pelo jar da instancia enviaria os dois de volta.
        s = requests.Session()
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/135.0.0.0 Safari/537.36",
            "Accept": "*/*",
            "Content-Type": "application/json",
            "Origin": self._origin,
            "Referer": f"{self._origin}/login",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        })
        domain = urlparse(self._origin).hostname or _COOKIE_DOMAIN
        expiries: dict = {}

        novos: dict = {}

        def _harvest(resp) -> dict:
            """Set-Cookie da resposta -> acumula em novos/flow.
            Header cru + resp.cookies (fake/resposta sem raw);
            expirado sai de novos/flow e nunca persiste. Efemero
            entra no flow (handshake) mas e descartado no merge."""
            pares, expirados, exps = _parse_set_cookies(resp, domain)
            for name in pares:
                expiries.pop(name, None)
            expiries.update(exps)
            raw = _response_cookies(resp)
            for name, value in pares.items():
                raw.setdefault(name, value)
            for name in expirados:
                raw.pop(name, None)
                novos.pop(name, None)
                flow.pop(name, None)
            validos = _filtrar_cookies_validos(
                {k: v for k, v in raw.items() if v != ""}, "onetap")
            novos.update(validos)
            flow.update(validos)
            return validos

        try:
            r1 = s.post(f"{self._origin}/api/auth/native/restart",
                        json={}, cookies=dict(flow), timeout=15,
                        allow_redirects=False)
            _harvest(r1)
            if r1.status_code not in (200, 201):
                info["reason"] = f"restart HTTP {r1.status_code}"
                return info
            try:
                j1 = r1.json()
            except Exception:
                j1 = None
            if not isinstance(j1, dict):
                info["reason"] = "restart sem JSON"
                return info
            csrf = j1.get("csrf_token")
            saved = j1.get("saved_accounts")
            if not (isinstance(csrf, str) and csrf):
                info["reason"] = "restart sem csrf_token"
                return info
            if not isinstance(saved, list) or not saved:
                r2 = s.post(f"{self._origin}/api/auth/native/saved-accounts",
                            json={}, cookies=dict(flow),
                            headers={"X-Hatch-CSRF-Token": csrf},
                            timeout=15, allow_redirects=False)
                _harvest(r2)
                if r2.status_code != 200:
                    info["reason"] = \
                        f"saved-accounts HTTP {r2.status_code}"
                    return info
                try:
                    j2 = r2.json()
                except Exception:
                    j2 = None
                if isinstance(j2, dict):
                    saved = j2.get("saved_accounts")
                elif isinstance(j2, list):
                    saved = j2
                else:
                    info["reason"] = "saved-accounts sem JSON"
                    return info
            cand = None
            for item in saved if isinstance(saved, list) else []:
                if (isinstance(item, dict)
                        and isinstance(item.get("saved_account_id"), str)
                        and item["saved_account_id"]
                        and item.get("one_tap_available", True) is not False):
                    cand = item
                    break
            if not cand:
                info["reason"] = "sem saved_account candidato"
                return info
            r3 = s.post(f"{self._origin}/api/auth/native/one-tap-login",
                        json={"saved_account_id": cand["saved_account_id"],
                              "security_key_related_origins": False},
                        cookies=dict(flow),
                        headers={"X-Hatch-CSRF-Token": csrf},
                        timeout=20, allow_redirects=False)
            _harvest(r3)
            try:
                j3 = r3.json()
            except Exception:
                j3 = {}
            # Falha de auth definitiva poda, venha em 200 ou erro.
            if isinstance(j3, dict):
                if j3.get("one_tap") == "unavailable":
                    return self._onetap_prune(
                        f"unavailable ({j3.get('reason') or 'sem motivo'})",
                        expected, prazos)
                if j3.get("registration_state") == "two_factor_required":
                    return self._onetap_prune("two_factor_required", expected, prazos)
                if j3.get("reactivation_required") is True:
                    return self._onetap_prune("reactivation_required", expected, prazos)
            if r3.status_code not in (200, 201, 302, 303):
                # HTTP de erro pode ser transitorio (5xx/rede): nao
                # poda o one-tap; so falha de auth definitiva poda.
                info["reason"] = f"one-tap-login HTTP {r3.status_code}"
                return info
            # novos ja acumula o harvest de TODAS as respostas
            # (restart/saved-accounts/login); efemeros fora do merge.
            novos = {k: v for k, v in novos.items()
                     if k not in EPHEMERAL_AUTH_COOKIES}
            if not novos.get("hatch_sess"):
                # Sem hatch_sess nao e prova de one-tap morto: nao
                # poda (o keepalive tenta de novo no proximo ciclo).
                info["reason"] = "one-tap ok mas hatch_sess nao voltou"
                return info
            antes = dict(self._cookies)
            updates = {k: v for k, v in novos.items()
                       if antes.get(k) != v or k in expiries}
            removidos = [k for k in EPHEMERAL_AUTH_COOKIES
                         if k in antes]
            if not updates and not removidos:
                info["ok"] = True
                info["reason"] = "cookies inalterados"
                return info
            # Publicar no cliente somente depois da escrita atomica.
            mudou = write_cookies_atomic(
                self._cookies_file, updates, removals=removidos,
                domain=domain, expected=expected, expected_expiries=prazos,
                expiries={k: expiries[k] for k in updates
                          if k in expiries})
            self._install_cookies_from_disk_locked()
            info["arquivo"] = mudou
            prazo = expiries.get("hatch_sess")
            if (self._cookies.get("hatch_sess") != novos["hatch_sess"]
                    or (prazo is not None and
                        self.cookies_expiry().get("hatch_sess") != int(prazo))):
                info["reason"] = "sessao recebida nao confirmada no disco"
                return info
            info["ok"] = True
            info["rotated"] = sorted(
                k for k, v in updates.items()
                if antes.get(k) != v and self._cookies.get(k) == v)
            print(f"[onetap] sessao conferida (arquivo_alterado={mudou})",
                  flush=True)
            return info
        except Exception as exc:
            # So o tipo: str(exc) de rede pode carregar URL/headers.
            info["reason"] = type(exc).__name__
            return info

    @staticmethod
    def _retry_after_s(headers) -> float | None:
        """Retry-After em segundos (cap 30s) ou None se ausente/
        ilegivel. Aceita delta-seconds e HTTP-date."""
        raw = None
        try:
            raw = headers.get("Retry-After") or headers.get("retry-after")
        except Exception:
            raw = None
        if raw is None:
            return None
        try:
            return max(0.0, min(30.0, float(raw)))
        except (TypeError, ValueError):
            pass
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(str(raw))
            if dt is not None:
                return max(0.0, min(30.0, dt.timestamp() - time.time()))
        except Exception:
            pass
        return None

    def _api(self, method: str, path: str, json_body=None, retries: int = 5):
        self._ensure_http()
        last = None
        last_status = None
        for i in range(retries):
            ultima = i >= retries - 1
            try:
                r = self._http.request(method, f"{self._origin}{path}",
                                       json=json_body, timeout=20)
            except requests.RequestException as e:
                # Falha de rede e transitoria: retenta com backoff.
                last_status = None
                last = f"rede: {e}"
                if not ultima:
                    time.sleep(2 + 2 * i)
                continue
            if r.status_code == 200 and "json" in (r.headers.get("content-type") or ""):
                try:
                    data = r.json()
                except ValueError:
                    last_status = int(r.status_code)
                    last = f"{r.status_code}: json invalido"
                    if not ultima:
                        time.sleep(2 + 2 * i)
                    continue
                # P03: 2xx autenticado = recovery explícito — limpa o
                # sinal de auth rejeitada (erro posterior na janela não
                # herda a classificação antiga sem evidência própria)
                metrics.note_auth_ok()
                return data
            last_status = int(r.status_code)
            last = f"{r.status_code}: {r.text[:120]}"
            # 4xx nao retenta (401/403/404 nao se resolvem esperando);
            # excecao: 429 com Retry-After, que manda esperar e tentar
            # de novo. 5xx retenta; Retry-After, se presente, manda no
            # delay (cap 30s). Sem sleep apos a ultima tentativa.
            retry_after = self._retry_after_s(r.headers)
            if 400 <= last_status < 500 and not (
                    last_status == 429 and retry_after is not None):
                break
            if not ultima:
                time.sleep(retry_after if retry_after is not None
                           else 2 + 2 * i)
        # 401/403 = sessao rejeitada: sinaliza o watchdog (o probe pode
        # ver so TimeoutError e nunca o 401 no texto do erro). P03: a
        # categoria (401 x 403) acompanha o sinal — instrucao do
        # marcador diferente (expirou x permissao/estado de conta).
        if last_status in (401, 403):
            metrics.note_auth_rejected(last_status)
        raise MuseError(f"API {path} falhou: {last}",
                        status=last_status, kind="api")

    def fetch_voyager_token(self) -> str:
        """Single attempt for a new dictation; never share this with the chat pool."""
        self._check_closed()
        result = self._api("POST", "/api/hatch/voice/voyager-token", retries=1)
        token = result.get("token") if isinstance(result, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise MuseError("invalid dictation response")
        return token

    def discover_vm(self) -> str:
        data = self._api("GET", "/api/session")
        vm_id = data.get("vm_id")
        if not vm_id:
            for vm in data.get("vms", []):
                if vm.get("endpoint_url"):
                    vm_id = vm.get("vm_id") or vm.get("id")
                    break
        if not vm_id:
            raise MuseError("nenhuma VM encontrada na sessao")
        self._vm_id = vm_id
        return vm_id

    def _fresh_token(self, force: bool = False) -> tuple[str, str]:
        sh = self._shared
        if sh is not None and not force:
            with sh["lock"]:
                if not self._vm_id and sh.get("vm_id"):
                    self._vm_id = sh["vm_id"]
                if sh.get("token") and \
                        (time.time() - sh.get("at", 0.0)) < TOKEN_TTL_S - 120:
                    return sh["token"], sh.get("notary", "")
        token, notary = self._fetch_token_remote()
        if sh is not None:
            with sh["lock"]:
                sh["vm_id"] = self._vm_id
                sh["token"] = token
                sh["notary"] = notary
                sh["at"] = time.time()
        return token, notary

    def _fetch_token_remote(self) -> tuple[str, str]:
        if not self._vm_id:
            self.discover_vm()
        data = self._api("POST", "/api/hatch/token",
                         {"vmAddress": f"{self._vm_id}.metaaivm.com",
                          "vmName": self._vm_id})
        token = data.get("token")
        if not token:
            raise MuseError("token ausente na resposta")
        notary = data.get("notary_token") or ""
        if not notary:
            d2 = self._api("POST", "/api/hatch/noise-notary-token",
                           {"vmName": self._vm_id})
            notary = d2.get("notaryToken", "")
        return token, notary

    def _wake_vm(self) -> None:
        """Best-effort: acorda a VM adormecida."""
        try:
            self._api("POST", "/api/hatch/vm/wake", {"vm_id": self._vm_id},
                      retries=1)
        except MuseError:
            pass

    def _token_valid(self) -> bool:
        return bool(self._token) and (time.time() - self._token_at) < TOKEN_TTL_S - 120

    # ---------- WebSocket + Noise ----------

    @staticmethod
    def _ws_err_safe(e: Exception) -> str:
        """Sanitiza excecao de websocket (S9 do review seguranca): a lib
        pode embutir a URL completa — e a query carrega auth_token e
        notary_token. Corta tudo a partir do '?' da URL, se houver."""
        s = str(e)
        i = s.find("?")
        return s[:i] if i >= 0 else s

    def _ws_url(self) -> str:
        q = {"vm_id": self._vm_id, "auth_token": self._token,
             "notary_token": self._notary, "app_id": APP_ID,
             "app_version": APP_VERSION, "request_id": str(uuid.uuid4())}
        return f"wss://{GATEWAY}{NOISE_PATH}?{urlencode(q)}"

    def _check_closed(self) -> None:
        # close() seta _closed ANTES de tomar _lock; connect, que
        # segura _lock durante o handshake, recheca apos cada await
        # p/ nao instalar ws/reader/heartbeat num client ja fechado
        # (ressurreicao pos-close).
        if self._closed:
            raise MuseError("client fechado")

    async def connect(self, force_new_token: bool = False) -> None:
        if self._closed:
            raise MuseError("client fechado")
        async with self._lock:
            self._check_closed()
            if self.ws is not None:
                if _ws_alive(self.ws):
                    return
                # zumbi: limpa inline (ja estamos sob _lock)
                dead, self.ws, self.transport = self.ws, None, None
                if self._reader_task and self._reader_task is not asyncio.current_task():
                    self._reader_task.cancel()
                self._reader_task = None
                try:
                    await dead.close()
                except Exception:
                    pass
                self._check_closed()
            if force_new_token or not self._token_valid():
                self._token, self._notary = await asyncio.to_thread(
                    self._fresh_token, force_new_token)
                self._token_at = time.time()
                self._check_closed()  # close durante o fetch de token
            try:
                ws = await websockets.connect(
                    self._ws_url(), additional_headers={"User-Agent": UA},
                    open_timeout=20, close_timeout=5)
            except Exception as e:
                self._check_closed()  # close durante o connect: nao acorda
                if "502" in str(e) or "101" not in str(e):
                    # VM pode estar dormindo: acorda e tenta de novo
                    await asyncio.to_thread(self._wake_vm)
                    self._check_closed()
                    await asyncio.sleep(10)
                    self._check_closed()
                    try:
                        ws = await websockets.connect(
                            self._ws_url(), additional_headers={"User-Agent": UA},
                            open_timeout=20, close_timeout=5)
                    except Exception as e2:
                        self._check_closed()  # fechado manda no erro
                        # S9 do review seguranca: a excecao pode embutir a
                        # URL completa (com auth_token/notary_token na
                        # query) — sanitize antes de virar MuseError
                        raise MuseError(f"ws falhou (pos-wake): {self._ws_err_safe(e2)}")
                else:
                    raise MuseError(f"ws falhou: {self._ws_err_safe(e)}")
            if self._closed:  # close durante o connect: nao segue
                try:
                    await ws.close()
                except Exception:
                    pass
                raise MuseError("client fechado")
            try:
                hs = NoiseXX()
                hs.initialize()
                msg1 = hs.write_message1(
                    bytes([0x0a, 0x20]) + uuid.uuid4().bytes + uuid.uuid4().bytes[:16])
                await ws.send(msg1)
                self._check_closed()
                raw2 = bytes(await asyncio.wait_for(ws.recv(), timeout=20))
                self._check_closed()
                hs.read_message2(raw2)
                await ws.send(hs.write_message3(b""))
                self._check_closed()
                tx, rx = hs.split()  # sem await daqui ate instalar
            except BaseException as e:
                # muse M1 (r-obs2): cancelamento (wait_for do probe,
                # shutdown) TAMBEM fecha o ws — except Exception deixava
                # o socket aberto e o cliente recriado a cada probe
                try:
                    await ws.close()
                except BaseException:
                    pass
                if not isinstance(e, Exception):
                    raise  # CancelledError/KeyboardInterrupt propagam
                if self._closed:
                    raise MuseError("client fechado")
                raise MuseError(f"handshake falhou: {self._ws_err_safe(e)}")
            if self._closed:  # ultima barreira antes de instalar
                try:
                    await ws.close()
                except Exception:
                    pass
                raise MuseError("client fechado")
            self.ws = ws
            self.transport = NoiseTransport(tx, rx)
            self._known_sessions.update(self._subscribed)
            self._subscribed.clear()
            self._stream_to_session.clear()
            self._session_chat_stream.clear()
            self._global_sub_stream = None
            self._routed_invokes.clear()
            self._orphan_leftovers.clear()
            self._gen = getattr(self, "_gen", 0) + 1
            self._global_subscribed = False
            self._reader_task = asyncio.create_task(self._reader_loop())
            if self._heartbeat_task is None or self._heartbeat_task.done():
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def close(self) -> None:
        # _closed ANTES do lock: connect em handshake (segurando
        # _lock) ve o fechamento na proxima rechecagem e aborta sem
        # instalar nada; o teardown em si roda sob _lock, serializado
        # com connect/_disconnect. Idempotente.
        self._closed = True
        lock = getattr(self, "_lock", None)
        if lock is None:
            lock = self._lock = asyncio.Lock()
        cancelled = []
        async with lock:
            atual = asyncio.current_task()
            for t in (self._reader_task, self._heartbeat_task):
                if t and t is not atual:
                    t.cancel()
                    cancelled.append(t)
            self._reader_task = None
            self._heartbeat_task = None
            if self.ws:
                ws, self.ws, self.transport = self.ws, None, None
                try:
                    await ws.close()
                except Exception:
                    pass
            else:
                self.transport = None
            if not getattr(self, "_http_closed", False):
                self._http_closed = True
                http = getattr(self, "_http", None)
                if http is not None:
                    try:
                        http.close()  # requests.Session
                    except Exception:
                        pass
        # The reader takes this same lock in its disconnect handler.
        if cancelled:
            await asyncio.gather(*cancelled, return_exceptions=True)

    async def _disconnect(self, gen: int | None = None) -> bool:
        if gen is not None and gen != self._gen:
            return False
        async with self._lock:
            if gen is not None and gen != self._gen:
                return False
            if self._reader_task:
                if self._reader_task is not asyncio.current_task():
                    self._reader_task.cancel()
                self._reader_task = None
            if self.ws:
                ws, self.ws, self.transport = self.ws, None, None
                try:
                    await ws.close()
                except Exception:
                    pass
            else:
                self.transport = None
            return True

    async def _after_reconnect(self) -> None:
        if self._restoring or self.ws is None:
            return
        if getattr(self, "_reg_inflight", False):
            # registro ja em voo neste call-chain (impl sob _reg_lock):
            # re-registrar aqui deadlocksria na lock nao-reentrante
            return
        self._restoring = True
        try:
            for sid in list(self._known_sessions):
                if sid not in self._subscribed:
                    try:
                        await self.subscribe(sid)
                    except Exception as e:
                        print(f"[client] re-subscribe {sid[:8]} falhou: {e!r}", flush=True)
            if self._last_reg_args and self._reg_gen != self._gen:
                cmds, nid, dn = self._last_reg_args
                try:
                    await self.register_device_commands(cmds, node_id=nid, display_name=dn)
                except Exception as e:
                    print(f"[client] re-registro pos-reconnect falhou: {e!r}", flush=True)
        finally:
            self._restoring = False

    async def _connect_restored(self) -> None:
        gen = self._gen
        await self.connect()
        if self._gen != gen and gen != 0:
            await self._after_reconnect()

    async def _reader_loop(self) -> None:
        """Decodifica frames e faz broadcast para os waiters."""
        ws, transport, gen = self.ws, self.transport, self._gen
        try:
            while True:
                raw = bytes(await ws.recv())
                try:
                    resp = transport.decrypt_frame(raw)
                except Exception:
                    break  # finally disconnects and wakes all waiters
                if resp is not None:
                    matched = 0
                    for w in list(self._waiters):
                        # offer com teto: waiter cheio descarta e
                        # conta dropped; so entrega conta como matched
                        # (invoke descartado cai no orphan capture).
                        if w.matches(resp) and w.offer(resp):
                            matched += 1
                    if (matched == 0 and resp.kind == "body_chunk" and resp.body
                            and (resp.stream_id in self._orphan_leftovers
                                 or not resp.body.endswith(b"\n") or b'"client.invoke"' in resp.body)):
                        # invoke chegou sem nenhum waiter casando: fora da
                        # janela de grace (multi-invoke atrasado) ou
                        # generator ja fechado. NAO descarta mais: enfileira
                        # pra o continue_turn seguinte drenar e responder.
                        try:
                            self._orphan_capture(resp.stream_id, resp.body)
                        except (MuseError, RecursionError):
                            self._orphan_leftovers.pop(resp.stream_id, None)
        except websockets.ConnectionClosed:
            pass
        except asyncio.CancelledError:
            pass
        finally:
            # avisa todos os waiters; guarda de geracao impede matar conn nova
            gone = Response("reset", 0, reset_reason="disconnected")
            for w in list(self._waiters):
                w.offer(gone)  # reset expulsa o velho se fila cheia
            try:
                await self._disconnect(gen=gen)
            except Exception:
                pass

    def _orphan_unsee(self, iid: str, motivo: str,
                      ts: float | None = None) -> None:
        """Release falhou: tira do dedup para o reenvio do backend nao
        ficar bloqueado sem resposta (muse M5: invoke_result NAO levanta
        em status != 200 — so loga; sem isso o hang de 125s voltava).
        ts (gemini baixa 4): timestamp da captura ORIGINAL — se o iid foi
        re-capturado depois (marca nova no _orphan_seen com outro ts), o
        pop NAO roda (so a primeira release vale para a primeira marca)."""
        if (ts is not None
                and iid in self._orphan_seen
                and self._orphan_seen[iid] != ts):
            return  # marca e de uma recaptura posterior — nao limpar
        self._orphan_seen.pop(iid, None)
        self._routed_invokes.pop(iid, None)
        print(f"[{_now()}] [client.orphan] {motivo}: release de {iid[:8]} "
              f"falhou — removido do dedup (reenvio recapturavel)",
              flush=True)

    def _orphan_capture(self, stream_id: int, body: bytes) -> None:
        """client.invoke sem nenhum waiter (fora de turno): enfileira.

        Chamado inline pelo _reader_loop (metodo SYNC — roda na task do
        reader, mesmo event loop; nao e thread — baixa 11 do review).
        Parse NDJSON com leftovers
        proprios por stream — so alimentados quando o chunk casou no
        branch SEM WAITER (chunk com waiter que termine no meio de uma
        linha de invoke e edge case aceito: o invoke completo chega no
        chunk seguinte e a linha inteira parseia la). Dedup por
        invoke_id (o backend reenvia invoke pendente); fila bounded
        (ORPHAN_QUEUE_MAX, FIFO — o mais novo vale mais que o mais
        velho) e TTL no drain.
        """
        for line in _ndjson_lines(self._orphan_leftovers, stream_id, body):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") != "event" or ev.get("event") != "client.invoke":
                continue
            p = ev.get("payload")
            if not isinstance(p, dict) or not isinstance(p.get("invoke_id"), str):
                continue
            iid = p["invoke_id"]
            if not iid:
                # sem id nao ha como responder nem dedupar; registrar no
                # log so pra nao sumir do forense
                print(f"[{_now()}] [reader.diag] client.invoke SEM WAITER "
                      f"sem invoke_id (descartado) cmd={p.get('command_id')} "
                      f"stream={stream_id}", flush=True)
                continue
            now = time.monotonic()
            if iid in self._orphan_seen or iid in self._routed_invokes:
                continue  # reenvio de invoke ja enfileirado/liberado
            self._orphan_seen[iid] = now
            while len(self._orphan_seen) > 100:
                self._orphan_seen.pop(next(iter(self._orphan_seen)))
            self._orphan_invokes.append((now, ev))
            while len(self._orphan_invokes) > self.ORPHAN_QUEUE_MAX:
                ts_old, ev_old = self._orphan_invokes.popleft()
                iid_old = str((ev_old.get("payload") or {}).get(
                    "invoke_id") or "")
                # review gemini (media 4): evictado NAO pode ficar preso no
                # _orphan_seen sem resposta — backend reenviaria e o dedup
                # bloquearia, voltando o hang de 125s que o fix zumbi
                # eliminou. Libera com result_unknown em background (mesmo
                # racional dos velhos do drain). ts_old guarda a marca
                # original pra _orphan_unsee nao limpar recaptura tardia.
                if iid_old:
                    async def _rel(iid=iid_old, ts_old=ts_old):
                        try:
                            res = await self.invoke_result(iid, None)
                            if (not isinstance(res, dict)
                                    or res.get("status") != 200):
                                self._orphan_unsee(iid, "overflow",
                                                   ts=ts_old)
                        except Exception as e:
                            self._orphan_unsee(iid, "overflow", ts=ts_old)
                            print(f"[{_now()}] [client.orphan] release "
                                  f"(overflow) {iid[:8]} falhou: {e!r}",
                                  flush=True)
                    t = asyncio.ensure_future(_rel())
                    self._bg_tasks.add(t)
                    t.add_done_callback(self._bg_tasks.discard)
                print(f"[{_now()}] [reader.diag] orphan evictado por "
                      f"overflow invoke={iid_old[:8]} release em bg",
                      flush=True)
            print(f"[{_now()}] [reader.diag] client.invoke SEM WAITER -> "
                  f"enfileirado (orphan) invoke={iid[:8]} "
                  f"cmd={p.get('command_id')} "
                  f"fila={len(self._orphan_invokes)} "
                  f"waiters={len(self._waiters)} "
                  f"stream={stream_id}", flush=True)

    async def _drain_orphans(self, session_id: str) -> list:
        """Drena a fila de orfaos no inicio de uma continuacao.

        Frescos (age <= ORPHAN_TTL_S): viram eventos client.invoke da
        continuacao (o gateway encaminha como tool_calls do agente, que
        responde na rodada seguinte — o ciclo de continuacao sobrevive).
        Velhos: invoke-result result_unknown em background — o backend
        solta a espera de 125s sem pista; ok=False/result_unknown e
        latente de proposito (nao induz retry cego de escrita).

        muse baixa 3 (validacao): fresh tambem devolve (ts, ev) — a
        release de abort usa o ts DA FILA, nao uma re-leitura do
        _orphan_seen (invariante implcita de que a marca da captura e
        o mesmo `now` da fila nao precisaria existir).
        """
        if not self._orphan_invokes:
            return []
        now = time.monotonic()
        fresh, stale = [], []  # ambos guardam (ts, ev)
        for _ in range(len(self._orphan_invokes)):
            ts, ev = self._orphan_invokes.popleft()
            owner = (ev.get("payload") or {}).get("session_id")
            if owner and str(owner) != session_id:
                self._orphan_invokes.append((ts, ev))
            elif now - ts <= self.ORPHAN_TTL_S:
                iid = ev["payload"]["invoke_id"]
                if iid in self._routed_invokes:
                    continue
                self._mark_routed(iid)
                fresh.append((ts, ev))
            else:
                stale.append((ts, ev))
        if stale:
            async def _release():
                for ts_old, ev in stale:
                    iid = str((ev.get("payload") or {}).get("invoke_id") or "")
                    if not iid:
                        continue
                    try:
                        res = await self.invoke_result(iid, None)
                        if (not isinstance(res, dict)
                                or res.get("status") != 200):
                            self._orphan_unsee(iid, "stale", ts=ts_old)
                    except Exception as e:
                        self._orphan_unsee(iid, "stale", ts=ts_old)
                        print(f"[{_now()}] [client.orphan] release "
                              f"{iid[:8]} falhou: {e!r}", flush=True)

            t = asyncio.ensure_future(_release())
            self._bg_tasks.add(t)
            t.add_done_callback(self._bg_tasks.discard)
        for ts, ev in fresh:
            (ev.setdefault("payload", {})).setdefault("session_id",
                                                      session_id)
        if fresh or stale:
            print(f"[{_now()}] [client.orphan] drenados p/ continuacao "
                  f"session={session_id[:8]}: fresh={len(fresh)} "
                  f"stale_liberados={len(stale)}", flush=True)
        return fresh


    async def _heartbeat_loop(self) -> None:
        fails = 0
        try:
            while True:
                await asyncio.sleep(HEARTBEAT_S)
                if self.ws is None:
                    fails = 0
                    continue
                gen = self._gen
                try:
                    status, _ = await self.request("POST", "/api/ping",
                                       body=b'{"presence":"away"}',
                                       timeout=15, _retry=False)
                    if status != 200:
                        raise MuseError(f"ping status {status}")
                    fails = 0
                except Exception:
                    fails += 1
                    if fails >= 2:
                        fails = 0
                        await self._disconnect(gen=gen)
        except asyncio.CancelledError:
            pass

    # ---------- waiters ----------

    def _register(self, pred) -> _Waiter:
        w = _Waiter(pred)
        self._waiters.append(w)
        return w

    def _unregister(self, w: _Waiter) -> None:
        try:
            self._waiters.remove(w)
        except ValueError:
            pass

    async def client_invokes(self):
        """Async generator de payloads client.invoke, fora de turno.

        E o consumo permanente da presenca (muse/presence.py): mesmo
        padrao de parsing do chat() — waiter broadcast + NDJSON com
        leftovers por stream — mas SEM casar sessao: nesta conexao
        dedicada, todo invoke que chega e do set read-only registrado
        nela. Termina quando a conexao cai (reset disconnected); quem
        chama (supervisor) reconecta, re-registra e cria um gerador
        novo. Nao altera chat/continue_turn: waiter proprio, removido
        no finally.
        """
        w = self._register(lambda r: True)
        leftovers: dict[int, bytes] = {}
        try:
            while True:
                resp = await w.queue.get()
                if resp.kind == "reset":
                    if resp.reset_reason == "disconnected":
                        return
                    continue
                if resp.kind != "body_chunk" or not resp.body:
                    continue
                for line in _ndjson_lines(leftovers, resp.stream_id,
                                          resp.body, presence=True):
                    line = line.strip()
                    if not line.startswith("{"):
                        continue
                    # sem dedupe de linha (diferente do chat): invoke
                    # repetido tem que chegar ao dispatcher, que
                    # responde o resultado em cache por invoke_id
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("type") != "event":
                        continue
                    if ev.get("event") == "client.invoke":
                        yield ev.get("payload") or {}
        finally:
            self._unregister(w)

    # ---------- RPC ----------

    def _headers_for(self, method: str) -> list[tuple[str, str]]:
        h = [("x-app-id", APP_ID),
             ("x-request-id", str(uuid.uuid4())),
             ("Accept-Language", "pt-BR,pt;q=0.9"),
             ("Accept-Encoding", "identity")]
        if method != "GET":
            h.append(("Content-Type", "application/json"))
        return h

    async def _send(self, method: str, path: str, body: bytes = b"") -> int:
        # Lock cobre da cifra (nonce TX incrementa em
        # encrypt_http_request) ate o ultimo ws.send: ordem de nonce
        # == ordem de envio, mesmo com heartbeat/invoke_result/chat
        # concorrentes. Sem isso os frames intercalam fora de ordem,
        # o AEAD falha no peer e a conexao vira zumbi. Contencao
        # baixa: frames sao rapidos.
        lock = getattr(self, "_send_lock", None)
        if lock is None:  # objeto montado sem __init__ (testes)
            lock = self._send_lock = asyncio.Lock()
        async with lock:
            ws, transport = self.ws, self.transport
            if ws is None or transport is None:
                raise MuseError("_send sem conexao")
            stream_id, frames = transport.encrypt_http_request(
                method, path, self._headers_for(method), body)
            try:
                for f in frames:
                    await asyncio.wait_for(ws.send(f), timeout=30)
            except (websockets.ConnectionClosed, OSError, asyncio.TimeoutError) as exc:
                if method == "POST" and path == "/chat/stream":
                    raise _ChatWriteUncertain() from exc
                raise
            return stream_id

    async def request(self, method: str, path: str, body: bytes = b"",
                      timeout: float = 60.0, _retry: bool = True):
        """Request/response unico (usa waiter por stream_id)."""
        status, data, complete = await self.request_full(
            method, path, body, timeout, _retry=_retry)
        if not complete and 200 <= status < 300:
            raise MuseError("incomplete response body", status=502, kind="incomplete_response")
        return status, data

    async def request_full(self, method: str, path: str,
                           body: bytes = b"", timeout: float = 60.0,
                           cap: int = 0, _retry: bool = True
                           ) -> tuple[int, bytes, bool]:
        """request() + completude do corpo + teto DURANTE a recepcao.

        muse M6 (r6, validacao fase 2): client.request devolvia corpo
        PARCIAL (timeout/reset no meio do body) indistinguivel de
        completo — status 200 com o que juntou. Devolve
        (status, corpo, corpo_completo): complete=True so com end_body;
        cap>0 para de acumular ao exceder (complete=False). muse M3
        (r7): cap conferido ANTES do break de end_body (frame unico
        grande "completo" nao escapa); retry desconectado desregistra o
        waiter VELHO antes de reabrir (a fila dele prendia refs de
        todos os frames broadcast durante o retry). Nota: abort por
        cap nao envia reset do stream — o daemon termina de enviar pro
        vazio (sem waiter, o dispatcher descarta); banda desperdicada,
        RAM limitada."""
        await self._connect_restored()
        w = self._register(lambda r: True)  # antes do _send: nada se perde
        status, parts = 0, []
        complete = False
        total = 0
        try:
            stream_id = await self._send(method, path, body)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    resp = await asyncio.wait_for(w.queue.get(), timeout=max(0.1, deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    break
                if resp.reset_reason != "disconnected" and resp.stream_id != stream_id:
                    continue
                if resp.kind == "response":
                    status = resp.status
                    if resp.body:
                        parts.append(resp.body)
                        total += len(resp.body)
                        if cap and total > cap:
                            break  # over cap: complete fica False
                    if resp.end_body:
                        complete = True
                        break
                elif resp.kind == "body_chunk":
                    if resp.stream_id == stream_id:
                        parts.append(resp.body)
                        total += len(resp.body)
                        if cap and total > cap:
                            break
                        if resp.end_body:
                            complete = True
                            break
                elif resp.kind == "reset":
                    if resp.reset_reason == "disconnected":
                        if method.upper() != "GET":
                            # Nao idempotente (POST invoke-result/
                            # register/subscribe/cancel...): o pedido
                            # pode ter executado antes da queda;
                            # reenviar o mesmo body duplicaria o side
                            # effect. Levanta e o caller decide.
                            raise MuseError(
                                f"request {method} {path}: conexao "
                                "caiu apos o envio; nao reenviado "
                                "(metodo nao idempotente)",
                                kind="disconnected")
                        if _retry:
                            # GET idempotente: reenvio seguro. Reader ja
                            # desconectou (gen); nao matar conn nova.
                            # muse M3 (r7): tira o waiter VELHO da lista
                            # antes — sem ninguem drenando, ele prendia
                            # refs dos frames do retry inteiro
                            self._unregister(w)
                            return await self.request_full(
                                method, path, body, timeout, cap,
                                _retry=False)
                        break
                    if resp.stream_id == stream_id:
                        break
        finally:
            self._unregister(w)
        return status, b"".join(parts), complete

    # ---------- chat ----------

    async def _await_response(self, stream_id: int, timeout: float = 20, w=None):
        """Espera so o frame de response da stream (o corpo pode seguir vivo
        por horas — subscriptions nunca fecham end_body)."""
        own = w is None
        if own:
            w = self._register(lambda r: True)
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    resp = await asyncio.wait_for(
                        w.queue.get(), timeout=max(0.1, deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    return None
                if resp.reset_reason != "disconnected" and resp.stream_id != stream_id:
                    continue
                if resp.kind in ("response", "reset"):
                    return resp
            return None
        finally:
            if own:
                self._unregister(w)

    async def _subscribe_stream(self, payload: dict) -> int:
        """POST /chat/subscribe devolvendo o stream_id (subscription viva).

        NAO usa request(): ele esperaria 30s por end_body que nunca chega.
        """
        body = json.dumps(payload).encode()
        w = self._register(lambda r: True)
        try:
            stream_id = await self._send("POST", "/chat/subscribe", body)
            resp = await self._await_response(stream_id, timeout=30, w=w)
        finally:
            self._unregister(w)
        if resp is None or resp.kind != "response":
            raise MuseError("subscribe: sem response (timeout)")
        if resp.status != 200:
            raise MuseError(
                f"subscribe falhou: {resp.status} {resp.body[:200]!r}",
                status=int(resp.status), kind="subscribe")
        return stream_id

    async def subscribe(self, session_id: str) -> None:
        """Inscreve na sessao (sem replay) e mapeia stream -> sessao.

        O mapeamento e o que roteia client.invoke (payload sem session_id)
        para a conversa certa quando ha turnos paralelos.
        """
        self._known_sessions.add(session_id)
        if session_id in self._subscribed:
            return
        payload = {"session_id": session_id,
                   "capabilities": ["delta_stream", "chat_cancel"]}
        stream_id = await self._subscribe_stream(payload)
        self._subscribed.add(session_id)
        self._stream_to_session[stream_id] = session_id

    def _session_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._session_locks.get(session_id)
        if lock is None:
            lock = self._session_locks[session_id] = asyncio.Lock()
        return lock

    # ---------- geracao ativa (guarda do _cancel_chat) ----------
    # _generation_tokens[sid] = lista de [token, cancel_pendente] na
    # ordem de inicio. Token nasce dentro do _session_lock (geracao
    # de fato comecou) e sai no fim dela; se o fim pede cancel, o
    # token fica marcado pendente ate o _cancel_chat agendado rodar
    # (ele consome o token). _active_sessions espelha os sids com
    # token vivo/pendente.

    def _active_start(self, session_id: str):
        token = object()
        tokens = getattr(self, "_generation_tokens", None)
        if tokens is None:
            tokens = self._generation_tokens = {}
        tokens.setdefault(session_id, []).append([token, False])
        active = getattr(self, "_active_sessions", None)
        if active is None:
            active = self._active_sessions = set()
        active.add(session_id)
        return token

    def _active_finish(self, session_id: str, token,
                       cancel: bool) -> bool:
        """Fecha o token da geracao. cancel=True marca pendente e
        devolve True se o caller deve agendar _cancel_chat (False se
        um cancel externo ja consumiu o token: nao agendar de novo,
        senao o cancel agendado acertaria a proxima geracao)."""
        tokens = getattr(self, "_generation_tokens", {}) or {}
        entries = tokens.get(session_id) or []
        for entry in entries:
            if entry[0] is token:
                if cancel:
                    entry[1] = True
                    return True
                entries.remove(entry)
                break
        else:
            return False
        if not entries:
            tokens.pop(session_id, None)
            active = getattr(self, "_active_sessions", None)
            if active is not None:
                active.discard(session_id)
        return False

    def _active_consume_cancel(self, session_id: str) -> bool:
        """Decide se um _cancel_chat pode enviar o POST.

        Sem geracao ativa/pendente do sid neste client: False (cancel
        cruzado de request que esperava o lock nao mata geracao
        alheia nem manda POST a toa). Com token pendente e geracao
        NOVA ja ativa depois dele: consome so o pendente e devolve
        False (o cancel velho nao pode matar a geracao nova). Nos
        demais casos consome o token e devolve True."""
        tokens = getattr(self, "_generation_tokens", {}) or {}
        entries = tokens.get(session_id) or []
        active = getattr(self, "_active_sessions", None)
        if not entries:
            if active is not None and session_id in active:
                active.discard(session_id)
                return True
            return False
        pendente = next((i for i, e in enumerate(entries) if e[1]),
                        None)
        if pendente is not None:
            nova_ativa = any(not e[1] for e in entries[pendente + 1:])
            del entries[pendente]
            enviar = not nova_ativa
        else:
            entries.pop()  # geracao ativa mais recente
            enviar = True
        if not entries:
            tokens.pop(session_id, None)
            if active is not None:
                active.discard(session_id)
        return enviar

    def _frame_session(self, stream_id: int) -> str | None:
        """Sessao dona de um stream de subscription (ou da global)."""
        sid = self._stream_to_session.get(stream_id)
        if sid:
            return sid
        if stream_id == self._global_sub_stream:
            return self._primary_session_id
        return None

    def forget_session(self, sid: str) -> None:
        """Descarta o estado local de subscription de uma sessao.

        Usado quando o pool adota a standby mas o sid dela e descartado
        (conversa ja tem sessao / TTL / ws morto): sem isso o sid morto
        fica em _subscribed e o roteamento estrito de invokes pode
        rejeitar invokes legitimos (review 15/12).
        """
        self._subscribed.discard(sid)
        for k in [k for k, v in self._stream_to_session.items()
                  if v == sid]:
            self._stream_to_session.pop(k, None)

    def _invoke_mine(self, frame_stream: int, payload: dict,
                     session_id: str, own_stream: int | None = None) -> bool:
        """Roteia client.invoke: o evento nao traz session_id e chega na
        subscription MAIS RECENTE da conexao (global ou da sessao — a ordem
        de criacao decide, nao a sessao dona do turno!).

        No pool cada conexao e DEDICADA a uma unica conversa: qualquer invoke
        que chega nela e da sessao certa (accept). O caminho estrito so
        sobra como rede de seguranca para clientes multi-sessao (nao ocorre
        na arquitetura atual).

        DEFESA contra invokes de outros clientes da CONTA (ex.: o agente
        web enxerga os nodes pareados do gateway): se o payload trouxer
        session_id proprio, tem que bater com a sessao do turno atual —
        invoke de outra sessao (web) e REJEITADO.
        """
        inv_id = payload.get("invoke_id", "")
        if not isinstance(inv_id, str):
            return False
        if inv_id and inv_id in self._routed_invokes:
            return False
        psid = payload.get("session_id")
        if psid and str(psid) != session_id:
            print(f"[client.invoke] REJEITADO (sessao estranha "
                  f"{str(psid)[:8]} != {session_id[:8]} cmd="
                  f"{payload.get('command_id')})", flush=True)
            return False
        if not self.dedicated and len(self._subscribed) > 1:
            if own_stream is None or frame_stream != own_stream:
                owner = self._frame_session(frame_stream)
                if owner is None or owner != session_id:
                    return False
        if inv_id:
            self._mark_routed(inv_id)
        return True

    def _mark_routed(self, inv_id):
        self._routed_invokes[inv_id] = None
        while len(self._routed_invokes) > 1000:
            self._routed_invokes.pop(next(iter(self._routed_invokes)))

    def _is_open_session_residual(self, ev: dict, sid: str,
                                  stream_id: int,
                                  chat_stream_id: int | None) -> bool:
        """True se o evento e o message_done residual do throwaway.

        Com session_id casando o sid novo, QUALQUER message_done e do
        throwaway (a sessao acabou de nascer; nenhum turno legitimo
        roda nela ainda) — inclusive completed com texto, se o cancel
        perdeu a corrida pra geracao. Sem session_id no payload, so
        aceita o shape observado do residual (interrupted + texto
        vazio) e fora de stream mapeado pra OUTRA sessao: done de
        outra conversa na mesma conn nao pode encerrar o drain cedo
        e deixar o residual vazar pro consumidor seguinte. O waiter
        e broadcast, entao absorver aqui nao rouba frame de nenhum
        outro waiter — so impede que um waiter registrado DEPOIS
        (primeiro turno real) veja o residual.
        """
        if ev.get("event") != "delta.message_done":
            return False
        ev_sid = _event_session_id(ev)
        if ev_sid is not None:
            return ev_sid == sid
        owner = self._stream_to_session.get(stream_id)
        if owner is not None and owner != sid \
                and stream_id != chat_stream_id:
            return False
        p = ev.get("payload")
        if not isinstance(p, dict):
            return False
        return (p.get("status") == "interrupted"
                and not _transcript_text(ev))

    async def _drain_open_session_residual(self, sid: str, w: _Waiter,
                                           chat_stream_id: int | None
                                           ) -> bool:
        """Espera/absorve o done residual do cancel no open_session.

        O waiter `w` ja estava registrado desde antes do cancel, entao
        frames bufferizados na fila dele (emitidos durante cancel/
        subscribe) sao drenados primeiro. Apos o 1o residual, uma
        janela quieta curta absorve copia duplicada tardia. Timeout
        sem residual: devolve False e o caller segue (sem bloquear).
        """
        timeout = max(0.0, float(self.OPEN_SESSION_DRAIN_TIMEOUT_S))
        quiet = max(0.0, float(self.OPEN_SESSION_DRAIN_QUIET_S))
        deadline = time.monotonic() + timeout
        quiet_deadline: float | None = None
        leftovers: dict[int, bytes] = {}
        found = False
        while True:
            limit = quiet_deadline if found else deadline
            remaining = limit - time.monotonic()
            if remaining <= 0:
                return found
            try:
                resp = await asyncio.wait_for(w.queue.get(),
                                              timeout=remaining)
            except asyncio.TimeoutError:
                return found
            if getattr(resp, "kind", None) == "reset" and \
                    getattr(resp, "reset_reason", None) == "disconnected":
                return found  # conn caiu: nada mais chega por ela
            if getattr(resp, "kind", None) != "body_chunk" \
                    or not getattr(resp, "body", None):
                continue
            for line in _ndjson_lines(leftovers, resp.stream_id,
                                      resp.body):
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict) \
                        or ev.get("type") != "event":
                    continue
                if self._is_open_session_residual(
                        ev, sid, resp.stream_id, chat_stream_id):
                    found = True
                    # teto total = deadline + quiet: duplicata nao
                    # estica o drain sem limite
                    quiet_deadline = min(deadline + quiet,
                                         time.monotonic() + quiet)
        return found

    async def open_session(self) -> str:
        """Cria uma sessao isolada (thread nova na conta Muse) em ~1s.

        Truque: um chat.stream com UUID inedita materializa a sessao na
        hora; cancelamos o turno imediatamente (sem gerar resposta) e
        inscrevemos na sessao — pronta para turnos reais.
        """
        await self.connect()
        sid = str(uuid.uuid4())
        for attempt in range(3):
            # waiter do drain registrado ANTES do stream/cancel: o done
            # residual do throwaway pode chegar a qualquer momento apos
            # o cancel (inclusive durante o subscribe) e nao pode ser
            # perdido nem entregue ao primeiro consumidor real.
            drain_w = self._register(lambda r: True)
            try:
                body = json.dumps({"session_id": sid, "message": "ok",
                                   "capabilities": ["delta_stream",
                                                    "chat_cancel"]}).encode()
                w = self._register(lambda r: True)
                try:
                    stream_id = await self._send("POST", "/chat/stream", body)
                    resp = await self._await_response(stream_id, timeout=20, w=w)
                finally:
                    self._unregister(w)
                if (resp is None or resp.kind != "response"
                        or resp.status != 200):
                    st = getattr(resp, "status", None)
                    raise MuseError(
                        f"open_session stream: {st}",
                        status=int(st) if st is not None else None,
                        kind="open_session")
                # cancela o turno throwaway (materializacao limpa)
                cbody = json.dumps({"session_id": sid}).encode()
                cstatus, _ = await self.request("POST", "/chat/cancel",
                                                cbody, timeout=15)
                if cstatus != 200:
                    print(f"[client.open_session] cancel {cstatus} "
                          f"(seguindo mesmo assim)", flush=True)
                await self.subscribe(sid)
                # absorve o done residual ANTES de devolver o sid: sem
                # isso ele fecha o primeiro turno real como vazio
                # (502 na compactacao, que nao tem retry-vazio). Sem
                # residual no prazo, segue sem bloquear.
                if not await self._drain_open_session_residual(
                        sid, drain_w, stream_id):
                    print(f"[client.open_session] drain sem residual "
                          f"em {self.OPEN_SESSION_DRAIN_TIMEOUT_S}s "
                          f"sessao={sid[:8]} (seguindo)", flush=True)
                print(f"[client.open_session] sessao {sid[:8]} pronta",
                      flush=True)
                return sid
            except Exception as e:
                if attempt == 2:
                    raise MuseError(
                        f"open_session falhou: {e!r}",
                        status=getattr(e, "status", None),
                        kind=getattr(e, "kind", None) or "open_session")
                print(f"[client.open_session] retry {attempt + 1}: {e!r}",
                      flush=True)
                await self._disconnect()
                await self.connect(force_new_token=True)
            finally:
                # sucesso, retry, excecao ou cancelamento da task:
                # waiter do drain nunca fica pendurado
                self._unregister(drain_w)
        raise MuseError("open_session: inalcancavel")

    def chat_once(self, session_id: str, message: str, items=None):
        """Resumo descartável: inclusive reset antes do primeiro delta é final."""
        return self.chat(session_id, message, items=items, _retries=0)

    async def chat(self, session_id: str, message: str,
                   timeout: float | None = None,
                   idle_timeout: float | None = None, items: list | None = None,
                   _retries: int = 2):
        """Async generator de eventos NDJSON do chat, filtrados por sessao.

        Lock POR SESSAO: conversas diferentes rodam em paralelo sem misturar
        deltas. Termina em: client.invoke (turno vivo aguardando resultado
        local) ou delta.message_done final (com fallback de texto via
        transcript se nada streamou).

        timeout/idle_timeout default via env (MUSE_CHAT_TIMEOUT /
        MUSE_CHAT_IDLE): geracoes longas (relatorios de 2k+ palavras medidos
        a 35s) estao MUITO longe dos defaults 300s/90s, mas um backend lento
        pode precisar de folga sem redeploy — configuravel por ambiente.

        items: anexos multimodais (schema nativo do chat.stream):
          {type: "image", mime_type, data_base64, filename}       (< 10 MB)
          {type: "file",   mime_type, data_base64, filename}      (inline)
        Se ha anexos, a instrucao vai no ultimo item {type: "text", text}.
        O servico ignora o campo message separado quando recebe items.
        O gateway so produz/aceita items INLINE (image/file com
        data_base64); "file_ref" (referencia pos-upload ainda nao verificada)
        nao e suportado: o gateway nao implementa upload nem resolve
        a referencia -- nao enviar.

        _retries (interno, diagnostico/probe): teto de reenvio do POST
        /chat/stream quando status != 200 sem NADA emitido. Default 2
        (producao identica); 0 levanta MuseError na primeira rejeicao --
        usado pelo probe de aceitacao pra nao mascarar rejeicao do item
        com reenvio triplo. Reconnect de transporte (reset/disconnected)
        com emissao previa TAMBEM nao reenvia (RETRY-01): fecha com o
        parcial ja entregue, independente de _retries — reenviar o mesmo
        turno duplicaria texto/invoke ja visto pelo consumidor.
        """
        timeout = CHAT_TIMEOUT_DEFAULT if timeout is None else timeout
        idle_timeout = (CHAT_IDLE_DEFAULT if idle_timeout is None
                        else idle_timeout)
        retries = 0
        emitted = False  # qualquer yield ao consumidor, entre tentativas
        # POST possivelmente aceito antes de reset/queda no _send: uma
        # falha posterior de reconexao nao apaga essa ambiguidade.
        ambiguous_post = False
        mode = os.environ.get("MUSE_TURN_POLICY", "on").strip().lower()
        payload = {"session_id": session_id,
                   "capabilities": ["delta_stream", "chat_cancel"]}
        if items:
            payload["items"] = list(items)
            if message:
                payload["items"].append({"type": "text", "text": message})
        else:
            payload["message"] = message
        # Freeze the request before any await, including a permitted retry.
        body = json.dumps(payload).encode()
        while retries < 3:
            await self._connect_restored()
            await self.subscribe(session_id)
            turn_gen = self._gen
            async with self._session_lock(session_id):
                # Geracao comecou de fato (lock adquirido): registra
                # p/ guarda do _cancel_chat.
                gen_token = self._active_start(session_id)
                w = self._register(lambda r: True)
                outcome = ""
                got_text = False
                reconnect = False
                seen = _SubscriptionEvents()
                leftovers: dict[int, bytes] = {}
                # tail de media (ver MEDIA_TAIL_MAX_S): task.status e o
                # sinal de geracao em andamento; commentary done = preambulo
                task_state: str | None = None
                saw_media_task = False  # sticky (review gemini, media 5)
                tail_deadline: float | None = None
                tail_full = False  # muse M2: upgrade grace->cheio so UMA vez
                last_ev_at = time.monotonic()
                comm = _CommentaryGate(session_id)
                try:
                    try:
                        stream_id = await self._send("POST", "/chat/stream", body)
                        self._session_chat_stream[session_id] = stream_id
                        print(f"[client.chat] stream {stream_id} enviado "
                              f"({len(message)} chars) session={session_id[:8]}",
                              flush=True)
                    except (websockets.ConnectionClosed, _ChatWriteUncertain) as exc:
                        # _send distingue a falha anterior ao primeiro frame
                        # de uma queda dentro de ws.send.
                        stream_id = None
                        ambiguous_post = isinstance(exc, _ChatWriteUncertain)
                        reconnect = True
                        # P04 (teste deterministico novo): sem outcome
                        # explicito o finally classificava tentativa como
                        # "consumidor saiu" e agendava _cancel_chat — o
                        # cancel podia chegar DEPOIS do reenvio e matar o
                        # turno novo (a mesma classe que o retry E fechou
                        # no reset sem emissao). reconnect NAO cancela.
                        outcome = "reconnect"
                    if stream_id is not None:
                        deadline = time.monotonic() + timeout
                        grace_deadline: float | None = None
                        while time.monotonic() < deadline and outcome not in (
                                "done", "timeout", "reconnect"):
                            # pos-1o invoke: espera curta (grace) por invokes
                            # PARALELOS da mesma resposta antes de encerrar.
                            # Deadline ABSOLUTO: frames nao-invoke (texto,
                            # resets de outras subs) NAO estendem a janela
                            grace = outcome == "invoke"
                            tail = outcome == "tail"
                            if grace:
                                if grace_deadline is None:
                                    grace_deadline = (time.monotonic()
                                                      + self.INVOKE_GRACE_S)
                                rem = min(grace_deadline,
                                          deadline) - time.monotonic()
                                if rem <= 0:
                                    break
                                wait_t = rem
                            elif tail:
                                # geracao de media em andamento: quiet timer
                                # (status events chegam a cada ~7s) + teto
                                # absoluto. idle_timeout NAO fecha o tail.
                                # gemini baixa 6: guard defensivo — todo
                                # caminho que seta outcome="tail" seta
                                # tail_deadline junto, mas um refactor
                                # futuro nao pode derrubar o turno com
                                # min(None, ...)
                                td = tail_deadline or (time.monotonic()
                                                       + self.MEDIA_TAIL_GRACE_S)
                                rem = min(td,
                                          last_ev_at + (self.TAIL_QUIET_S if tail_full or not self._reg_commands
                                                        else self._commentary_grace(idle_timeout)),
                                          deadline) - time.monotonic()
                                if rem <= 0:
                                    # backend morreu na geracao ou teto
                                    # estourou: fecha com o que tem (o
                                    # turno JA rodou — nunca reenviar)
                                    outcome = "done"
                                    break
                                wait_t = rem
                            else:
                                wait_t = min(idle_timeout,
                                             max(0.1,
                                                 deadline - time.monotonic()))
                            try:
                                resp = await comm.receive(w.queue, wait_t)
                            except asyncio.TimeoutError:
                                _safety = comm.safety_flush()
                                if _safety:
                                    for _ev in _safety:
                                        got_text = True
                                        emitted = True
                                        yield _ev
                                    continue
                                if grace:
                                    break  # invokes coletados; nada paralelo
                                if tail:
                                    outcome = "done"  # quiet esgotou
                                    break
                                print(f"[client.chat] idle timeout "
                                      f"({idle_timeout}s) session={session_id[:8]}",
                                      flush=True)
                                outcome = "timeout"
                                break
                            if resp.kind == "reset":
                                if resp.reset_reason == "disconnected":
                                    if grace:
                                        # conn caiu na grace: retorna com os
                                        # invokes ja coletados — reconectar e
                                        # reenviar o turno DUPLICARIA o
                                        # invoke ja entregue ao cliente
                                        break
                                    if tail:
                                        # idem: turno ja rodou no backend
                                        outcome = "done"
                                        break
                                    if emitted or comm.pending():
                                        for _ev in comm.end_flush(got_text):
                                            got_text = True
                                            emitted = True
                                            yield _ev
                                        # RETRY-01: ja saiu texto/invoke
                                        # pro consumidor — reenviar o
                                        # mesmo turno duplicaria a saida.
                                        # Fecha com o parcial (sem
                                        # _cancel_chat: outcome="done",
                                        # mesmo rationale do tail).
                                        # GPT-2: marcador explicito de
                                        # truncagem; sem ele o parcial
                                        # parecia conclusao limpa.
                                        yield {"type": "event", "event": "delta.stream_truncated", "payload": {"session_id": session_id, "reason": "connection_lost"}}
                                        outcome = "done"
                                        break
                                    ambiguous_post = True
                                    reconnect = True
                                    outcome = "reconnect"
                                continue
                            if resp.stream_id == stream_id and resp.kind == "response":
                                if resp.status != 200:
                                    # Retry (E): status != 200 sem NADA
                                    # emitido = turno nao comecou; token
                                    # novo + reenvio nao duplica output.
                                    # Ja emitiu: levanta (reenvio duplicaria).
                                    if (not emitted and not comm.pending()
                                            and retries < _retries):
                                        print(
                                            f"[client.chat] chat.stream "
                                            f"{resp.status} sem emissao — "
                                            f"retry {retries + 1}/{_retries} "
                                            f"com token novo "
                                            f"session={session_id[:8]}",
                                            flush=True)
                                        reconnect = True
                                        outcome = "reconnect"
                                        break
                                    # Erro com texto no buffer: flush
                                    # antes do raise — parcial melhor
                                    # que texto gerado e perdido.
                                    for _ev in comm.end_flush(got_text):
                                        got_text = True
                                        emitted = True
                                        yield _ev
                                    raise MuseError(
                                        f"chat.stream: {resp.status} "
                                        f"{resp.body[:200]!r}",
                                        status=int(resp.status),
                                        kind="chat_stream")
                                continue
                            if resp.kind != "body_chunk" or not resp.body:
                                continue
                            for line in _ndjson_lines(leftovers, resp.stream_id, resp.body):
                                line = line.strip()
                                if not line.startswith("{"):
                                    continue
                                try:
                                    ev = json.loads(line)
                                except json.JSONDecodeError:
                                    continue
                                if not isinstance(ev, dict) or (ev.get("event") != "client.invoke"
                                        and not seen.accept(line, resp.stream_id, ev.get("event"))):
                                    continue
                                if ev.get("type") != "event":
                                    continue
                                name = ev.get("event")
                                if not isinstance(name, str):
                                    # muse B1: nome de evento nao-string e
                                    # lixo de protocolo — startswith abaixo
                                    # nao pode derrubar o generator (o
                                    # finally cancelaria a geracao em curso)
                                    continue
                                # observabilidade (fase 3): drift de
                                # protocolo — evento fora do vocabulario
                                # conhecido aparece em PROTOCOL_STATS
                                metrics.note_event(name)
                                p = ev.get("payload")
                                if not isinstance(p, dict):
                                    p = {}  # muse B2: payload lixo vira vazio
                                if name == "client.invoke":
                                    mine = self._invoke_mine(
                                        resp.stream_id, p, session_id,
                                        own_stream=stream_id)
                                    print(f"[{_now()}] [client.invoke seen] "
                                          f"stream={resp.stream_id} "
                                          f"invoke={str(p.get('invoke_id'))[:8]} "
                                          f"cmd={p.get('command_id')} "
                                          f"session={session_id[:8]} "
                                          f"mine={mine}", flush=True)
                                    if not mine:
                                        continue
                                    p.setdefault("session_id", session_id)
                                    comm.invoke_edge()
                                    outcome = "invoke"
                                    emitted = True
                                    yield ev
                                    # NAO retornar: as linhas restantes do
                                    # chunk (e os chunks dentro da grace)
                                    # podem trazer invokes paralelos da
                                    # MESMA resposta
                                    continue
                                if outcome == "invoke":
                                    continue  # na grace so invokes interessam
                                ev_sid = _event_session_id(ev)
                                if ev_sid is not None and ev_sid != session_id:
                                    continue  # evento de outra sessao
                                # FILTRO DE SESSAO ANTES do tracking (review
                                # gemini, alta 1): waiter casar TUDO —
                                # task.status de outra sessao na mesma conn
                                # nao pode ligar/desligar o tail desta
                                if name == "task.status":
                                    task_state = (str(p.get("status") or "")
                                                  or None)
                                    if task_state == "running":
                                        saw_media_task = True
                                        if tail_deadline is not None \
                                                and not tail_full:
                                            # muse ALTA 3: running confirmou
                                            # geracao durante o grace tail —
                                            # sobe pro teto cheio. muse M2:
                                            # SO UMA VEZ — o running repete
                                            # a cada ~7s na geracao; renovar
                                            # sempre transformava o teto de
                                            # 120s em infinito (so quiet ou
                                            # deadline global fechavam)
                                            tail_deadline = (time.monotonic()
                                                             + self.MEDIA_TAIL_MAX_S)
                                            tail_full = True
                                if name == "task.status":
                                    for _ev in comm.task_edge(task_state):
                                        got_text = True
                                        emitted = True
                                        yield _ev
                                if name == "delta.presentation":
                                    for _ev in comm.presentation_edge():
                                        got_text = True
                                        emitted = True
                                        yield _ev
                                # muse M2: quiet timer do tail so com
                                # atividade REAL do turno — noise de
                                # protocolo (sessions.updated,
                                # approvals.snapshot, model_lock) nao
                                # estende o quiet de uma geracao morta
                                if (name == "task.status"
                                        or name == "agent.status"
                                        or name.startswith("delta.")):
                                    last_ev_at = time.monotonic()
                                if name == "delta.text_append" and p.get("text"):
                                    for _ev in comm.offer(ev, str(p["text"])):
                                        got_text = True
                                        emitted = True
                                        yield _ev
                                    continue
                                if name == "delta.message_done":
                                    st = p.get("status")
                                    if (st == "completed"
                                            and _done_is_commentary(ev)):
                                        # commentary done = preambulo do
                                        # turno de media ("Vou gerar...").
                                        # Review muse ALTA 2: NAO e
                                        # one-shot — commentary ADICIONAL
                                        # durante o tail (update de
                                        # progresso, retry, 2a media) RENOVA
                                        # o teto em vez de fechar. ALTA 3:
                                        # nao depende mais de task running
                                        # ter chegado antes (evento perdido/
                                        # coalescido/fora de ordem) — abre
                                        # na hora; sem task vista, e um tail
                                        # CURTO de graca (grace), que sobe
                                        # pro teto se o running aparecer
                                        is_full = saw_media_task
                                        outcome = "tail"
                                        tail_full = is_full
                                        tail_deadline = (time.monotonic()
                                                         + (self.MEDIA_TAIL_MAX_S
                                                            if is_full
                                                            else
                                                            self._commentary_grace(idle_timeout)))
                                        print(f"[{_now()}] [client.chat] done "
                                              f"de comentario (media) — tail "
                                              f"{'cheio' if is_full else 'grace'} "
                                              f"ate o done final "
                                              f"session={session_id[:8]}",
                                              flush=True)
                                        # muse A1/M1: marcador pro consumidor —
                                        # o round usa pra NAO disparar nudge
                                        # num turno que ja entregou media (ou
                                        # que fechou sem done com geracao
                                        # pendente)
                                        comm.commentary_done(
                                            _transcript_text(ev))
                                        yield {"type": "event",
                                               "event": "media.commentary",
                                               "payload": {"session_id": session_id}}
                                        continue
                                    if (st == "interrupted"
                                            and (saw_media_task
                                                 or task_state == "running")
                                            and not got_text
                                            and not comm.comm_got
                                            and not _transcript_text(ev)):
                                        # stub de arranque (probe: done
                                        # interrupted vazio aos 0.11s com task
                                        # running) — cleanup do runtime, nao
                                        # encerra o turno (task_state cobre
                                        # running que chega depois do done
                                        # — muse ALTA 3)
                                        continue
                                    if st in ("completed", "failed",
                                              "interrupted"):
                                        # outcome ANTES de qualquer yield —
                                        # mesmo racional do continue_turn:
                                        # evita _cancel_chat espurio no
                                        # finally quando o consumidor encerra
                                        # no message_done
                                        outcome = "done"
                                    if st in ("completed", "failed",
                                              "interrupted"):
                                        for _ev in comm.final_done():
                                            got_text = True
                                            emitted = True
                                            yield _ev
                                    txt = _transcript_text(ev)
                                    if txt and (not got_text
                                                or not comm.already_emitted(
                                                    txt)):
                                        # Bloqueador GPT-1: got_text pode
                                        # ser so narracao safety-flushed;
                                        # o texto REAL do transcript entra
                                        # mesmo assim (dedupe contra o que
                                        # ja saiu).
                                        got_text = True
                                        emitted = True
                                        yield {"type": "event",
                                               "event": "delta.text_append",
                                               "payload": {"session_id": session_id,
                                                           "text": txt}}
                                emitted = True
                                yield ev
                                if name == "delta.message_done" and \
                                        outcome == "done":
                                    break
                    if outcome == "tail":
                        # deadline GLOBAL estourou durante o tail (review
                        # gemini, baixa 10): o turno ja rodou no backend —
                        # normaliza pra done antes do finally, senao o
                        # _cancel_chat mataria a geracao terminada. (Se o
                        # CONSUMIDOR abortar, GeneratorExit propaga no
                        # yield e este trecho nao roda — cancela mesmo.)
                        outcome = "done"
                    if not reconnect:
                        for _ev in comm.end_flush(
                                got_text,
                                allow_stash=outcome != "invoke"):
                            got_text = True
                            emitted = True
                            yield _ev
                        if outcome == "timeout":
                            # Idle timeout apos parcial (ou sem nada) nao
                            # e conclusao limpa: mesmo marcador do reset
                            # pos-emissao, sem reenviar o turno.
                            yield {"type": "event", "event": "delta.stream_truncated", "payload": {"session_id": session_id, "reason": "idle_timeout"}}
                        return
                finally:
                    self._unregister(w)
                    if outcome not in ("done", "invoke", "reconnect"):
                        # consumidor saiu cedo ou timeout: cancela a geracao.
                        # reconnect NAO cancela: a task rodaria apos a
                        # reconexao e mataria o turno reenviado (retry E).
                        # So agenda se o token ainda e nosso (cancel
                        # externo ja pode ter consumido).
                        if self._active_finish(session_id, gen_token,
                                               cancel=True):
                            asyncio.get_running_loop().create_task(
                                self._cancel_chat(session_id))
                    else:
                        self._active_finish(session_id, gen_token,
                                            cancel=False)
            # caiu aqui: reconnect ou envio falhou
            # Rejeição HTTP explícita continua com o orçamento normal.
            # Um reset não comprova rejeição. Repetir apenas nos modos
            # de compatibilidade, nunca na geração única.
            if _retries == 0 or (ambiguous_post and mode not in ("legacy", "observe")):
                raise MuseError("chat: resultado desconhecido sem reenvio",
                                kind="outcome_unknown")
            try:
                await self._disconnect(gen=turn_gen)
                await self.connect(force_new_token=True)
                await self._after_reconnect()
            except Exception as exc:
                if not ambiguous_post:
                    raise
                # Rejeicao explicita (status) nao entra aqui: so reset/
                # queda no _send deixam o POST possivelmente commitado.
                # So o tipo da excecao: mensagem/repr podem carregar
                # token ou URL privada, e sanitize_exc so redige
                # rodadas longas. from None tambem suprime a cadeia
                # no traceback/log.
                raise MuseError(
                    "chat: resultado desconhecido; reconexao falhou "
                    f"apos POST ambiguo ({type(exc).__name__})",
                    kind="outcome_unknown") from None
            retries += 1
            continue
        # O POST pode ter sido aceito antes do reset, embora nenhuma
        # resposta tenha chegado: limite de retry nao prova nao-execucao.
        raise MuseError("chat: resultado desconhecido apos reconexoes",
                        kind="outcome_unknown")

    async def continue_turn(self, session_id: str, invoke_results: list,
                            pre_text: str = "", timeout: float | None = None,
                            idle_timeout: float | None = None):
        """Continuacao pos-invoke: envia invoke-results e escuta a resposta.

        O waiter e registrado ANTES dos invoke-results (nao perde eventos).
        O message_done INTERMEDIARIO (mensagem do tool-call, texto ==
        pre_text) nao e propagado; a resposta final chega como deltas e/ou
        no transcript do message_done final. timeout/idle_timeout None =
        defaults via env (mesmos de chat(), achado 5 do review).
        """
        timeout = CHAT_TIMEOUT_DEFAULT if timeout is None else timeout
        idle_timeout = (CHAT_IDLE_DEFAULT if idle_timeout is None
                        else idle_timeout)
        await self._connect_restored()
        await self.subscribe(session_id)
        async with self._session_lock(session_id):
            gen_token = self._active_start(session_id)
            w = self._register(lambda r: True)
            outcome = ""
            got_text = False
            last_done_text = ""
            seen = _SubscriptionEvents()
            leftovers: dict[int, bytes] = {}
            task_state: str | None = None  # tail de media (ver chat())
            saw_media_task = False  # sticky (review gemini, media 5)
            # muse ALTA 1: tail de media no continue_turn (paridade com o
            # chat()) — sem isso, geracao pos-invoke pendurava ate o
            # idle_timeout e o _cancel_chat do finally MATAVA a geracao
            tail_deadline: float | None = None
            tail_full = False  # muse M2: upgrade grace->cheio so UMA vez
            last_ev_at = time.monotonic()
            saw_presentation = False  # muse ALTA 1: final pode vir sem texto
            post_failures: list = []  # invoke_result sem confirmacao
            comm = _CommentaryGate(session_id)
            try:
                # invokes orfaos da janela entre-turnos (chegaram SEM
                # WAITER no reader) entram ANTES dos invoke-results: o
                # consumidor os ve como invokes da continuacao (vira
                # tool_call do agente -> resposta -> continue_turn com
                # os resultados), e o backend para de esperar 125s sem
                # pista. Velhos sao liberados com result_unknown.
                # Baixa 9 do review: se o consumidor abortar no meio dos
                # yields (GeneratorExit), os fresh restantes sao
                # liberados com result_unknown — sem isso eles sumiam da
                # fila sem resposta e o backend esperava 125s.
                fresh = await self._drain_orphans(session_id)
                # muse M4 + baixa 3: o drain devolve (ts, ev) — a release
                # de abort usa o ts DA FILA e so limpa a marca SE ainda for
                # a MESMA (recaptura tardia com marca nova nao pode ser
                # apagada por release antiga lenta)
                yielded_count = 0
                try:
                    for _ts, ev in fresh:
                        comm.invoke_edge()
                        outcome = "invoke"
                        # incremento ANTES do yield: GeneratorExit e
                        # lancado NO ponto do yield — o codigo apos ele
                        # nao roda; o ev em que o abort acontecer foi
                        # entregue ao consumidor e NAO pode ser liberado
                        yielded_count += 1
                        yield ev
                except (GeneratorExit, asyncio.CancelledError):
                    # Baixa 9 do review; muse M5: liberar so os NAO
                    # yieldados — os ja entregues podem estar EXECUTANDO
                    # no cliente; result_unknown sobre invoke em curso e
                    # exatamente o cenario de retry/duplicacao que se
                    # queria evitar
                    rest = fresh[yielded_count:]

                    async def _rel_fresh():
                        for ts_old, ev in rest:
                            iid = str((ev.get("payload") or {}).get(
                                "invoke_id") or "")
                            if not iid:
                                continue
                            try:
                                res = await self.invoke_result(iid, None)
                                if (not isinstance(res, dict)
                                        or res.get("status") != 200):
                                    self._orphan_unsee(
                                        iid, "abort", ts=ts_old)
                            except Exception as e:
                                self._orphan_unsee(
                                    iid, "abort", ts=ts_old)
                                print(f"[{_now()}] [client.orphan] release "
                                      f"(abort) {iid[:8]} falhou: {e!r}",
                                      flush=True)
                    t = asyncio.ensure_future(_rel_fresh())
                    self._bg_tasks.add(t)
                    t.add_done_callback(self._bg_tasks.discard)
                    raise
                del fresh, yielded_count
                async def _one(inv_id, payload):
                    try:
                        res = await self.invoke_result(inv_id, payload)
                    except Exception as e:
                        post_failures.append(inv_id)
                        print(f"[client.continue] invoke_result "
                              f"{str(inv_id)[:8]} falhou: {e!r}", flush=True)
                    else:
                        # invoke_result real devolve {status, body};
                        # status != 200 nao confirma a entrega. Fakes
                        # legados que devolvem None nao sao evidencia
                        # de falha e seguem o comportamento anterior.
                        if isinstance(res, dict) and res.get("status") != 200:
                            post_failures.append(inv_id)
                if invoke_results:
                    post = asyncio.ensure_future(
                        asyncio.gather(*[_one(i, p)
                                         for i, p in invoke_results]))
                    try:
                        await asyncio.shield(post)
                    except asyncio.CancelledError:
                        # cliente HTTP desconectou no meio do POST: o
                        # resultado TEM que chegar ao backend — abortar
                        # aqui deixava o turno pendurado ate o
                        # node_invoke_timeout (125s). Espera limitada de
                        # 3s (POSTs normais levam ms); acima disso roda
                        # em background — await sem limite prendia o
                        # teardown segurando _session_lock por ate 60s
                        # em rede lenta (review fa33ca2 achado 4A)
                        print(f"[client.continue] CANCELLED durante "
                              f"invoke_result — entregando resultado "
                              f"mesmo assim", flush=True)
                        done, _ = await asyncio.wait({post}, timeout=3.0)
                        if not done:
                            self._bg_tasks.add(post)
                            post.add_done_callback(self._bg_tasks.discard)
                        raise
                deadline = time.monotonic() + timeout
                grace_deadline: float | None = None
                while time.monotonic() < deadline and outcome not in (
                        "done", "reconnect", "timeout"):
                    # pos-1o invoke: espera curta por invokes PARALELOS da
                    # mesma resposta (mesmo racional do chat(); deadline
                    # absoluto — frames nao-invoke nao estendem a janela)
                    grace = outcome == "invoke"
                    tail = outcome == "tail"
                    if grace:
                        if grace_deadline is None:
                            grace_deadline = (time.monotonic()
                                              + self.INVOKE_GRACE_S)
                        rem = min(grace_deadline, deadline) - time.monotonic()
                        if rem <= 0:
                            break
                        wait_t = rem
                    elif tail:
                        # muse ALTA 1: tail de media no continue_turn (mesma
                        # maquina do chat()) — quiet + teto; idle_timeout
                        # NAO fecha o tail (fechar = idle -> timeout ->
                        # _cancel_chat mataria a geracao em curso). Guard
                        # defensivo do deadline (gemini baixa 6 — ver chat)
                        td = tail_deadline or (time.monotonic()
                                               + self.MEDIA_TAIL_GRACE_S)
                        rem = min(td,
                                  last_ev_at + (self.TAIL_QUIET_S if tail_full or not self._reg_commands
                                                else self._commentary_grace(idle_timeout)),
                                  deadline) - time.monotonic()
                        if rem <= 0:
                            outcome = "done"
                            break
                        wait_t = rem
                    else:
                        wait_t = min(idle_timeout,
                                     max(0.1, deadline - time.monotonic()))
                    try:
                        resp = await comm.receive(w.queue, wait_t)
                    except asyncio.TimeoutError:
                        _safety = comm.safety_flush()
                        if _safety:
                            for _ev in _safety:
                                got_text = True
                                yield _ev
                            continue
                        if grace:
                            break  # invokes coletados; nada paralelo
                        if tail:
                            outcome = "done"  # quiet esgotou
                            break
                        print(f"[client.continue] idle timeout "
                              f"({idle_timeout}s) session={session_id[:8]}",
                              flush=True)
                        outcome = "timeout"
                        break
                    if resp.kind == "reset":
                        if resp.reset_reason == "disconnected":
                            if grace or tail:
                                # ver chat(): nao reconectar/reenviar na
                                # grace — o turno ja entregou invokes; no
                                # tail, o turno ja rodou (reenvio
                                # duplicaria) — fecha com o que tem
                                outcome = "done" if tail else outcome
                                break
                            outcome = "reconnect"
                        continue
                    if resp.kind != "body_chunk" or not resp.body:
                        continue
                    for line in _ndjson_lines(leftovers, resp.stream_id, resp.body):
                        line = line.strip()
                        if not line.startswith("{"):
                            continue
                        try:
                            ev = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(ev, dict) or (ev.get("event") != "client.invoke"
                                and not seen.accept(line, resp.stream_id, ev.get("event"))):
                            continue
                        if ev.get("type") != "event":
                            continue
                        name = ev.get("event")
                        if not isinstance(name, str):
                            # muse B1 (ver chat()): lixo de protocolo
                            continue
                        metrics.note_event(name)  # drift (fase 3)
                        p = ev.get("payload")
                        if not isinstance(p, dict):
                            p = {}  # muse B2: payload lixo vira vazio
                        if name == "client.invoke":
                            mine = self._invoke_mine(
                                resp.stream_id, p, session_id,
                                own_stream=self._session_chat_stream.get(
                                    session_id))
                            print(f"[{_now()}] [client.invoke seen] "
                                  f"stream={resp.stream_id} "
                                  f"invoke={str(p.get('invoke_id'))[:8]} "
                                  f"cmd={p.get('command_id')} "
                                  f"session={session_id[:8]} "
                                  f"mine={mine}", flush=True)
                            if not mine:
                                continue
                            p.setdefault("session_id", session_id)
                            comm.invoke_edge()
                            outcome = "invoke"
                            yield ev
                            # invokes paralelos: linhas restantes do chunk
                            # e chunks na grace ainda podem trazer mais
                            continue
                        if outcome == "invoke":
                            continue  # na grace so invokes interessam
                        ev_sid = _event_session_id(ev)
                        if ev_sid is not None and ev_sid != session_id:
                            continue
                        # tracking POS-filtro (review gemini, alta 1 —
                        # waiter casa TUDO; task.status de outra sessao
                        # nao pode ligar/desligar o swallow desta)
                        if name == "task.status":
                            task_state = (str(p.get("status") or "")
                                          or None)
                            if task_state == "running":
                                saw_media_task = True
                                if tail_deadline is not None and not tail_full:
                                    # muse ALTA 3: running confirmou
                                    # geracao durante o grace — teto cheio.
                                    # muse M2: SO UMA VEZ (running repete
                                    # a cada ~7s; renovar sempre = teto
                                    # infinito)
                                    tail_deadline = (time.monotonic()
                                                     + self.MEDIA_TAIL_MAX_S)
                                    tail_full = True
                        if name == "task.status":
                            for _ev in comm.task_edge(task_state):
                                got_text = True
                                yield _ev
                        if name == "delta.presentation":
                            # muse ALTA 1: presentation entregue e sinal de
                            # que o turno rodou — o done final pode vir sem
                            # texto ou repetindo o pre_text
                            saw_presentation = True
                            for _ev in comm.presentation_edge():
                                got_text = True
                                yield _ev
                        # muse M2: quiet so com atividade real (noise de
                        # protocolo nao estende)
                        if (name == "task.status"
                                or name == "agent.status"
                                or name.startswith("delta.")):
                            last_ev_at = time.monotonic()
                        if name == "delta.text_append" and p.get("text"):
                            for _ev in comm.offer(ev, str(p["text"])):
                                got_text = True
                                yield _ev
                            continue
                        if name == "delta.message_done":
                            st = p.get("status")
                            tr_text = _transcript_text(ev)
                            # muse M4 (r6): so done COMPLETED com resource
                            # de MEDIA conta como entregavel — done
                            # interrupted ou resource de arquivo/codigo
                            # nao fecham a continuacao
                            res_has = (st == "completed"
                                       and _res_has_media(
                                           p.get("resources")))
                            if (st == "completed"
                                    and _done_is_commentary(ev)):
                                # muse ALTA 2: commentary durante tail RENOVA
                                # o teto; sem tail ainda, ABRE (grace se
                                # task running ainda nao visto — ALTA 3;
                                # cheio se visto). O done do comentario
                                # nunca e yieldado (consumidor fecharia).
                                # gemini media 1: SO saw_media_task decide
                                # cheio/grace (mesmo criterio do chat()) —
                                # `or tail_deadline is not None` promovia
                                # um 2o commentary SEM task pro teto de
                                # 120s; e o print lia o deadline JA
                                # reatribuido (sempre "cheio" — baixa 3)
                                is_full = saw_media_task
                                outcome = "tail"
                                tail_full = is_full
                                tail_deadline = (time.monotonic()
                                                 + (self.MEDIA_TAIL_MAX_S
                                                    if is_full
                                                    else
                                                    self._commentary_grace(idle_timeout)))
                                print(f"[{_now()}] [client.continue] done de "
                                      f"comentario (media) — tail "
                                      f"{'cheio' if is_full else 'grace'} "
                                      f"session={session_id[:8]}", flush=True)
                                # muse A1/M1: marcador pro consumidor (ver
                                # chat()) — round suprime nudge
                                comm.commentary_done(_transcript_text(ev))
                                yield {"type": "event",
                                       "event": "media.commentary",
                                       "payload": {"session_id": session_id}}
                                continue
                            if tr_text:
                                # DEPOIS do swallow (muse ALTA 1): o
                                # fallback de timeout nao pode re-emitir o
                                # texto do comentario depois do markdown
                                last_done_text = tr_text
                            if (st == "interrupted"
                                    and (saw_media_task
                                         or task_state == "running")
                                    and not got_text
                                    and not comm.comm_got
                                    and not tr_text):
                                # stub de arranque vazio com geracao em
                                # andamento (review gemini, media 6 —
                                # mesmo guard do chat()): cleanup do
                                # runtime, nao encerra a continuacao
                                continue
                            final = ((bool(tr_text)
                                      and tr_text.strip() != pre_text.strip())
                                     or (st == "completed"
                                         and saw_presentation)
                                     # muse M4 (validacao fase 2): resources
                                     # no done final = anexo entregue — e
                                     # final MESMO sem texto novo/presentation
                                     # (senao o fallback do server nunca via
                                     # esse done e a continuacao esperava o
                                     # tail inteiro por nada)
                                     or res_has)
                            if not final and st not in ("failed", "interrupted"):
                                for _ev in comm.intermediate_done(
                                        pre_text, tr_text):
                                    got_text = True
                                    yield _ev
                                continue  # done da msg do tool-call
                            # outcome ANTES de qualquer yield: o consumidor
                            # pode encerrar no proximo yield — se outcome
                            # ficasse vazio, o finally agendaria um
                            # _cancel_chat espurio que mataria o proximo
                            # turno na mesma sessao (status=interrupted)
                            outcome = "done"
                            for _ev in comm.final_done():
                                got_text = True
                                yield _ev
                            if tr_text and (not got_text
                                            or not comm.already_emitted(
                                                tr_text)):
                                # muse A2: tr_text == pre_text (final repetiu
                                # o preambulo, comum com presentation) NAO
                                # pode virar synthetic — o reannouncer do
                                # server ja divergiu com o markdown e o
                                # preambulo era deliver da rodada ANTERIOR.
                                # Bloqueador GPT-1: narracao safety-flushed
                                # nao bloqueia o texto real do transcript.
                                if tr_text.strip() != pre_text.strip():
                                    got_text = True
                                    yield {"type": "event",
                                           "event": "delta.text_append",
                                           "payload": {"session_id": session_id,
                                                       "text": tr_text}}
                            yield ev
                            break
                        yield ev
                if outcome == "tail":
                    # deadline GLOBAL estourou durante o tail (paridade com
                    # o chat(), baixa 10 do review): o turno ja rodou —
                    # normaliza pra done antes do finally/fallback
                    outcome = "done"
                for _ev in comm.end_flush(
                        got_text, allow_stash=outcome != "invoke"):
                    got_text = True
                    yield _ev
                if outcome == "timeout" and not got_text and last_done_text:
                    # sem confirmacao final: usa o ultimo transcript visto
                    yield {"type": "event", "event": "delta.text_append",
                           "payload": {"session_id": session_id,
                                       "text": last_done_text}}
                if outcome in ("reconnect", "timeout"):
                    # P04 (queda na CONTINUACAO, sem retomada): o turno
                    # termina aqui sem veredito final e SEM reenvio —
                    # re-postar invoke_results duplicaria efeito. Sem
                    # marcador, os adaptadores fechavam o SSE como stop
                    # normal (falso "done" — a mesma classe de bug que o
                    # VISTORIA-01 onda 2 fechou no chat() apos texto).
                    # Mesma semantica: delta.stream_truncated ->
                    # termino incompleto nas tres APIs (chat_events
                    # reconhece o nome e mapeia -> truncated). Idle
                    # timeout tem a mesma semantica; se o POST do
                    # invoke_result nao foi confirmado, o motivo e a
                    # entrega desconhecida (done final posterior ja
                    # teria provado a entrega e nao chega aqui).
                    reason = ("connection_lost" if outcome == "reconnect"
                              else "invoke_result_unknown" if post_failures
                              else "idle_timeout")
                    yield {"type": "event",
                           "event": "delta.stream_truncated",
                           "payload": {"session_id": session_id,
                                       "reason": reason}}
            finally:
                self._unregister(w)
                if outcome not in ("done", "invoke"):
                    if self._active_finish(session_id, gen_token,
                                           cancel=True):
                        asyncio.get_running_loop().create_task(
                            self._cancel_chat(session_id))
                else:
                    self._active_finish(session_id, gen_token,
                                        cancel=False)

    async def _cancel_chat(self, session_id: str) -> None:
        """Best-effort: cancela a geracao em andamento na VM.

        Guarda anti cancel-cruzado: so envia o POST se houver
        geracao realmente ativa (ou cancel pendente dela) deste
        session_id NESTE client; request que ainda esperava o
        _session_lock nao gera cancel contra a geracao alheia."""
        if not self._active_consume_cancel(session_id):
            return
        try:
            body = json.dumps({"session_id": session_id}).encode()
            await asyncio.wait_for(
                self.request("POST", "/chat/cancel", body, timeout=10), timeout=12)
        except Exception:
            pass

    # ---------- capacidades nativas (client-side tools) ----------

    async def _ensure_global_subscribe(self) -> None:
        """Subscribe global (sem session_id) — pre-requisito do registro de
        device_commands. Fica mapeado para a sessao primaria (o daemon binde
        a subscription global na primaria)."""
        if getattr(self, "_global_subscribed", False):
            return
        stream_id = await self._subscribe_stream(
            {"capabilities": ["delta_stream", "chat_cancel"]})
        self._global_sub_stream = stream_id
        self._global_subscribed = True

    async def register_device_commands(self, commands: dict, node_id: str,
                                       display_name: str = "muse-gateway") -> dict:
        """Registra comandos como device_commands — o canal que o MODELO invoca
        (client.invoke). node_id deve ser um UUID persistente (vira um node
        pareado da conta). Exige subscribe global ativo na conexão.

        commands: {command_id: {description, required:{name:{type,description}},
                                optional:{...}, timeout_ms}}
        """
        async with self._reg_lock:
            return await self._register_device_commands_impl(
                commands, node_id=node_id, display_name=display_name)

    async def _register_device_commands_impl(self, commands: dict, node_id: str,
                                             display_name: str = "muse-gateway") -> dict:
        """Corpo do registro — SEM adquirir _reg_lock (o caller segura).

        Chame sob self._reg_lock (via register_device_commands ou do server,
        que precisa de check-then-act atômico).
        """
        self._last_reg_args = (commands, node_id, display_name)
        self._reg_commands = commands
        self._reg_inflight = True
        try:
            await self.connect()
            await self._ensure_global_subscribe()
            dev = {}
            for cid, schema in commands.items():
                dev[cid] = {
                    "description": schema.get("description", ""),
                    "required": schema.get("required", {}),
                    "optional": schema.get("optional", {}),
                    "permissions": [],
                    "timeout_ms": schema.get("timeout_ms", 300000),
                    "supports_background_execution": True,
                }
            body = json.dumps({
                "client_id": node_id,
                "platform": "web",
                "display_name": display_name,
                "version": "0.0.0",
                "capabilities": {
                    "data_sources": {},
                    "device_commands": dev,
                    "hatch_app_commands": {},
                },
            }).encode()
            status, resp = await self.request("POST", "/client/register-capabilities",
                                              body, timeout=30)
            print(f"[register-capabilities] status={status} "
                  f"resp={resp[:400]!r} node={node_id[:8]} cmds={list(dev)[:8]}",
                  flush=True)
            if status != 200:
                raise MuseError(f"register-capabilities: {status} {resp[:300]!r}")
            self._reg_gen = self._gen
            return json.loads(resp)
        finally:
            self._reg_inflight = False

    async def register_capabilities(self, commands: dict,
                                    client_id: str | None = None,
                                    platform: str = "web",
                                    display_name: str = "Muse Web") -> dict:
        """Registra comandos no protocolo nativo de tool-calling da Muse.

        commands: {command_id: {description, required: {...}, optional: {...},
                                datatype, timeout_ms}} — tipos: 1=str, 2=int,
        4=bool, 5=object. Retorna {accepted_hatch_app_commands, rejected_ids, ...}.
        """
        await self.connect()
        body = json.dumps({
            "client_id": client_id or f"hatch-web-tab:gateway-{uuid.uuid4().hex[:8]}",
            "platform": platform,
            "display_name": display_name,
            "version": "0.0.0",
            "capabilities": {
                "data_sources": {},
                "device_commands": {},
                "hatch_app_commands": commands,
            },
        }).encode()
        status, resp = await self.request("POST", "/client/register-capabilities",
                                          body, timeout=30)
        if status != 200:
            raise MuseError(f"register-capabilities: {status} {resp[:300]!r}")
        return json.loads(resp)

    async def invoke_result(self, invoke_id: str, payload,
                            error: dict | None = None) -> dict:
        """Responde uma invocacao da Muse (client.invoke -> invoke-result).
        Ramo ok=False e latente (nenhum call site passa None hoje); se um
        dia for usado para "resultado nao obtido", o code="result_unknown"
        evita nascer com semantica de falha definitiva (que induz retry
        cego de escrita — review externo 16/12).
        error (G01): rejeicao explicita — ok=False com o error dict dado
        (ex. review_forbidden: o revisor do goal nao executa ferramentas;
        o backend recebe a recusa em vez de aguardar resultado que nunca
        vem)."""
        ok = error is None and payload is not None
        if isinstance(payload, (dict, list)):
            payload_json = json.dumps(payload, ensure_ascii=False)
        elif isinstance(payload, str):
            payload_json = payload
        else:
            payload_json = json.dumps({"value": payload})
        body = json.dumps({
            "invoke_id": invoke_id,
            "ok": ok,
            **({"payload_json": payload_json} if ok else
               {"error": error or
                {"code": "result_unknown",
                 "message": "resultado nao obtido — pode ter "
                            "executado; verifique o estado antes "
                            "de repetir escrita"}}),
        }).encode()
        status, resp = await self.request("POST", "/client/invoke-result",
                                          body, timeout=30)
        out = {"status": status, "body": resp.decode("utf-8", "replace")[:200]}
        print(f"[{_now()}] [invoke_result] {invoke_id[:8]} -> {out}", flush=True)
        if status != 200:
            print(f"[{_now()}] [invoke_result] ERRO {invoke_id[:8]} status={status} body={out['body']!r}", flush=True)
        return out

    async def chat_text(self, session_id: str, message: str,
                        timeout: float = 300.0) -> str:
        """Conveniencia: retorna so o texto da resposta."""
        text = ""
        async for ev in self.chat(session_id, message, timeout):
            if ev.get("type") == "event" and ev.get("event") == "delta.text_append":
                text += ev.get("payload", {}).get("text", "")
        return text

    # ---------- conveniencia ----------

    async def sessions(self) -> list:
        status, body = await self.request("GET", "/api/session/list")
        if status != 200:
            raise MuseError(f"sessions.list: {status}")
        data = json.loads(body)
        return data.get("result", {}).get("sessions", [])
