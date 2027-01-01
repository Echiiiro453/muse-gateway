"""Soak test de estabilidade do muse-gateway (opt-in).

Tres modos, nenhum deles roda por acidente:

1. Real (gateway deployado, backend real): DESABILITADO por padrao.
   ``--run`` exige parametros explicitos de teto/duracao/orcamento
   (sem defaults): --base-url loopback, --chats, --interval,
   --max-calls, --duration-minutes, --budget-tokens e --report.
   A chave vem SOMENTE da variavel de ambiente MUSE_API_KEY; nunca
   e inferida de arquivo do repo, impressa ou gravada no relatorio.

       python scripts/soak_stability.py --preview --base-url http://127.0.0.1:18081 --chats 400 --interval 4.5 --max-calls 442 --duration-minutes 30 --budget-tokens 500000 --report soak.json
       python scripts/soak_stability.py --run --base-url http://127.0.0.1:18081 --chats 400 --interval 4.5 --max-calls 442 --duration-minutes 30 --budget-tokens 500000 --report soak.json

2. ``--offline-gateway`` (CI, sem rede externa): exercita o Gateway
   DE VERDADE no mesmo processo (server._run_chat_round_impl) com um
   MuseClient SIMULADO (eventos scriptados, zero rede), estado
   isolado em diretorio temporario e bloqueio de socket externo.
   Default: 1000 pedidos / 1800s virtuais. Gateway e gerador sao o
   MESMO processo: o RSS e reportado como processo combinado
   (gateway+generator), sem fingir um processo servidor separado.
   ``--pace real --duration-minutes 30`` roda ~30min de verdade
   exercitando o Gateway simulado.

       python scripts/soak_stability.py --offline-gateway --requests 1000
       python scripts/soak_stability.py --offline-gateway --pace real --duration-minutes 30 --requests 1000

3. ``--offline`` (CI, gerador numerico sintetico): NAO importa server
   nem exercita o Gateway; so gera metricas deterministicas por seed
   (default 1000 pedidos / 1800s virtuais). Util como baseline do
   gerador/checkpoints, mas nao prova estabilidade do Gateway —
   para isso use --offline-gateway.

       python scripts/soak_stability.py --offline --requests 1000

``--preview`` mostra o plano (real/offline/offline-gateway) SEM
trafego e sem carregar credencial: destino local, paralelismo,
maximo de requests e gatilhos de parada. Sem modo explicito o
script nao faz rede e sai com codigo 0 (opt-in).

Fases: (a) baseline healthz/metrics 10x; (b) carga mista em ciclos de 8
(chat nao-stream, chat stream, json_object, json_schema, tool_choice=
required, previous_response_id em 3 turns); (c) bordas sem backend
(response_format bogus -> 400, chave invalida -> 401; rate limit so e
medido via /metrics, nunca forcado); (d) pos-carga healthz/metrics 10x.

No modo real, a cada 10 chats captura RSS/threads do processo do
gateway deployado (PID pelo listener da porta via
Get-NetTCPConnection; psutil nao e requisito) e do gerador
separadamente.
Relatorio JSON no caminho local explicito de --report.
"""

from __future__ import annotations

import argparse
import base64
import asyncio
import ipaddress
import json
import math
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:18081"
TIMEOUT_S = 120.0
CYCLE = 8  # requests de chat por ciclo da carga mista
OFFLINE_DEFAULT_REQUESTS = 1000  # piso de CI: >=1000 pedidos sinteticos
OFFLINE_DEFAULT_VIRTUAL_S = 1800.0  # 30min virtuais no default de CI
OFFLINE_MAX_REQUESTS = 1_000_000
OFFLINE_TYPES = (
    "chat_nonstream", "chat_stream", "json_object", "json_schema",
    "tool_required", "responses_chain", "responses_chain",
    "responses_chain",
)
# Ciclo do --offline-gateway: cada passo e uma rodada real de
# _run_chat_round_impl; tool_continuation responde ao invoke do passo
# anterior (pending nao acumula).
GATEWAY_TYPES = (
    "chat_nonstream", "chat_stream_sse", "json_object", "json_schema",
    "tool_required", "tool_continuation", "anthropic_text",
    "skill_selected", "compaction", "review", "media_input",
    "media_generated", "responses_create", "responses_previous",
    "cancellation", "wait_review",
)
REAL_EXTRA_REQUESTS = 42  # baseline 20 + bordas 2 + pos-carga 20
# Latencia sintetica base (s) e tamanhos (chars) por tipo: numeros fixos
# do gerador, nao medicoes de backend. Tokens seguem a heuristica do
# gateway (ceil(chars/4), estimated=true; ver tests/test_usage_tokens.py)
# sem importar server (importar server teria efeitos de estado).
_OFFLINE_PROFILE = {
    "chat_nonstream": (0.80, 96, 48),
    "chat_stream": (1.10, 96, 64),
    "json_object": (0.95, 128, 72),
    "json_schema": (1.05, 192, 72),
    "tool_required": (1.20, 256, 96),
    "responses_chain": (0.90, 112, 56),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _is_loopback_base(base_url: str) -> bool:
    # A chave vai no Authorization: so loopback literal, sem credencial
    # embutida e sem redirect (mesma regra do e2e_smoke).
    try:
        parsed = urllib.parse.urlparse(base_url)
        host = parsed.hostname
        if parsed.scheme not in ("http", "https") or not host:
            return False
        if parsed.username or parsed.password:
            return False
        if host == "localhost":
            return True
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _is_conn_refused(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ConnectionRefusedError):
        return True
    return getattr(reason, "errno", None) in (111, 10061)


def http_request(base_url: str, api_key: str, path: str,
                 body: dict | None = None, stream: bool = False,
                 max_attempts: int = 4) -> dict:
    """Um request com retry so para conexao recusada (3x, backoff 2s+).

    Retorna dict com status (None se nao houve resposta), latencia,
    payload parseado (ou texto SSE resumido), usage e erro. Nunca levanta
    por 5xx/timeout: quem chama registra e continua o soak.
    """
    headers = {"Authorization": "Bearer " + api_key}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    attempts = 0
    while True:
        attempts += 1
        started = time.monotonic()
        request = urllib.request.Request(base_url + path, data=data,
                                         headers=headers)
        try:
            with _OPENER.open(request, timeout=TIMEOUT_S) as response:
                status = response.status
                if stream:
                    payload = _read_sse(response, started)
                else:
                    raw = response.read()
                    payload = _parse_json(raw)
            return {"status": status, "latency_s": time.monotonic() - started,
                    "payload": payload, "attempts": attempts, "error": None}
        except urllib.error.HTTPError as exc:
            raw = exc.read() if exc.fp is not None else b""
            return {"status": exc.code,
                    "latency_s": time.monotonic() - started,
                    "payload": _parse_json(raw), "attempts": attempts,
                    "error": None}
        except Exception as exc:  # timeout, reset, DNS etc: registra e segue
            if _is_conn_refused(exc) and attempts < max(1, max_attempts):
                time.sleep(2.0 * attempts)  # backoff 2s, 4s, 6s
                continue
            return {"status": None, "latency_s": time.monotonic() - started,
                    "payload": None, "attempts": attempts,
                    "error": type(exc).__name__}


def _parse_json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return None


def _read_sse(response, started: float) -> dict:
    """Consome o SSE ate [DONE]/EOF/deadline; resume chunks e texto."""
    chunks = 0
    chars = 0
    ttft_s = None
    done = False
    usage = None
    deadline = started + TIMEOUT_S
    while time.monotonic() < deadline:
        line = response.readline()
        if not line:
            break
        text = line.decode("utf-8", "replace").strip()
        if not text.startswith("data:"):
            continue
        data = text[5:].strip()
        if data == "[DONE]":
            done = True
            break
        chunks += 1
        try:
            payload = json.loads(data)
            if isinstance(payload.get("usage"), dict):
                # O chunk terminal inclui usage uma vez; nunca somar
                # metadados repetidos em chunks de progresso.
                usage = payload["usage"]
            delta = payload["choices"][0].get("delta") or {}
            content = delta.get("content")
            if isinstance(content, str):
                chars += len(content)
                if content and ttft_s is None:
                    ttft_s = time.monotonic() - started
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    return {"sse_chunks": chunks, "sse_chars": chars,
            "sse_done": done, "ttft_s": ttft_s, "usage": usage}


def estimate_tokens(text_or_chars) -> int:
    """ceil(chars/4), mesma heuristica documentada do gateway."""
    chars = (len(text_or_chars) if isinstance(text_or_chars, str)
             else int(text_or_chars))
    return -(-max(0, chars) // 4)


def generator_rss_mb() -> float | None:
    """RSS do processo GERADOR (este script), sem psutil/rede.

    Windows: GetProcessMemoryInfo via ctypes. POSIX: ru_maxrss
    (KB no Linux, bytes no macOS). None quando nao viavel — nunca
    inventa numero."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class _Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD),
                            ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            counters = _Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            # Sem restype/argtypes o pseudo-handle (-1) e truncado e
            # GetProcessMemoryInfo falha (RSS virava None no Windows).
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE, ctypes.POINTER(_Counters),
                wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            handle = kernel32.GetCurrentProcess()
            if not psapi.GetProcessMemoryInfo(
                    handle, ctypes.byref(counters), counters.cb):
                return None
            return round(counters.WorkingSetSize / 1048576, 2)
        import resource
        import sys
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        divisor = 1048576 if sys.platform == "darwin" else 1024
        return round(rss / divisor, 2)
    except Exception:
        return None


def _runtime_sample() -> dict:
    """Amostra agregada do gerador: RSS, tracemalloc, threads/tasks.

    Sem pid, caminhos, conteudo ou qualquer dado sensivel."""
    current = peak = None
    if tracemalloc.is_tracing():
        cur, pk = tracemalloc.get_traced_memory()
        current = round(cur / 1048576, 3)
        peak = round(pk / 1048576, 3)
    try:
        tasks = len(asyncio.all_tasks())
    except RuntimeError:
        tasks = 0  # gerador sincrono: nenhum loop rodando
    return {
        "generator_rss_mb": generator_rss_mb(),
        "tracemalloc_current_mb": current,
        "tracemalloc_peak_mb": peak,
        "threads": threading.active_count(),
        "asyncio_tasks": tasks,
    }


def _latency_summary(latencies: list[float]) -> dict:
    ordered = sorted(latencies)
    return {
        "n": len(ordered),
        "p50_s": _percentile(ordered, 50),
        "p95_s": _percentile(ordered, 95),
        "p99_s": _percentile(ordered, 99),
        "max_s": round(ordered[-1], 3) if ordered else None,
    }


def sample_process(port: int, label: str) -> dict:
    """RSS/threads do processo ouvindo na porta (PowerShell, sem psutil)."""
    script = (
        "$ErrorActionPreference='Stop';"
        f"$c=Get-NetTCPConnection -LocalPort {port} -State Listen |"
        " Select-Object -First 1;"
        "if(-not $c){throw 'no listener'};"
        "$procId=$c.OwningProcess;"
        "$p=Get-Process -Id $procId;"
        "$cim=Get-CimInstance Win32_Process -Filter \"ProcessId=$procId\";"
        "[pscustomobject]@{pid=$procId;name=$p.ProcessName;"
        "rss_bytes=$p.WorkingSet64;private_bytes=$p.PrivateMemorySize64;"
        "threads=$p.Threads.Count;"
        "is_server=([string]$cim.CommandLine -match 'server')}"
        " | ConvertTo-Json -Compress"
    )
    sample = {"label": label, "at": _now_iso(), "pid": None, "name": None,
              "rss_mb": None, "private_mb": None, "threads": None,
              "is_server": None, "error": None,
              # servidor (rss_mb/threads acima) vs gerador (abaixo)
              "generator_rss_mb": generator_rss_mb(),
              "generator_threads": threading.active_count()}
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30)
        if out.returncode != 0:
            sample["error"] = f"returncode={out.returncode}"
            return sample
        lines = (out.stdout or "").strip().splitlines()
        if not lines:
            sample["error"] = "empty_stdout"
            return sample
        data = json.loads(lines[-1])
        sample.update({
            "pid": data.get("pid"), "name": data.get("name"),
            "rss_mb": round(data["rss_bytes"] / 1048576, 2),
            "private_mb": round(data["private_bytes"] / 1048576, 2),
            "threads": data.get("threads"),
            "is_server": bool(data.get("is_server")),
        })
    except Exception as exc:
        sample["error"] = type(exc).__name__
    return sample


def _chat_text(payload) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content
                       if isinstance(part, dict)
                       and isinstance(part.get("text"), str))
    return ""


def _usage_of(payload) -> dict | None:
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None
    inp = usage.get("prompt_tokens", usage.get("input_tokens"))
    out = usage.get("completion_tokens", usage.get("output_tokens"))
    if inp is None and out is None:
        return None
    return {"input_tokens": int(inp or 0), "output_tokens": int(out or 0)}


def _responses_text(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    parts = []
    for item in payload.get("output") or []:
        if not isinstance(item, dict):
            continue
        for part in item.get("content") or []:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
    return "".join(parts)


class Soak:
    def __init__(self, base_url: str, api_key: str, chats: int,
                 interval_s: float, *, max_calls: int | None = None,
                 max_duration_s: float | None = None,
                 budget_tokens: int | None = None):
        self.base_url = base_url
        self.api_key = api_key
        self.chats = chats
        self.interval_s = interval_s
        self.max_calls = max_calls
        self.max_duration_s = max_duration_s
        self.budget_tokens = budget_tokens
        self.parallelism = 1  # sequencial por construcao
        self.stop_reason: str | None = None
        self._started_mono: float | None = None
        self.port = urllib.parse.urlparse(base_url).port or 18081
        self.run_id = uuid.uuid4().hex[:8]
        self.records: list[dict] = []
        self.samples: list[dict] = []
        self.checkpoints: list[dict] = []
        self.metrics_before: dict | None = None
        self.metrics_after: dict | None = None
        self._seq = 0

    def record(self, phase: str, rtype: str, result: dict,
               expected: int = 200, validation_error: str | None = None,
               extra: dict | None = None) -> dict:
        self._seq += 1
        status = result["status"]
        error = result["error"] or validation_error
        if status is not None and status != expected and error is None:
            error = f"expected HTTP {expected}"
        rec = {
            "seq": self._seq, "phase": phase, "type": rtype,
            "status": status, "expected_status": expected,
            "ok": status == expected and validation_error is None
                  and result["error"] is None,
            "latency_s": round(result["latency_s"], 3),
            "attempts": result["attempts"], "error": error,
            "usage": _usage_of(result["payload"]),
        }
        if extra:
            rec.update(extra)
        self.records.append(rec)
        if phase == "load":
            if status in (401, 403):
                self.stop_reason = "account_error"
            elif not rec["ok"]:
                self.stop_reason = "response_uncertain"
            elif rec["usage"] is None:
                # Sem usage não existe limite de tokens verificável.
                self.stop_reason = "usage_unavailable"
        return rec

    def calls_used(self) -> int:
        return sum(r["attempts"] for r in self.records)

    def tokens_used(self) -> int:
        return sum((r["usage"]["input_tokens"]
                    + r["usage"]["output_tokens"])
                   for r in self.records
                   if r["phase"] == "load" and r["usage"])

    def check_stop(self) -> str | None:
        """Gatilhos de parada do modo real (tetos explicitos)."""
        if self.stop_reason:
            return self.stop_reason
        if self.max_calls is not None \
                and self.calls_used() >= self.max_calls:
            self.stop_reason = "max_calls_reached"
        elif self.budget_tokens is not None \
                and self.tokens_used() >= self.budget_tokens:
            self.stop_reason = "budget_tokens_reached"
        elif self.max_duration_s is not None \
                and self._started_mono is not None \
                and time.monotonic() - self._started_mono \
                >= self.max_duration_s:
            self.stop_reason = "max_duration_reached"
        return self.stop_reason

    def request(self, api_key: str, path: str, body=None,
                stream: bool = False) -> dict | None:
        """HTTP respeitando o teto de chamadas (incl. retries)."""
        if self.check_stop():
            return None
        remaining = 4
        if self.max_calls is not None:
            remaining = min(4, self.max_calls - self.calls_used())
            if remaining < 1:
                self.stop_reason = "max_calls_reached"
                return None
        return http_request(self.base_url, api_key, path, body,
                            stream=stream, max_attempts=remaining)

    def health_metrics_round(self, phase: str, rounds: int = 10):
        last_metrics = None
        for _ in range(rounds):
            res = self.request(self.api_key, "/healthz")
            if res is None:
                break
            self.record(phase, "healthz", res)
            res = self.request(self.api_key, "/metrics?tail=1")
            if res is None:
                break
            self.record(phase, "metrics", res)
            if isinstance(res["payload"], dict):
                last_metrics = res["payload"]
        return last_metrics

    def chat(self, rtype: str, body: dict, validate, stream: bool = False,
             path: str = "/v1/chat/completions") -> dict:
        res = self.request(self.api_key, path, body, stream=stream)
        if res is None:  # teto atingido: sem chamada nova
            return None, None
        validation_error = None
        extra = {}
        if res["status"] == 200 and res["error"] is None:
            try:
                validation_error, extra = validate(res["payload"])
            except Exception as exc:
                validation_error = "validator:" + type(exc).__name__
        return self.record("load", rtype, res,
                           validation_error=validation_error, extra=extra), res

    def run_load(self) -> None:
        next_start = time.monotonic()
        chat_seq = 0
        for cycle in range(self.chats // CYCLE):
            prev_id = None
            for step in range(CYCLE):
                if self.check_stop():
                    return
                wait = next_start - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                next_start = time.monotonic() + self.interval_s
                chat_seq += 1
                user = f"soak-{self.run_id}-{cycle}-{step}"
                if step == 0:
                    self.chat("chat_nonstream", {
                        "model": "muse", "stream": False, "user": user,
                        "messages": [{"role": "user", "content":
                                      "Reply with exactly: OK"}],
                    }, lambda p: (None if _chat_text(p).strip()
                                  else "empty content", {}))
                elif step == 1:
                    self.chat("chat_stream", {
                        "model": "muse", "stream": True, "user": user,
                        "messages": [{"role": "user", "content":
                                      "Reply with exactly: OK"}],
                    }, lambda p: (None if p.get("sse_chunks")
                                  else "no SSE chunks",
                                  {"sse_chunks": p.get("sse_chunks"),
                                   "sse_done": p.get("sse_done"),
                                   "ttft_s": (round(p["ttft_s"], 3)
                                              if p.get("ttft_s") is not None
                                              else None)}),
                        stream=True)
                elif step == 2:
                    def check_json_object(p):
                        try:
                            obj = json.loads(_chat_text(p))
                        except ValueError:
                            return "content is not JSON", {}
                        return (None if isinstance(obj, dict)
                                else "JSON root is not an object", {})
                    self.chat("json_object", {
                        "model": "muse", "stream": False, "user": user,
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content":
                                      'Reply with a JSON object like '
                                      '{"ok": true, "n": 1} and nothing '
                                      'else.'}],
                    }, check_json_object)
                elif step == 3:
                    def check_json_schema(p):
                        try:
                            obj = json.loads(_chat_text(p))
                        except ValueError:
                            return "content is not JSON", {}
                        if not isinstance(obj, dict):
                            return "JSON root is not an object", {}
                        missing = [k for k in ("ok", "n") if k not in obj]
                        if missing:
                            return "missing required: " + ",".join(missing), {}
                        if not isinstance(obj["ok"], bool):
                            return "ok is not boolean", {}
                        if not isinstance(obj["n"], int) or \
                                isinstance(obj["n"], bool):
                            return "n is not integer", {}
                        return None, {}
                    self.chat("json_schema", {
                        "model": "muse", "stream": False, "user": user,
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "soak_ok", "strict": True,
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "ok": {"type": "boolean"},
                                        "n": {"type": "integer"}},
                                    "required": ["ok", "n"],
                                    "additionalProperties": False}}},
                        "messages": [{"role": "user", "content":
                                      "Reply with ok=true and n=1."}],
                    }, check_json_schema)
                elif step == 4:
                    def check_tool(p):
                        try:
                            calls = p["choices"][0]["message"].get(
                                "tool_calls") or []
                        except (KeyError, IndexError, TypeError):
                            calls = []
                        if not calls:
                            return "no tool_calls", {}
                        name = (calls[0].get("function") or {}).get("name")
                        return (None if name == "ping"
                                else f"unexpected tool: {name}",
                                {"tool_calls": len(calls)})
                    self.chat("tool_required", {
                        "model": "muse", "stream": False, "user": user,
                        "tool_choice": "required",
                        "tools": [{"type": "function", "function": {
                            "name": "ping",
                            "description": "Ping with a value.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "value": {"type": "string"}},
                                "required": ["value"]}}}],
                        "messages": [{"role": "user", "content":
                                      "Call the ping tool with value "
                                      "'soak'."}],
                    }, check_tool)
                else:
                    turn = step - 4  # 1, 2, 3
                    prompts = {
                        1: "Remember the code word: alpha. Reply: OK",
                        2: "What was the code word? Reply with it only.",
                        3: "Reply with exactly: OK",
                    }
                    body = {"model": "muse", "input": prompts[turn]}
                    if prev_id:
                        body["previous_response_id"] = prev_id

                    def check_resp(p, turn=turn):
                        if not isinstance(p, dict) or not p.get("id"):
                            return "missing response id", {}
                        text = _responses_text(p)
                        if turn == 2 and "alpha" not in text.lower():
                            return "chain lost code word", \
                                {"response_id": p["id"]}
                        return None, {"response_id": p["id"]}
                    rec, res = self.chat("responses_chain", body, check_resp,
                                         path="/v1/responses")
                    if rec is None:
                        return
                    rec["chain_turn"] = turn
                    payload = res["payload"]
                    prev_id = payload.get("id") if isinstance(payload, dict) \
                        else None
                if chat_seq % 10 == 0:
                    sample = sample_process(self.port,
                                            f"after_chat_{chat_seq}")
                    self.samples.append(sample)
                    errors = sum(1 for r in self.records if not r["ok"])
                    load_lat = [r["latency_s"] for r in self.records
                                if r["phase"] == "load"]
                    checkpoint = {
                        "chats_done": chat_seq,
                        "chats_planned": self.chats,
                        "calls_used": self.calls_used(),
                        "max_calls": self.max_calls,
                        "tokens_used_estimated": self.tokens_used(),
                        "budget_tokens": self.budget_tokens,
                        "stop_reason": self.check_stop(),
                        "errors": errors,
                        "latency": _latency_summary(load_lat),
                        "server_rss_mb": sample["rss_mb"],
                        "server_threads": sample["threads"],
                        "generator_rss_mb": sample["generator_rss_mb"],
                        "generator_threads":
                            sample["generator_threads"],
                    }
                    self.checkpoints.append(checkpoint)
                    print(json.dumps({
                        "checkpoint": checkpoint,
                        "progress_chats": chat_seq, "errors": errors,
                        "rss_mb": sample["rss_mb"],
                        "threads": sample["threads"]}), flush=True)

    def run_edges(self) -> None:
        # Bordas sem backend pesado; rate limit apenas medido no /metrics.
        res = self.request(self.api_key, "/v1/chat/completions", {
            "model": "muse", "stream": False,
            "response_format": {"type": "bogus"},
            "messages": [{"role": "user", "content": "hi"}]})
        if res is not None:
            self.record("edges", "edge_bogus_response_format", res,
                        expected=400)
        res = self.request("invalid-soak-key", "/v1/chat/completions", {
            "model": "muse", "stream": False,
            "messages": [{"role": "user", "content": "hi"}]})
        if res is not None:
            self.record("edges", "edge_invalid_key", res, expected=401)

    def run(self) -> dict:
        started_at = _now_iso()
        started = time.monotonic()
        self._started_mono = started
        self.samples.append(sample_process(self.port, "initial"))
        self.metrics_before = self.health_metrics_round("baseline")
        self.run_load()
        self.run_edges()
        self.metrics_after = self.health_metrics_round("post")
        self.samples.append(sample_process(self.port, "final"))
        return self.report(started_at, time.monotonic() - started)

    def report(self, started_at: str, duration_s: float) -> dict:
        by_type: dict[str, dict] = {}
        for rec in self.records:
            bucket = by_type.setdefault(rec["type"], {
                "n": 0, "ok": 0, "http_4xx": 0, "http_5xx": 0,
                "no_response": 0, "latencies": []})
            bucket["n"] += 1
            bucket["ok"] += int(rec["ok"])
            status = rec["status"]
            if status is None:
                bucket["no_response"] += 1
            elif 400 <= status < 500:
                bucket["http_4xx"] += 1
            elif status >= 500:
                bucket["http_5xx"] += 1
            bucket["latencies"].append(rec["latency_s"])
        summary = {}
        for rtype, bucket in by_type.items():
            lat = sorted(bucket.pop("latencies"))
            summary[rtype] = {
                **bucket,
                "p50_s": _percentile(lat, 50),
                "p95_s": _percentile(lat, 95),
                "p99_s": _percentile(lat, 99),
                "max_s": lat[-1] if lat else None,
            }
        rss = [s["rss_mb"] for s in self.samples if s["rss_mb"] is not None]
        threads = [s["threads"] for s in self.samples
                   if s["threads"] is not None]
        process = {
            "samples": self.samples,
            "rss_initial_mb": rss[0] if rss else None,
            "rss_final_mb": rss[-1] if rss else None,
            "rss_max_mb": max(rss) if rss else None,
            "rss_delta_mb": (round(rss[-1] - rss[0], 2)
                             if len(rss) >= 2 else None),
            "threads_initial": threads[0] if threads else None,
            "threads_final": threads[-1] if threads else None,
            "threads_max": max(threads) if threads else None,
        }
        consumption = _consumption_delta(self.metrics_before,
                                         self.metrics_after)
        client_usage = {"input_tokens": 0, "output_tokens": 0,
                        "total_tokens": 0, "requests": 0,
                        "estimated": True}
        for rec in self.records:
            if rec["phase"] == "load" and rec["usage"]:
                client_usage["input_tokens"] += rec["usage"]["input_tokens"]
                client_usage["output_tokens"] += \
                    rec["usage"]["output_tokens"]
                client_usage["requests"] += 1
        client_usage["total_tokens"] = (client_usage["input_tokens"]
                                        + client_usage["output_tokens"])
        anomalies = self.anomalies(process, consumption)
        return {
            "meta": {
                "started_at": started_at, "finished_at": _now_iso(),
                "duration_s": round(duration_s, 1),
                "base_url": self.base_url, "chats_planned": self.chats,
                "interval_s": self.interval_s, "run_id": self.run_id,
                "total_requests": len(self.records),
                "calls_used": self.calls_used(),
                "max_calls": self.max_calls,
                "max_duration_s": self.max_duration_s,
                "budget_tokens": self.budget_tokens,
                "tokens_used_estimated": self.tokens_used(),
                "parallelism": self.parallelism,
                "stop_reason": self.check_stop() or "completed",
            },
            "summary_by_type": summary,
            "checkpoints": self.checkpoints,
            "process": process,
            "metrics": {
                "consumption_before": _consumption_total(self.metrics_before),
                "consumption_after": _consumption_total(self.metrics_after),
                "consumption_delta": consumption,
                "client_usage_sum": client_usage,
                "rate_limit_before": (self.metrics_before or {}).get(
                    "rate_limit"),
                "rate_limit_after": (self.metrics_after or {}).get(
                    "rate_limit"),
            },
            "anomalies": anomalies,
            "errors": [r for r in self.records if not r["ok"]],
            "records": self.records,
        }

    def anomalies(self, process: dict, consumption: dict | None) -> list:
        found = []
        for rec in self.records:
            if rec["status"] is not None and rec["status"] >= 500:
                found.append({"kind": "http_5xx", "seq": rec["seq"],
                              "type": rec["type"], "status": rec["status"]})
            if rec["status"] == 429:
                found.append({"kind": "http_429", "seq": rec["seq"],
                              "type": rec["type"]})
            if rec["latency_s"] > 30:
                found.append({"kind": "latency_over_30s", "seq": rec["seq"],
                              "type": rec["type"],
                              "latency_s": rec["latency_s"]})
            if not rec["ok"] and rec["phase"] == "load":
                found.append({"kind": "load_failure", "seq": rec["seq"],
                              "type": rec["type"],
                              "status": rec["status"],
                              "error": rec["error"]})
        delta = process["rss_delta_mb"]
        if delta is not None and delta > 50:
            found.append({"kind": "rss_growth_over_50mb",
                          "rss_delta_mb": delta})
        threads = [s["threads"] for s in self.samples
                   if s["threads"] is not None]
        if len(threads) >= 3 and threads[-1] > threads[0] and all(
                b >= a for a, b in zip(threads, threads[1:])):
            found.append({"kind": "threads_monotonic_growth",
                          "threads": threads})
        load_ok = sum(1 for r in self.records
                      if r["phase"] == "load" and r["status"] == 200)
        if consumption is not None and \
                consumption["requests"] != load_ok:
            found.append({
                "kind": "metrics_requests_mismatch",
                "metrics_delta_requests": consumption["requests"],
                "load_http_200": load_ok,
                "note": "trafego concorrente de outras sessoes tambem "
                        "conta no /metrics"})
        return found


def _percentile(sorted_values: list[float], pct: float):
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100) * (len(sorted_values) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[int(rank)]
    frac = rank - low
    return round(sorted_values[low] * (1 - frac)
                 + sorted_values[high] * frac, 3)


def _consumption_total(metrics: dict | None):
    if not isinstance(metrics, dict):
        return None
    total = (metrics.get("consumption") or {}).get("total")
    return total if isinstance(total, dict) else None


def _consumption_delta(before: dict | None, after: dict | None):
    b, a = _consumption_total(before), _consumption_total(after)
    if b is None or a is None:
        return None
    return {key: int(a.get(key, 0)) - int(b.get(key, 0))
            for key in ("requests", "input_tokens", "output_tokens",
                        "total_tokens")}


# ---------- modo offline deterministico (sem rede) ----------

def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=True),
                   encoding="utf-8")
    os.replace(tmp, path)  # checkpoint nunca deixa JSON truncado


def _finite_positive(value) -> bool:
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def resolve_real_chats(chats, interval_s, duration_minutes):
    """Chats do modo real: default 120; --duration-minutes dimensiona
    para duracao minima de pacing (ex.: 30min), arredondando para
    cima em ciclos de 8. Retorna (chats, erro)."""
    if not _finite_positive(interval_s):
        return None, "--interval must be a finite number > 0"
    if duration_minutes is not None and \
            not _finite_positive(duration_minutes):
        return None, "--duration-minutes must be a finite number > 0"
    if chats is None:
        if duration_minutes is None:
            chats = 120
        else:
            needed = math.ceil(duration_minutes * 60 / interval_s)
            chats = math.ceil(needed / CYCLE) * CYCLE
    if chats < CYCLE or chats % CYCLE != 0:
        return None, "--chats must be a multiple of 8"
    if duration_minutes is not None and \
            chats * interval_s < duration_minutes * 60:
        return None, ("--chats x --interval is shorter than "
                      "--duration-minutes")
    return chats, None


def preview_plan(*, offline: bool, base_url: str, chats: int | None,
                 interval_s: float, requests: int,
                 virtual_duration_s: float, checkpoint_every: int,
                 pace: str, offline_gateway: bool = False,
                 report_path: str | None = None,
                 max_calls: int | None = None,
                 duration_minutes: float | None = None,
                 budget_tokens: int | None = None,
                 explicit_missing: list | None = None) -> dict:
    """Plano sem trafego: nao carrega credencial nem abre socket.

    Mostra destino local, paralelismo, maximo de requests e gatilhos
    de parada de cada modo, sem nenhum valor de credencial."""
    destination = {
        "report_path": report_path,
        "report_local_only": True,
    }
    if offline or offline_gateway:
        gateway = bool(offline_gateway)
        return {
            "case": "preview",
            "mode": "offline_gateway" if gateway else "offline",
            "traffic": False,
            "network": ("external_network_best_effort_blocked"
                        if gateway else "none"),
            "api_key_loaded": False,
            "credentials": {"loaded": False, "required": False},
            "gateway_exercised": gateway,
            "simulated_client": gateway,
            "process_model": ("in_process_gateway_and_generator"
                              if gateway else "generator_only"),
            "server_process": False,
            "destination": destination,
            "parallelism": 1,
            "requests_planned": requests, "total_requests": requests,
            "max_requests": requests,
            "virtual_duration_s": round(virtual_duration_s, 3),
            "virtual_interval_s": round(virtual_duration_s / requests, 6),
            "pace": pace,
            "estimated_real_duration_s": (
                round(virtual_duration_s, 3) if pace == "real" else None),
            "checkpoint_every_requests": checkpoint_every,
            "checkpoint_count": math.ceil(requests / checkpoint_every),
            "stop_triggers": [
                "planned_requests_completed",
                "checkpoint_report_written_atomically",
            ],
        }
    planned_total = chats + REAL_EXTRA_REQUESTS
    return {
        "case": "preview", "mode": "real", "traffic": False,
        "network": "none", "api_key_loaded": False,
        "credentials": {
            "loaded": False,
            "source_for_run": "MUSE_API_KEY environment variable only",
            "repo_key_file_read": False,
        },
        "requires_run": True, "base_url": base_url,
        "destination": {**destination, "base_url": base_url,
                        "loopback_only": True},
        "parallelism": 1,
        "chats_planned": chats, "total_requests": planned_total,
        "planned_total_requests": planned_total,
        "max_requests": max_calls if max_calls is not None
        else planned_total,
        "caps": {"max_calls": max_calls,
                 "duration_minutes": duration_minutes,
                 "budget_tokens": budget_tokens},
        "explicit_missing_for_run": explicit_missing or [],
        "interval_s": interval_s,
        "estimated_min_duration_s": round(chats * interval_s, 3),
        "checkpoint_every_chats": 10, "checkpoint_count": chats // 10,
        "stop_triggers": [
            "max_calls_reached",
            "max_duration_reached",
            "budget_tokens_reached",
            "account_error",
            "response_uncertain",
            "usage_unavailable",
            "planned_requests_completed",
        ],
    }


def run_offline(*, requests: int = OFFLINE_DEFAULT_REQUESTS,
                seed: int = 1234,
                virtual_duration_s: float = OFFLINE_DEFAULT_VIRTUAL_S,
                checkpoint_every: int = 100, pace: str = "virtual",
                report_path: Path | None = None,
                sleep_fn=None, monotonic_fn=None) -> dict:
    """Soak sintetico deterministico: zero rede, zero server import.

    So agregados no relatorio (sem registros por pedido, conteudo,
    ids ou chave). ``deterministic`` e identico entre execucoes com a
    mesma seed/config; RSS/tracemalloc/tempo real ficam em ``runtime``
    e nos checkpoints. Com ``report_path``, cada checkpoint grava o
    relatorio parcial atomicamente (sobrevive a interrupcao numa
    execucao longa com ``pace='real'``)."""
    if (isinstance(requests, bool) or not isinstance(requests, int)
            or not 1 <= requests <= OFFLINE_MAX_REQUESTS):
        raise ValueError("requests fora do intervalo suportado")
    if (isinstance(checkpoint_every, bool)
            or not isinstance(checkpoint_every, int)
            or checkpoint_every < 1):
        raise ValueError("checkpoint_every deve ser inteiro >= 1")
    if not _finite_positive(virtual_duration_s):
        raise ValueError("virtual_duration_s deve ser finito e > 0")
    if pace not in ("virtual", "real"):
        raise ValueError("pace deve ser 'virtual' ou 'real'")
    sleep_fn = time.sleep if sleep_fn is None else sleep_fn
    monotonic_fn = time.monotonic if monotonic_fn is None else monotonic_fn
    interval_s = virtual_duration_s / requests
    rng = random.Random(seed)
    latencies: list[float] = []
    by_type = {name: {"latencies": [], "input_tokens": 0,
                      "output_tokens": 0}
               for name in dict.fromkeys(OFFLINE_TYPES)}
    totals = {"input_tokens": 0, "output_tokens": 0}
    checkpoints: list[dict] = []
    started = monotonic_fn()
    tracing_started = not tracemalloc.is_tracing()
    if tracing_started:
        tracemalloc.start()
    initial = _runtime_sample()
    def build(status: str, done: int) -> dict:
        summary = {}
        for name, bucket in by_type.items():
            summary[name] = {
                "n": len(bucket["latencies"]),
                "ok": len(bucket["latencies"]), "errors": 0,
                "latency": _latency_summary(bucket["latencies"]),
                "tokens": {
                    "input_tokens": bucket["input_tokens"],
                    "output_tokens": bucket["output_tokens"],
                    "total_tokens": (bucket["input_tokens"]
                                     + bucket["output_tokens"]),
                    "estimated": True},
            }
        rss = [c["generator_rss_mb"] for c in checkpoints
               if c["generator_rss_mb"] is not None]
        peaks = [c["tracemalloc_peak_mb"] for c in checkpoints
                 if c["tracemalloc_peak_mb"] is not None]
        final = checkpoints[-1] if checkpoints else initial
        return {
            "meta": {"mode": "offline", "status": status,
                     "traffic": False, "network": "none", "pace": pace,
                     "server_rss_mb": None,
                     "server_rss_note": "offline: sem processo servidor",
                     "total_requests": done},
            "deterministic": {
                "seed": seed, "requests_planned": requests,
                "requests_done": done, "ok": done, "errors": 0,
                "virtual_duration_s": round(done * interval_s, 3),
                "virtual_interval_s": round(interval_s, 6),
                "latency": _latency_summary(latencies),
                "tokens": {**totals,
                           "total_tokens": (totals["input_tokens"]
                                            + totals["output_tokens"]),
                           "estimated": True},
                "summary_by_type": summary},
            "runtime": {
                "real_elapsed_s": round(monotonic_fn() - started, 3),
                "generator_rss_initial_mb": initial["generator_rss_mb"],
                "generator_rss_final_mb": final["generator_rss_mb"],
                "generator_rss_max_mb": max(rss) if rss else None,
                "tracemalloc_current_mb":
                    final["tracemalloc_current_mb"],
                "tracemalloc_peak_mb": max(peaks) if peaks else None,
                "threads": final["threads"],
                "asyncio_tasks": final["asyncio_tasks"]},
            "checkpoints": checkpoints,
        }
    try:
        for i in range(requests):
            if pace == "real" and i:
                wait = started + i * interval_s - monotonic_fn()
                if wait > 0:
                    sleep_fn(wait)
            rtype = OFFLINE_TYPES[i % CYCLE]
            base_lat, in_chars, out_chars = _OFFLINE_PROFILE[rtype]
            latency = base_lat * rng.uniform(0.85, 1.30)
            if rng.random() < 0.02:  # cauda deterministica (~2%)
                latency *= 2.5
            latency = round(latency, 6)
            in_tokens = estimate_tokens(in_chars + rng.randint(0, 32))
            out_tokens = estimate_tokens(out_chars + rng.randint(0, 24))
            latencies.append(latency)
            bucket = by_type[rtype]
            bucket["latencies"].append(latency)
            bucket["input_tokens"] += in_tokens
            bucket["output_tokens"] += out_tokens
            totals["input_tokens"] += in_tokens
            totals["output_tokens"] += out_tokens
            done = i + 1
            if done % checkpoint_every == 0 or done == requests:
                checkpoints.append({
                    "requests_done": done,
                    "requests_planned": requests, "ok": done,
                    "errors": 0,
                    "virtual_elapsed_s": round(done * interval_s, 3),
                    "real_elapsed_s": round(monotonic_fn() - started, 3),
                    "latency": _latency_summary(latencies),
                    "tokens": {**totals,
                               "total_tokens": (totals["input_tokens"]
                                                + totals["output_tokens"]),
                               "estimated": True},
                    "server_rss_mb": None, **_runtime_sample()})
                if report_path is not None:
                    _write_json_atomic(Path(report_path), build(
                        "completed" if done == requests else "running",
                        done))
        return build("completed", requests)
    finally:
        if tracing_started:
            tracemalloc.stop()


# ---------- modo offline-gateway (Gateway + cliente simulado) ----------

_MARKER_RE = re.compile(r"SOAKMARK-\d+-(\d+)-\d+")
_CONV_RE = re.compile(r"SOAKCONV-\d+-(\d+)")
_GATEWAY_SLOTS = 6
_MEDIA_URL = "https://example.invalid/soak-media.webp"
_MEDIA_DECLARED_BYTES = 4096
_PNG_1PX = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")


class _SimulatedMuseClient:
    """Backend simulado: observa marcadores/categorias, zero rede.

    So contadores agregados sao retidos; prompts/respostas nao sao
    guardados. Cada prompt deve conter um unico marcador de conversa
    (exceto previous_response_id, cujo historico repete o marcador da
    mesma conversa)."""

    ultima_sessao = "sid-soak-offline-gateway"
    instances = connect_calls = chat_calls = continue_calls = 0
    register_calls = session_opens = cancel_calls = 0
    marker_prompts = single_marker_prompts = multi_marker_prompts = 0
    skill_prompts = compaction_prompts = review_prompts = 0
    wait_prompts = media_input_calls = media_input_items = 0
    media_input_bytes = media_generated_calls = 0
    media_generated_declared_bytes = tool_result_calls = 0
    previous_context_prompts = forget_calls = 0
    cross_marker_violations = session_slot_violations = 0
    _session_slots: dict = {}

    @classmethod
    def reset_counters(cls) -> None:
        for name in list(vars(cls)):
            if isinstance(getattr(cls, name), int):
                setattr(cls, name, 0)
        cls._session_slots = {}

    @classmethod
    def counters(cls) -> dict:
        out = {name: getattr(cls, name) for name in (
            "instances", "connect_calls", "chat_calls",
            "continue_calls", "register_calls", "session_opens",
            "cancel_calls", "marker_prompts",
            "single_marker_prompts", "multi_marker_prompts",
            "skill_prompts", "compaction_prompts", "review_prompts",
            "wait_prompts", "media_input_calls",
            "media_input_items", "media_input_bytes",
            "media_generated_calls",
            "media_generated_declared_bytes", "tool_result_calls",
            "previous_context_prompts", "forget_calls",
            "cross_marker_violations", "session_slot_violations")}
        out["observed_sessions"] = len(cls._session_slots)
        out["observed_slots"] = len(set(cls._session_slots.values()))
        return out

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        type(self).instances += 1
        self._fechado = self._closed = False
        self.dedicated = False
        self.ws = None
        self._vm_id = "simulated"
        self._gen = 1
        self._reg_lock = asyncio.Lock()
        self._reg_gen = self._reg_commands = self._last_reg_args = None

    async def connect(self) -> None:
        type(self).connect_calls += 1

    async def close(self) -> None:
        self._fechado = self._closed = True

    async def open_session(self) -> str:
        type(self).session_opens += 1
        return f"sid-soak-{type(self).session_opens}"

    def forget_session(self, sid) -> None:
        type(self).forget_calls += 1

    async def _register_device_commands_impl(self, wanted, node_id=None,
                                              display_name=None):
        type(self).register_calls += 1
        return {"ok": True}

    async def _cancel_chat(self, session_id) -> None:
        type(self).cancel_calls += 1

    async def request(self, method, path, timeout=15):
        return 200, b"{}"

    def renew_session_cookies(self):
        return 200, False

    @classmethod
    def _observe(cls, session_id, text: str, items,
                 count_prompt: bool = True) -> None:
        markers = _MARKER_RE.findall(text)
        slots = {int(x) for x in markers}
        slots |= {int(x) for x in _CONV_RE.findall(text)}
        if len(slots) > 1:
            cls.cross_marker_violations += 1
        elif slots:
            slot = next(iter(slots))
            known = cls._session_slots.get(session_id)
            if known is None:
                cls._session_slots[session_id] = slot
            elif known != slot:
                cls.session_slot_violations += 1
                cls.cross_marker_violations += 1
        if markers and count_prompt:
            cls.marker_prompts += 1
            distinct = set(_MARKER_RE.finditer(text))
            texts = {m.group(0) for m in distinct}
            if len(texts) == 1:
                cls.single_marker_prompts += 1
            else:
                cls.multi_marker_prompts += 1
        if "SKILL SELECIONADA: soak-skill" in text:
            cls.skill_prompts += 1
        if "[instrucao do gateway sobre o resumo]" in text:
            cls.compaction_prompts += 1
        if "SOAK_GATEWAY_REVIEW_WAIT" in text:
            cls.wait_prompts += 1
        elif "SOAK_GATEWAY_REVIEW" in text:
            cls.review_prompts += 1
        if "resposta responses simulada" in text:
            cls.previous_context_prompts += 1
        if items:
            cls.media_input_calls += 1
            for item in items if isinstance(items, list) else []:
                cls.media_input_items += 1
                raw = ""
                if isinstance(item, dict):
                    raw = str(item.get("data_base64") or "")
                    if not raw and isinstance(item.get("data"), str):
                        raw = item["data"]
                if raw:
                    try:
                        cls.media_input_bytes += len(
                            base64.b64decode(raw, validate=False))
                    except Exception:
                        pass

    async def chat(self, session_id, prompt, items=None):
        cls = type(self)
        cls.chat_calls += 1
        call_no = cls.chat_calls
        text = prompt if isinstance(prompt, str) else ""
        cls._observe(session_id, text, items)

        def ev(name, payload):
            return {"type": "event", "event": name, "payload": payload}

        if "SOAK_GATEWAY_CANCEL" in text:
            yield ev("delta.text_append",
                     {"text": "parcial antes do cancelamento "})
            await asyncio.sleep(30)  # cliente desconecta; round cancela
        elif "SOAK_GATEWAY_MEDIA_GENERATED" in text:
            cls.media_generated_calls += 1
            cls.media_generated_declared_bytes += _MEDIA_DECLARED_BYTES
            yield ev("media.commentary", {"session_id": session_id})
            yield ev("delta.presentation", {
                "kind": "image", "data": {"images": [{
                    "label": "soak", "byte_len": _MEDIA_DECLARED_BYTES,
                    "variants": {"original": _MEDIA_URL}}]}})
            yield ev("delta.text_append",
                     {"text": "midia simulada entregue."})
        elif "SOAK_GATEWAY_TOOL" in text:
            yield ev("client.invoke", {
                "invoke_id": f"inv-soak-{call_no}",
                "command_id": "ping",
                "params_json": '{"value": "soak"}'})
        elif "SOAK_GATEWAY_JSON" in text:
            yield ev("delta.text_append",
                     {"text": '{"ok": true, "n": 1}'})
        elif "SOAK_GATEWAY_REVIEW_WAIT" in text:
            yield ev("delta.text_append", {"text": (
                '{"verdict":"wait","reason":"aguardar soak"}')})
        elif "SOAK_GATEWAY_REVIEW" in text:
            yield ev("delta.text_append", {"text": (
                '{"verdict":"done","reason":"soak conferido"}')})
        elif "[instrucao do gateway sobre o resumo]" in text:
            yield ev("delta.text_append", {"text": (
                "1) Objetivo: soak. 2) Restricoes: offline. "
                "3) Estado REAL verificado: historico recebido. "
                "4) PROXIMO PASSO NAO CONCLUIDO: continuar soak.")})
        elif "SOAK_GATEWAY_RESPONSES" in text:
            yield ev("delta.text_append",
                     {"text": "resposta responses simulada " * 3})
        elif "SKILL SELECIONADA: soak-skill" in text:
            yield ev("delta.text_append",
                     {"text": "skill soak aplicada " * 3})
        else:
            for _ in range(4 + (call_no % 3)):
                await asyncio.sleep(0)
                yield ev("delta.text_append",
                         {"text": "bloco de texto simulado " * 3})
        yield ev("delta.message_done", {"status": "completed"})

    async def continue_turn(self, session_id, invoke_results,
                            pre_text: str = ""):
        cls = type(self)
        cls.continue_calls += 1
        blob = json.dumps(invoke_results, ensure_ascii=False, default=str)
        cls._observe(session_id, blob, None, count_prompt=False)
        if "pong" in blob:
            cls.tool_result_calls += 1
        for _ in range(4):
            await asyncio.sleep(0)
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"text": "continuacao simulada " * 3}}
        yield {"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}


class _GatewayRequestFake:
    def __init__(self):
        self.headers = {}
        self.disconnected = False

    async def is_disconnected(self) -> bool:
        return self.disconnected


def _is_loopback_host(host) -> bool:
    if host is None or host == "" or host == "localhost":
        return True
    try:
        return ipaddress.ip_address(str(host)).is_loopback
    except ValueError:
        return False


class _ExternalNetworkBlock:
    """Bloqueia socket/DNS externo; loopback segue livre."""

    def __init__(self):
        self.blocked_attempts = 0
        self._saved = None

    def __enter__(self):
        block = self
        saved = {
            "connect": socket.socket.connect,
            "connect_ex": socket.socket.connect_ex,
            "sendto": socket.socket.sendto,
            "sendmsg": getattr(socket.socket, "sendmsg", None),
            "create_connection": socket.create_connection,
            "getaddrinfo": socket.getaddrinfo,
            "gethostbyname": socket.gethostbyname,
            "gethostbyname_ex": socket.gethostbyname_ex,
        }
        self._saved = saved

        def guard(address):
            host = address[0] if isinstance(address, tuple) else None
            if isinstance(address, tuple) and not _is_loopback_host(host):
                block.blocked_attempts += 1
                raise OSError("external network blocked in "
                              "offline-gateway")

        def connect(sock, address):
            guard(address)
            return saved["connect"](sock, address)

        def connect_ex(sock, address):
            guard(address)
            return saved["connect_ex"](sock, address)

        def _guard_datagram(sock, args):
            # sendto(data[, flags], address) /
            # sendmsg(buffers[, ancdata[, flags[, address]]]):
            # sem endereco explicito, vale o peer ja conectado.
            address = next((a for a in reversed(args)
                            if isinstance(a, tuple)), None)
            if address is None:
                try:
                    address = sock.getpeername()
                except OSError:
                    return  # nao conectado: o send falha sozinho
            guard(address)

        def sendto(sock, data, *args):
            _guard_datagram(sock, args)
            return saved["sendto"](sock, data, *args)

        def sendmsg(sock, buffers, *args):
            _guard_datagram(sock, args)
            return saved["sendmsg"](sock, buffers, *args)

        def create_connection(address, *args, **kwargs):
            guard(address)
            return saved["create_connection"](address, *args, **kwargs)

        def _guard_host(host):
            if not _is_loopback_host(host):
                block.blocked_attempts += 1
                raise OSError("external network blocked in "
                              "offline-gateway")

        def getaddrinfo(host, *args, **kwargs):
            _guard_host(host)
            return saved["getaddrinfo"](host, *args, **kwargs)

        def gethostbyname(host):
            _guard_host(host)
            return saved["gethostbyname"](host)

        def gethostbyname_ex(host):
            _guard_host(host)
            return saved["gethostbyname_ex"](host)

        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex
        socket.socket.sendto = sendto
        if saved["sendmsg"] is not None:
            socket.socket.sendmsg = sendmsg
        socket.create_connection = create_connection
        socket.getaddrinfo = getaddrinfo
        socket.gethostbyname = gethostbyname
        socket.gethostbyname_ex = gethostbyname_ex
        return self

    def __exit__(self, *exc):
        saved = self._saved or {}
        socket.socket.connect = saved["connect"]
        socket.socket.connect_ex = saved["connect_ex"]
        socket.socket.sendto = saved["sendto"]
        if saved.get("sendmsg") is not None:
            socket.socket.sendmsg = saved["sendmsg"]
        socket.create_connection = saved["create_connection"]
        socket.getaddrinfo = saved["getaddrinfo"]
        socket.gethostbyname = saved["gethostbyname"]
        socket.gethostbyname_ex = saved["gethostbyname_ex"]
        self._saved = None
        return False


_GATEWAY_TOOL = {
    "type": "function",
    "function": {
        "name": "ping", "description": "Ping with a value.",
        "parameters": {"type": "object",
                       "properties": {"value": {"type": "string"}},
                       "required": ["value"]},
    },
}


def _gateway_body(rtype, marker, user, first, last_call, previous_id):
    """Primeira user constante por slot; marcador do turno depois."""
    text = f"{marker} SOAK_GATEWAY_TEXT carga offline do gateway."
    head = {"role": "user", "content": first}
    if rtype == "anthropic_text":
        return "direct", "anthropic", {
            "model": "muse", "max_tokens": 256, "stream": False,
            "metadata": {"user_id": user},
            "messages": [head, {"role": "user", "content": text}]}
    if rtype in ("responses_create", "responses_previous"):
        body = {"model": "muse", "store": True, "user": user}
        if rtype == "responses_create":
            body["input"] = [head, {"role": "user", "content": (
                f"{marker} SOAK_GATEWAY_RESPONSES inicio.")}]
        else:
            body["input"] = (f"{marker} SOAK_GATEWAY_RESPONSES "
                             "continue.")
            body["previous_response_id"] = previous_id or "resp-missing"
        return "asgi", "/v1/responses", body
    body = {"model": "muse", "user": user, "stream": False,
            "messages": [head, {"role": "user", "content": text}]}
    if rtype == "chat_stream_sse":
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        return "asgi", "/v1/chat/completions", body
    if rtype in ("json_object", "json_schema"):
        body["messages"][1]["content"] = (
            f"{marker} SOAK_GATEWAY_JSON responda somente o JSON.")
        body["response_format"] = (
            {"type": "json_object"} if rtype == "json_object" else {
                "type": "json_schema", "json_schema": {
                    "name": "soak_ok", "strict": True,
                    "schema": {"type": "object",
                               "properties": {
                                   "ok": {"type": "boolean"},
                                   "n": {"type": "integer"}},
                               "required": ["ok", "n"],
                               "additionalProperties": False}}})
    elif rtype == "tool_required":
        body["messages"][1]["content"] = (
            f"{marker} SOAK_GATEWAY_TOOL chame ping com value soak.")
        body["tools"] = [_GATEWAY_TOOL]
        body["tool_choice"] = "required"
    elif rtype == "tool_continuation":
        call = last_call or {"id": "inv-soak-missing", "name": "ping",
                             "arguments": {"value": "soak"}}
        body["tools"] = [_GATEWAY_TOOL]
        body["messages"] = [
            head,
            {"role": "assistant", "content": None, "tool_calls": [{
                "id": call["id"], "type": "function",
                "function": {"name": call.get("name") or "ping",
                             "arguments": json.dumps(
                                 call.get("arguments")
                                 or {"value": "soak"})}}]},
            {"role": "tool", "tool_call_id": call["id"],
             "content": f"pong {marker}"}]
    elif rtype == "skill_selected":
        body["messages"] = [
            {"role": "system",
             "content": "SKILL SELECIONADA: soak-skill; responda curto."},
            head, {"role": "user", "content": text}]
    elif rtype == "compaction":
        body["model"] = "muse-compaction"
        body["request_kind"] = "compaction"
        body["messages"] = [
            head, {"role": "assistant", "content": "estado parcial."},
            {"role": "user",
             "content": f"{marker} Resuma o historico."}]
        return "asgi", "/v1/chat/completions", body
    elif rtype in ("review", "wait_review"):
        token = ("SOAK_GATEWAY_REVIEW_WAIT" if rtype == "wait_review"
                 else "SOAK_GATEWAY_REVIEW")
        body["messages"] = [
            head, {"role": "user", "content": f"{marker} {token} tarefa."},
            {"role": "user", "content": (
                "You are now the reviewer. Avalie e responda o "
                "veredito JSON.")}]
        return "asgi", "/v1/chat/completions", body
    elif rtype == "media_input":
        body["messages"][1]["content"] = [
            {"type": "text",
             "text": f"{marker} SOAK_GATEWAY_MEDIA_INPUT descreva."},
            {"type": "image_url", "image_url": {
                "url": f"data:image/png;base64,{_PNG_1PX}"}}]
    elif rtype == "media_generated":
        body["messages"][1]["content"] = (
            f"{marker} SOAK_GATEWAY_MEDIA_GENERATED gere midia.")
    elif rtype == "cancellation":
        body["messages"][1]["content"] = (
            f"{marker} SOAK_GATEWAY_CANCEL responda devagar.")
    return "direct", "openai", body


def _allocation_snapshot(label: str, done: int) -> dict:
    """Alocacoes vivas por site: gateway (server.py/muse/) x gerador.

    Nao e RSS: RSS do processo compartilhado e reportado a parte,
    rotulado same_process. Snapshot so em marcos (50/1000/drenagem)
    para nao degradar a carga nem reter prompts/respostas."""
    out = {"label": label, "requests_done": done,
           "gateway_bytes": 0, "gateway_blocks": 0,
           "generator_bytes": 0, "generator_blocks": 0,
           "other_bytes": 0, "other_blocks": 0}
    if not tracemalloc.is_tracing():
        return out
    for stat in tracemalloc.take_snapshot().statistics("traceback"):
        frames = [f.filename.replace("\\", "/")
                  for f in stat.traceback]
        site = frames[-1] if frames else ""
        if site.endswith("scripts/soak_stability.py"):
            key = "generator"
        elif site.endswith("/server.py") or "/muse/" in site:
            key = "gateway"
        else:
            key = "other"
        out[key + "_bytes"] += stat.size
        out[key + "_blocks"] += stat.count
    return out


async def _asgi_call(server, path: str, body: dict, t0: float) -> dict:
    """POST ASGI direto; chunks com timestamp p/ parse do TTFT."""
    raw = json.dumps(body).encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0"},
        "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"127.0.0.1"),
                    (b"authorization", b"Bearer k-soak-offline-local"),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(raw)).encode())],
        "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 80)}
    sent_body = False
    status = None
    chunks: list = []

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": raw,
                    "more_body": False}
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunk = message.get("body") or b""
            if chunk:
                chunks.append((time.perf_counter() - t0, chunk))

    await server.app(scope, receive, send)
    return {"status": status, "chunks": chunks,
            "body": b"".join(c for _, c in chunks)}


def _parse_asgi(rtype: str, resp: dict) -> dict:
    """TTFT so de delta.content util (SSE) ou entrega completa
    confirmada (nao-stream); ausente = None, nunca inventado."""
    out = {"text": "", "calls": [], "status": resp["status"],
           "sse_done": False, "sse_chars": 0, "response_id": None,
           "input_tokens": 0, "output_tokens": 0,
           "first_useful_s": None}
    chunks = resp.get("chunks") or []
    if rtype == "chat_stream_sse":
        buf = b""
        def line(raw_line: bytes, at: float) -> None:
            text_line = raw_line.decode("utf-8", "replace").strip()
            if text_line == "data: [DONE]":
                out["sse_done"] = True
            elif text_line.startswith("data: {"):
                try:
                    obj = json.loads(text_line[6:])
                except ValueError:
                    return
                for choice in obj.get("choices") or []:
                    piece = (choice.get("delta") or {}).get("content") or ""
                    if piece:
                        out["text"] += piece
                        out["sse_chars"] += len(piece)
                        if out["first_useful_s"] is None:
                            out["first_useful_s"] = at
                usage = obj.get("usage") or {}
                if usage:
                    out["input_tokens"] = int(usage.get("prompt_tokens") or 0)
                    out["output_tokens"] = int(
                        usage.get("completion_tokens") or 0)
        for at, chunk in chunks:
            buf += chunk
            while b"\n" in buf:
                raw_line, buf = buf.split(b"\n", 1)
                line(raw_line, at)
        if buf.strip() and chunks:
            line(buf, chunks[-1][0])
        return out
    try:
        obj = json.loads(resp["body"] or b"{}")
    except ValueError:
        return out
    usage = obj.get("usage") or {}
    out["input_tokens"] = int(usage.get("input_tokens")
                              or usage.get("prompt_tokens") or 0)
    out["output_tokens"] = int(usage.get("output_tokens")
                               or usage.get("completion_tokens") or 0)
    if rtype.startswith("responses_"):
        out["response_id"] = obj.get("id")
        if isinstance(obj.get("output_text"), str):
            out["text"] = obj["output_text"]
        for item in obj.get("output") or []:
            for part in item.get("content") or []:
                if isinstance(part.get("text"), str):
                    out["text"] += part["text"]
    else:
        choices = obj.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            out["text"] = message.get("content") or ""
            out["calls"] = message.get("tool_calls") or []
    if (out["text"].strip() or out["calls"]) and chunks:
        out["first_useful_s"] = chunks[-1][0]
    return out


def _gateway_ok(rtype: str, out: dict, cancel_delta: int) -> bool:
    text = out.get("text") or ""
    if out.get("status") not in (None, 200):
        return False
    if rtype == "tool_required":
        calls = out.get("calls") or []
        return bool(calls) and calls[0].get("name") == "ping"
    if rtype in ("json_object", "json_schema"):
        try:
            obj = json.loads(text)
        except ValueError:
            return False
        return obj == {"ok": True, "n": 1}
    if rtype == "chat_stream_sse":
        return bool(out.get("sse_done") and out.get("sse_chars", 0) > 0
                    and text.strip())
    if rtype == "skill_selected":
        return "skill soak aplicada" in text
    if rtype == "compaction":
        return "PROXIMO PASSO NAO CONCLUIDO" in text
    if rtype in ("review", "wait_review"):
        try:
            verdict = json.loads(text).get("verdict")
        except (ValueError, AttributeError):
            return False
        return verdict == ("wait" if rtype == "wait_review" else "done")
    if rtype == "media_generated":
        return _MEDIA_URL in text
    if rtype.startswith("responses_"):
        return bool(out.get("response_id")
                    and "resposta responses simulada" in text)
    if rtype == "cancellation":
        return cancel_delta == 1 and "parcial" in text
    return bool(text.strip())


def _expected_counts(done: int) -> dict:
    counts = {name: 0 for name in GATEWAY_TYPES}
    for i in range(done):
        counts[GATEWAY_TYPES[i % len(GATEWAY_TYPES)]] += 1
    return counts


async def _run_gateway_scenario(server, pool, *, requests, seed,
                                virtual_duration_s, checkpoint_every,
                                pace, report_path, network_block):
    interval_s = virtual_duration_s / requests
    latencies: list[float] = []
    first_latencies: list[float] = []
    by_type = {name: {"latencies": [], "first": [], "first_missing": 0,
                      "ok": 0,
                      "errors": 0, "input_tokens": 0,
                      "output_tokens": 0}
               for name in GATEWAY_TYPES}
    totals = {"input_tokens": 0, "output_tokens": 0}
    error_kinds: dict[str, int] = {}
    checkpoints: list[dict] = []
    allocations: list[dict] = []
    ok_total = pace_waits = first_missing = 0
    last_call = previous_id = None
    resources_before = resources_after = None
    started = time.monotonic()
    tracing_started = not tracemalloc.is_tracing()
    if tracing_started:
        tracemalloc.start(10)
    initial = _runtime_sample()

    def resources() -> dict:
        sample = _runtime_sample()
        try:
            pool_stats = pool.stats()
            entries = pool_stats.get("entries")
            in_flight = pool_stats.get("in_flight")
        except Exception:
            entries = None
            in_flight = None
        return {
            "pool_entries": entries,
            "pool_in_flight": in_flight,
            "pending_invokes": len(
                server.state.get("pending_invokes") or {}),
            "conv_locks": len(server.state.get("conv_locks") or {}),
            "init_locks": len(pool._init_locks),
            "sessions": len(server.state.get("sessions") or {}),
            "bg_tasks": len(getattr(server, "_BG_TASKS", []) or []),
            "threads": sample["threads"],
            "asyncio_tasks": sample["asyncio_tasks"],
            "same_process_rss_mb": sample["generator_rss_mb"],
            "tracemalloc_current_mb": sample["tracemalloc_current_mb"],
            "tracemalloc_peak_mb": sample["tracemalloc_peak_mb"]}

    def build(status: str, done: int) -> dict:
        summary = {}
        for name, bucket in by_type.items():
            summary[name] = {
                "n": len(bucket["latencies"]), "ok": bucket["ok"],
                "errors": bucket["errors"],
                "latency": _latency_summary(bucket["latencies"]),
                "first_useful_latency": {
                    **_latency_summary(bucket["first"]),
                    "missing": bucket["first_missing"]},
                "tokens": {
                    "input_tokens": bucket["input_tokens"],
                    "output_tokens": bucket["output_tokens"],
                    "total_tokens": (bucket["input_tokens"]
                                     + bucket["output_tokens"]),
                    "estimated": True}}
        counters = _SimulatedMuseClient.counters()
        expected = _expected_counts(done)
        backend_calls = counters["chat_calls"] + counters["continue_calls"]
        retries = max(0, backend_calls - done)
        final_res = resources_after or resources()
        gate = {
            "complete": done == requests,
            "all_ok": ok_total == done and done > 0,
            "network_blocked_attempts_zero":
                network_block.blocked_attempts == 0,
            "categories_exact": all(
                summary[name]["n"] == expected[name]
                for name in GATEWAY_TYPES),
            "backend_calls_coherent": (
                counters["continue_calls"]
                == expected["tool_continuation"]
                and counters["chat_calls"]
                == done - expected["tool_continuation"] + retries),
            "markers_exclusive": (
                counters["marker_prompts"] == counters["chat_calls"]
                and counters["cross_marker_violations"] == 0
                and counters["session_slot_violations"] == 0
                and counters["single_marker_prompts"]
                + counters["multi_marker_prompts"]
                == counters["marker_prompts"]),  # multi = historico
                # do mesmo slot (ledger/previous); cruzado = violacao
            "first_useful_observed_except_cancellation": all(
                summary[name]["first_useful_latency"]["missing"] == 0
                for name in GATEWAY_TYPES if name != "cancellation"),
            "conversation_reuse_bounded": (
                counters["observed_slots"]
                == min(_GATEWAY_SLOTS,
                       -(-done // len(GATEWAY_TYPES)) if done else 0)
                and (resources_before or final_res)["sessions"]
                <= 3 * max(1, counters["observed_slots"])
                and (resources_before or final_res)["conv_locks"]
                <= 4 * max(1, counters["observed_slots"])
                and (resources_before or final_res)["init_locks"]
                <= 4 * max(1, counters["observed_slots"])
                and counters["session_opens"]
                <= 3 * max(1, counters["observed_slots"])
                + expected["compaction"] + expected["cancellation"]),
            "category_backend_evidence": (
                counters["skill_prompts"] == expected["skill_selected"]
                and counters["compaction_prompts"]
                == expected["compaction"]
                and counters["review_prompts"] == expected["review"]
                and counters["wait_prompts"]
                == expected["wait_review"]
                and counters["cancel_calls"]
                == expected["cancellation"]
                and counters["tool_result_calls"]
                == expected["tool_continuation"]
                and counters["media_input_calls"]
                == expected["media_input"]
                and counters["media_generated_calls"]
                == expected["media_generated"]
                and counters["previous_context_prompts"]
                >= expected["responses_previous"]),
            "usage_estimated_coherent": (
                totals["input_tokens"] == sum(
                    b["input_tokens"] for b in by_type.values())
                and totals["output_tokens"] == sum(
                    b["output_tokens"] for b in by_type.values())
                and all(b["input_tokens"] > 0
                        and b["output_tokens"] > 0
                        for b in by_type.values()
                        if b["latencies"])),
            "drained": bool(resources_after) and all(
                final_res[key] == 0 for key in (
                    "pool_entries", "pending_invokes", "conv_locks",
                    "init_locks")),
            "pool_limit_respected": bool(resources_before)
                and resources_before["pool_entries"] <= pool.max_conns,
        }
        gate["passed"] = all(gate.values())
        rss = [c["same_process_rss_mb"] for c in checkpoints
               if c["same_process_rss_mb"] is not None]
        rss.extend(value for value in (
            initial["generator_rss_mb"],
            (resources_before or {}).get("same_process_rss_mb"),
            final_res["same_process_rss_mb"])
            if value is not None)
        return {
            "meta": {
                "mode": "offline_gateway", "status": status,
                "traffic": False,
                "network": "external_network_best_effort_blocked",
                "network_blocked_attempts":
                    network_block.blocked_attempts,
                "pace": pace, "parallelism": 1,
                "gateway_exercised": True, "simulated_client": True,
                "transport": "asgi_direct_for_sse_compaction_review_"
                             "responses; direct_round_otherwise",
                "process_model": "in_process_gateway_and_generator",
                "pool_max_conns": pool.max_conns,
                "server_process": False, "server_rss_mb": None,
                "rss_note": "RSS do mesmo processo (gateway+generator); "
                            "alocacoes tracemalloc sao separadas por "
                            "site e nao sao RSS",
                "state_isolation": "temporary_directory",
                "limitations": [
                    "media_generated_bytes_are_declared_by_simulated_"
                    "presentation_not_downloaded",
                    "cancellation_via_direct_round_disconnect_not_"
                    "tcp_socket",
                    "first_useful_gate_exempts_cancellation",
                    "skill_system_and_compaction_use_bounded_variant_"
                    "sessions_per_slot"],
                "total_requests": done},
            "aggregate": {
                "seed": seed, "requests_planned": requests,
                "requests_done": done, "ok": ok_total,
                "errors": done - ok_total, "error_kinds": error_kinds,
                "virtual_duration_s": round(done * interval_s, 3),
                "virtual_interval_s": round(interval_s, 6),
                "latency": _latency_summary(latencies),
                "first_useful_latency": {
                    **_latency_summary(first_latencies),
                    "missing": first_missing},
                "conversations": {
                    "slots_planned": _GATEWAY_SLOTS,
                    "slots_observed": counters["observed_slots"],
                    "sessions_observed": counters["observed_sessions"],
                    "session_opens": counters["session_opens"],
                    "cross_marker_violations":
                        counters["cross_marker_violations"]},
                "cancellations": counters["cancel_calls"],
                "retries": retries,
                "waits": counters["wait_prompts"] + pace_waits,
                "wait_verdicts": counters["wait_prompts"],
                "pace_waits": pace_waits,
                "media": {
                    "input_calls": counters["media_input_calls"],
                    "input_items": counters["media_input_items"],
                    "input_bytes": counters["media_input_bytes"],
                    "generated_calls":
                        counters["media_generated_calls"],
                    "generated_declared_bytes":
                        counters["media_generated_declared_bytes"]},
                "tokens": {**totals,
                           "total_tokens": (totals["input_tokens"]
                                            + totals["output_tokens"]),
                           "estimated": True},
                "summary_by_type": summary,
                "simulated_client": counters,
                "gate": gate},
            "runtime": {
                "real_elapsed_s": round(time.monotonic() - started, 3),
                "same_process_rss_initial_mb":
                    initial["generator_rss_mb"],
                "same_process_rss_final_mb":
                    final_res["same_process_rss_mb"],
                "same_process_rss_max_mb": max(rss) if rss else None,
                "tracemalloc_current_mb":
                    final_res["tracemalloc_current_mb"],
                "tracemalloc_peak_mb": final_res["tracemalloc_peak_mb"],
                "threads": final_res["threads"],
                "asyncio_tasks": final_res["asyncio_tasks"],
                "pool_entries": final_res["pool_entries"],
                "conv_locks": final_res["conv_locks"],
                "init_locks": final_res["init_locks"],
                "sessions": final_res["sessions"],
                "pending_invokes": final_res["pending_invokes"],
                "bg_tasks": final_res["bg_tasks"],
                "cache_disk_bytes": sum(
                    p.stat().st_size for p in
                    Path(os.environ["MUSE_STATE_DIR"]).rglob("*.bin")
                    if p.is_file()),
                "resources_before_drain": resources_before,
                "resources_after_drain": resources_after,
                "allocation_snapshots": allocations},
            "checkpoints": checkpoints}

    try:
        for i in range(requests):
            if pace == "real" and i:
                wait = started + i * interval_s - time.monotonic()
                if wait > 0:
                    pace_waits += 1
                    await asyncio.sleep(wait)
            rtype = GATEWAY_TYPES[i % len(GATEWAY_TYPES)]
            slot = (i // len(GATEWAY_TYPES)) % _GATEWAY_SLOTS
            marker = f"SOAKMARK-{seed}-{slot}-{i}"
            first = (f"SOAKCONV-{seed}-{slot} conversa longa "
                     "estavel do soak.")
            transport, proto, body = _gateway_body(
                rtype, marker, f"soak-{seed}-{slot}", first,
                last_call, previous_id)
            cancel_before = _SimulatedMuseClient.cancel_calls
            out = {"text": "", "calls": [], "status": None,
                   "input_tokens": 0, "output_tokens": 0}
            first_useful = None
            error_kind = None
            t0 = time.perf_counter()
            try:
                if transport == "asgi":
                    resp = await _asgi_call(server, proto, body, t0)
                    out = _parse_asgi(rtype, resp)
                    first_useful = out.get("first_useful_s")
                else:
                    result: dict = {}
                    request = _GatewayRequestFake()
                    async for kind, val in server._run_chat_round_impl(
                            request, body, proto, result):
                        if kind == "text" and val:
                            if first_useful is None:
                                first_useful = time.perf_counter() - t0
                            if rtype == "cancellation":
                                request.disconnected = True
                    if rtype == "cancellation":
                        for _ in range(50):
                            if (_SimulatedMuseClient.cancel_calls
                                    > cancel_before):
                                break
                            await asyncio.sleep(0.01)
                    out["text"] = result.get("text") or ""
                    out["calls"] = result.get("calls") or []
                    out["input_tokens"] = int(
                        result.get("input_tokens") or 0)
                    try:
                        out["output_tokens"] = int(
                            server._output_usage_estimate(
                                out["text"], out["calls"]))
                    except Exception:
                        out["output_tokens"] = estimate_tokens(out["text"])
                    if first_useful is None and out["calls"]:
                        first_useful = time.perf_counter() - t0
            except Exception as exc:
                error_kind = type(exc).__name__
            latency = round(time.perf_counter() - t0, 6)
            latencies.append(latency)
            bucket = by_type[rtype]
            bucket["latencies"].append(latency)
            if first_useful is None:
                first_missing += 1
                bucket["first_missing"] += 1
            else:
                first_useful = round(min(first_useful, latency), 6)
                first_latencies.append(first_useful)
                bucket["first"].append(first_useful)
            if out.get("calls"):
                last_call = out["calls"][0]
            if rtype == "responses_create" and out.get("response_id"):
                previous_id = out["response_id"]
            in_tokens = int(out.get("input_tokens") or 0)
            out_tokens = int(out.get("output_tokens") or 0)
            if in_tokens <= 0:
                in_tokens = estimate_tokens(json.dumps(body))
            if out_tokens <= 0:
                out_tokens = estimate_tokens(out.get("text") or "") or 1
            bucket["input_tokens"] += in_tokens
            bucket["output_tokens"] += out_tokens
            totals["input_tokens"] += in_tokens
            totals["output_tokens"] += out_tokens
            cancel_delta = (_SimulatedMuseClient.cancel_calls
                            - cancel_before)
            if error_kind is None and _gateway_ok(rtype, out, cancel_delta):
                bucket["ok"] += 1
                ok_total += 1
            else:
                bucket["errors"] += 1
                kind = error_kind or "validation_failed"
                error_kinds[kind] = error_kinds.get(kind, 0) + 1
            done = i + 1
            if done in (50, 1000):
                allocations.append(_allocation_snapshot(
                    f"checkpoint_{done}", done))
            if done % checkpoint_every == 0 or done == requests:
                res = resources()
                checkpoints.append({
                    "requests_done": done, "requests_planned": requests,
                    "ok": ok_total, "errors": done - ok_total,
                    "virtual_elapsed_s": round(done * interval_s, 3),
                    "real_elapsed_s": round(
                        time.monotonic() - started, 3),
                    "latency": _latency_summary(latencies),
                    "first_useful_latency": {
                        **_latency_summary(first_latencies),
                        "missing": first_missing},
                    "tokens": {**totals,
                               "total_tokens": (totals["input_tokens"]
                                                + totals["output_tokens"]),
                               "estimated": True},
                    "server_rss_mb": None,
                    "same_process_rss_mb": res["same_process_rss_mb"],
                    "tracemalloc_current_mb":
                        res["tracemalloc_current_mb"],
                    "tracemalloc_peak_mb": res["tracemalloc_peak_mb"],
                    "threads": res["threads"],
                    "asyncio_tasks": res["asyncio_tasks"],
                    "pool_entries": res["pool_entries"],
                    "pending_invokes": res["pending_invokes"],
                    "conv_locks": res["conv_locks"],
                    "init_locks": res["init_locks"]})
                if report_path is not None and done != requests:
                    _write_json_atomic(Path(report_path),
                                       build("running", done))
        if pace == "real":
            remaining = virtual_duration_s - (time.monotonic() - started)
            if remaining > 0:
                pace_waits += 1
                await asyncio.sleep(remaining)
        for _ in range(10):
            await asyncio.sleep(0)
        resources_before = resources()
        allocations.append(_allocation_snapshot("before_drain", requests))
        await pool.close_all()
        await pool._close_idle()
        for _ in range(10):
            await asyncio.sleep(0)
        resources_after = resources()
        allocations.append(_allocation_snapshot("after_drain", requests))
        final_report = build("completed", requests)
        if report_path is not None:
            _write_json_atomic(Path(report_path), final_report)
        return final_report
    finally:
        if tracing_started:
            tracemalloc.stop()
        await pool.close_all()


def run_offline_gateway(*, requests: int = OFFLINE_DEFAULT_REQUESTS,
                        seed: int = 1234,
                        virtual_duration_s: float =
                        OFFLINE_DEFAULT_VIRTUAL_S,
                        checkpoint_every: int = 100,
                        pace: str = "virtual",
                        report_path: Path | None = None) -> dict:
    """Gateway simulado isolado; restaura globals mesmo em excecao."""
    if (isinstance(requests, bool) or not isinstance(requests, int)
            or not 1 <= requests <= OFFLINE_MAX_REQUESTS):
        raise ValueError("requests fora do intervalo suportado")
    if (isinstance(checkpoint_every, bool)
            or not isinstance(checkpoint_every, int)
            or checkpoint_every < 1):
        raise ValueError("checkpoint_every deve ser inteiro >= 1")
    if not _finite_positive(virtual_duration_s):
        raise ValueError("virtual_duration_s deve ser finito e > 0")
    if pace not in ("virtual", "real"):
        raise ValueError("pace deve ser 'virtual' ou 'real'")
    repo = Path(__file__).resolve().parent.parent
    env_keys = ("MUSE_STATE_DIR", "MUSE_TURNS_JOURNAL",
                "MUSE_RESPONSES_DB", "MUSE_PREWARM", "MUSE_WATCHDOG_S",
                "MUSE_KEEPALIVE_S", "MUSE_RATE_LIMIT_RPM",
                "MUSE_SSE_KEEPALIVE_S")
    saved_env = {k: os.environ.get(k) for k in env_keys}
    saved_sys_path = list(sys.path)
    _SimulatedMuseClient.reset_counters()
    server = None
    bridge = None
    saved = {}
    try:
        with tempfile.TemporaryDirectory(
                prefix="muse-soak-gateway-") as tmp:
            os.environ.update({
                "MUSE_STATE_DIR": tmp, "MUSE_TURNS_JOURNAL": "0",
                "MUSE_RESPONSES_DB": str(Path(tmp) / "responses.db"),
                "MUSE_PREWARM": "0", "MUSE_WATCHDOG_S": "0",
                "MUSE_KEEPALIVE_S": "0", "MUSE_RATE_LIMIT_RPM": "0",
                "MUSE_SSE_KEEPALIVE_S": "0"})
            if str(repo) not in sys.path:
                sys.path.insert(0, str(repo))
            server = sys.modules.get("server")
            if server is None:
                import server as _server
                server = _server
            try:
                import muse.responses_bridge as _bridge
                bridge = _bridge
            except Exception:
                bridge = None
            state_paths = ("API_KEY_FILE", "TASK_STATE_FILE",
                           "SESSIONS_FILE", "NODES_FILE",
                           "LEGACY_NODE_FILE", "MEDIA_MAP_FILE")
            saved = {
                "client": server.MuseClient,
                "node_ids": getattr(server, "_load_node_ids", None),
                "node_ids_present": hasattr(server, "_load_node_ids"),
                "state": dict(server.state),
                "paths": {n: getattr(server, n) for n in state_paths},
                "rescue": dict(getattr(server, "_RESCUE", {}) or {}),
                "store": getattr(bridge, "_STORE", None) if bridge else None,
            }
            for name, original in saved["paths"].items():
                setattr(server, name, Path(tmp) / original.name)
            server.MuseClient = _SimulatedMuseClient
            server._load_node_ids = lambda n: [f"node-{i}"
                                               for i in range(n)]
            if bridge is not None:
                bridge._STORE = None  # store temporario via env acima
            # Mesmo limite default de producao, sem manter 18 entries
            # residentes artificialmente durante o ciclo sequencial.
            pool = server.ConnPool(
                str(Path(tmp) / "dummy-cookies.txt"), max_conns=6)
            server.state.update({
                "api_key": "k-soak-offline-local", "port": 0,
                "session": "auto",
                "cookies_file": str(Path(tmp) / "dummy-cookies.txt"),
                "sessions": {}, "pending_invokes": {},
                "command_names": {}, "conv_locks": {}, "pool": pool,
                "metrics_history": None, "media_map": {},
                "media_persist": False, "rate_limit_buckets": {}})
            try:
                with _ExternalNetworkBlock() as network_block:
                    return asyncio.run(_run_gateway_scenario(
                        server, pool, requests=requests, seed=seed,
                        virtual_duration_s=virtual_duration_s,
                        checkpoint_every=checkpoint_every, pace=pace,
                        report_path=report_path,
                        network_block=network_block))
            finally:
                # Fecha o SQLite temporario ANTES do TemporaryDirectory
                # sair (Windows nao apaga arquivo aberto).
                if bridge is not None:
                    new_store = getattr(bridge, "_STORE", None)
                    if (new_store is not None
                            and new_store is not saved["store"]):
                        try:
                            new_store.close()
                        except Exception:
                            pass
                    bridge._STORE = saved["store"]
    finally:
        if bridge is not None and saved:
            new_store = getattr(bridge, "_STORE", None)
            if new_store is not None and new_store is not saved["store"]:
                close = getattr(new_store, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass
            bridge._STORE = saved["store"]
        if server is not None and saved:
            server.MuseClient = saved["client"]
            for name, original in saved["paths"].items():
                setattr(server, name, original)
            if saved["node_ids_present"]:
                server._load_node_ids = saved["node_ids"]
            elif hasattr(server, "_load_node_ids"):
                delattr(server, "_load_node_ids")
            if hasattr(server, "_RESCUE") and isinstance(
                    server._RESCUE, dict):
                server._RESCUE.clear()
                server._RESCUE.update(saved["rescue"])
            server.state.clear()
            server.state.update(saved["state"])
        sys.path[:] = saved_sys_path
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def default_report_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "Temp" / "opencode" / "soak_report.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Opt-in stability soak test for muse-gateway.")
    parser.add_argument("--run", action="store_true",
                        help="actually run against the deployed gateway "
                             "(real mode is disabled by default and "
                             "requires explicit caps, no defaults)")
    parser.add_argument("--offline", action="store_true",
                        help="synthetic numeric generator only: does "
                             "NOT exercise the Gateway")
    parser.add_argument("--offline-gateway", action="store_true",
                        help="exercise the Gateway in-process with a "
                             "simulated MuseClient, external network "
                             "blocked, state isolated in tmp")
    parser.add_argument("--preview", action="store_true",
                        help="print the plan (destination, parallelism, "
                             "max requests, stop triggers), no traffic, "
                             "no credentials loaded")
    parser.add_argument("--base-url", default=None,
                        help="real loopback destination (explicit "
                             "required for --run; preview default "
                             "http://127.0.0.1:18081)")
    parser.add_argument("--chats", type=int, default=None,
                        help="real chat requests, multiple of 8 "
                             "(explicit required for --run)")
    parser.add_argument("--interval", type=float, default=None,
                        help="min seconds between chat starts "
                             "(explicit required for --run; preview "
                             "default 4.5)")
    parser.add_argument("--duration-minutes", type=float, default=None,
                        help="explicit duration cap for --run / "
                             "virtual duration for offline modes "
                             "(e.g. 30)")
    parser.add_argument("--max-calls", type=int, default=None,
                        help="explicit hard cap on real HTTP calls "
                             "including retries (required for --run)")
    parser.add_argument("--budget-tokens", "--max-budget-tokens",
                        type=int, default=None, dest="budget_tokens",
                        help="explicit estimated-token budget "
                             "(required for --run)")
    parser.add_argument("--requests", type=int,
                        default=OFFLINE_DEFAULT_REQUESTS,
                        help="offline/offline-gateway requests "
                             "(default 1000)")
    parser.add_argument("--seed", type=int, default=1234,
                        help="offline deterministic seed")
    parser.add_argument("--virtual-duration-s", type=float, default=None,
                        help="offline virtual duration seconds "
                             "(default 1800, or --duration-minutes x 60)")
    parser.add_argument("--checkpoint-every", type=int, default=100,
                        help="offline checkpoint every N requests")
    parser.add_argument("--pace", choices=("virtual", "real"),
                        default="virtual",
                        help="offline pacing: virtual clock (default) "
                             "or real waits")
    parser.add_argument("--report", default=None,
                        help="local report JSON path (explicit "
                             "required for --run)")
    args = parser.parse_args(argv)
    base_url = (args.base_url or DEFAULT_BASE_URL).rstrip("/")
    interval_s = args.interval if args.interval is not None else 4.5
    virtual_duration_s = args.virtual_duration_s
    if virtual_duration_s is None:
        virtual_duration_s = (args.duration_minutes * 60
                              if args.duration_minutes is not None
                              else OFFLINE_DEFAULT_VIRTUAL_S)
    chats, chats_error = resolve_real_chats(
        args.chats, interval_s, args.duration_minutes)
    offline_error = None
    if (isinstance(args.requests, bool)
            or not 1 <= args.requests <= OFFLINE_MAX_REQUESTS):
        offline_error = "--requests out of supported range"
    elif args.checkpoint_every < 1:
        offline_error = "--checkpoint-every must be >= 1"
    elif not _finite_positive(virtual_duration_s):
        offline_error = "virtual duration must be finite and > 0"
    caps_error = None
    if args.max_calls is not None and args.max_calls < 1:
        caps_error = "--max-calls must be >= 1"
    elif args.budget_tokens is not None and args.budget_tokens < 1:
        caps_error = "--budget-tokens must be >= 1"
    explicit_missing = [
        name for name, value in (
            ("--base-url", args.base_url), ("--chats", args.chats),
            ("--interval", args.interval),
            ("--max-calls", args.max_calls),
            ("--duration-minutes", args.duration_minutes),
            ("--budget-tokens", args.budget_tokens),
            ("--report", args.report)) if value is None]
    modes = sum(bool(x) for x in (args.run, args.offline,
                                  args.offline_gateway))
    if args.offline and args.offline_gateway:
        print(json.dumps({"error": "--offline and --offline-gateway "
                                   "are exclusive"}))
        return 2
    # --preview nao mistura modos: --preview --run e a previa do real;
    # somar --offline/--offline-gateway tornaria o plano ambiguo.
    if modes > 1:
        print(json.dumps({"error": "--run, --offline and "
                                   "--offline-gateway are exclusive"}))
        return 2
    if args.preview:
        offline_mode = args.offline or args.offline_gateway
        error = offline_error if offline_mode else (
            chats_error or caps_error)
        if not offline_mode and not _is_loopback_base(base_url):
            error = "--base-url must be a loopback URL"
        if (not error and not offline_mode
                and args.max_calls is not None and chats is not None
                and args.max_calls < chats + REAL_EXTRA_REQUESTS):
            # Mesma regra do --run: previa nao aprova plano inviavel.
            error = "--max-calls below planned requests"
        if error:
            print(json.dumps({"error": error}))
            return 2
        print(json.dumps(preview_plan(
            offline=args.offline, offline_gateway=args.offline_gateway,
            base_url=base_url, chats=chats, interval_s=interval_s,
            requests=args.requests,
            virtual_duration_s=virtual_duration_s,
            checkpoint_every=args.checkpoint_every, pace=args.pace,
            report_path=(args.report if offline_mode else
                         args.report or str(default_report_path())),
            max_calls=args.max_calls,
            duration_minutes=args.duration_minutes,
            budget_tokens=args.budget_tokens,
            explicit_missing=explicit_missing)))
        return 0
    if args.offline:
        if offline_error:
            print(json.dumps({"error": offline_error}))
            return 2
        report_path = Path(args.report) if args.report else None
        report = run_offline(
            requests=args.requests, seed=args.seed,
            virtual_duration_s=virtual_duration_s,
            checkpoint_every=args.checkpoint_every, pace=args.pace,
            report_path=report_path)
        det = report["deterministic"]
        print(json.dumps({
            "mode": "offline", "traffic": False,
            "report": str(report_path) if report_path else None,
            "total_requests": det["requests_done"],
            "errors": det["errors"],
            "virtual_duration_s": det["virtual_duration_s"],
            "real_elapsed_s": report["runtime"]["real_elapsed_s"],
            "checkpoints": len(report["checkpoints"]),
            "p50_s": det["latency"]["p50_s"],
            "p95_s": det["latency"]["p95_s"],
            "p99_s": det["latency"]["p99_s"],
            "tokens_estimated": det["tokens"]["total_tokens"],
            "generator_rss_mb":
                report["runtime"]["generator_rss_final_mb"],
            "server_rss_mb": None}), flush=True)
        return 0 if det["errors"] == 0 else 1
    if args.offline_gateway:
        if offline_error:
            print(json.dumps({"error": offline_error}))
            return 2
        report_path = Path(args.report) if args.report else None
        try:
            report = run_offline_gateway(
                requests=args.requests, seed=args.seed,
                virtual_duration_s=virtual_duration_s,
                checkpoint_every=args.checkpoint_every, pace=args.pace,
                report_path=report_path)
        except Exception as exc:
            print(json.dumps({"mode": "offline_gateway",
                              "error": type(exc).__name__}), flush=True)
            return 1
        agg = report["aggregate"]
        print(json.dumps({
            "mode": "offline_gateway", "traffic": False,
            "network": "external_network_best_effort_blocked",
            "gateway_exercised": True, "simulated_client": True,
            "simulated_chat_calls":
                agg["simulated_client"]["chat_calls"],
            "simulated_continue_calls":
                agg["simulated_client"]["continue_calls"],
            "report": str(report_path) if report_path else None,
            "total_requests": agg["requests_done"],
            "ok": agg["ok"], "errors": agg["errors"],
            "virtual_duration_s": agg["virtual_duration_s"],
            "real_elapsed_s": report["runtime"]["real_elapsed_s"],
            "checkpoints": len(report["checkpoints"]),
            "p50_s": agg["latency"]["p50_s"],
            "p95_s": agg["latency"]["p95_s"],
            "p99_s": agg["latency"]["p99_s"],
            "tokens_estimated": agg["tokens"]["total_tokens"],
            "process_model": "in_process_gateway_and_generator",
            "same_process_rss_mb":
                report["runtime"]["same_process_rss_final_mb"],
            "server_rss_mb": None,
            "network_blocked_attempts": report["meta"]["network_blocked_attempts"],
            "gate_passed": agg["gate"]["passed"],
            "first_useful_p95_s": agg["first_useful_latency"]["p95_s"],
            "cancellations": agg["cancellations"], "retries": agg["retries"],
            "waits": agg["waits"]}), flush=True)
        return 0 if agg["errors"] == 0 and agg["gate"]["passed"] else 1
    if not args.run:
        print(json.dumps({"case": "skipped",
                          "reason": "real mode opt-in, disabled by default: "
                                    "pass explicit --run caps, --offline, "
                                    "--offline-gateway or --preview"}))
        return 0
    if not _is_loopback_base(base_url):
        print(json.dumps({"error": "--base-url must be a loopback URL"}))
        return 2
    if chats_error or caps_error or explicit_missing:
        print(json.dumps({"error": chats_error or caps_error or
                           ("explicit parameters required: " +
                            ", ".join(explicit_missing))}))
        return 2
    if args.max_calls < chats + REAL_EXTRA_REQUESTS:
        print(json.dumps({"error": "--max-calls below planned requests"}))
        return 2
    def _load_key() -> str:
        env_key = (os.environ.get("MUSE_API_KEY") or "").strip()
        if env_key:
            return env_key
        raise ValueError("explicit MUSE_API_KEY required")

    try:
        api_key = _load_key()
    except ValueError:
        print(json.dumps({"error": "explicit MUSE_API_KEY required"}))
        return 2
    report = Soak(
        base_url, api_key, chats, args.interval,
        max_calls=args.max_calls,
        max_duration_s=args.duration_minutes * 60,
        budget_tokens=args.budget_tokens).run()
    report_path = Path(args.report)
    _write_json_atomic(report_path, report)
    print(json.dumps({
        "report": str(report_path),
        "duration_s": report["meta"]["duration_s"],
        "total_requests": report["meta"]["total_requests"],
        "calls_used": report["meta"]["calls_used"],
        "max_calls": report["meta"]["max_calls"],
        "tokens_used_estimated":
            report["meta"]["tokens_used_estimated"],
        "budget_tokens": report["meta"]["budget_tokens"],
        "parallelism": report["meta"]["parallelism"],
        "stop_reason": report["meta"]["stop_reason"],
        "errors": len(report["errors"]),
        "anomalies": len(report["anomalies"]),
        "rss_delta_mb": report["process"]["rss_delta_mb"],
    }), flush=True)
    return 1 if report["errors"] or report["meta"]["stop_reason"] \
        not in (None, "completed", "planned_requests_completed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
