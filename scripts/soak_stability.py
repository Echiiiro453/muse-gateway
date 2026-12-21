"""Soak test de estabilidade contra o gateway DEPLOYADO (opt-in).

Usa o backend real com trafego modesto: por padrao 120 requests de chat
(1 a cada ~4,5s, start-to-start), sem anexos e sem geracao de imagem.
Sem ``--run`` o script nao faz rede e sai com codigo 0.

    python scripts/soak_stability.py --run

Fases: (a) baseline healthz/metrics 10x; (b) carga mista em ciclos de 8
(chat nao-stream, chat stream, json_object, json_schema, tool_choice=
required, previous_response_id em 3 turns); (c) bordas sem backend
(response_format bogus -> 400, chave invalida -> 401; rate limit so e
medido via /metrics, nunca forcado); (d) pos-carga healthz/metrics 10x.

A cada 10 chats captura RSS/threads do processo do gateway (PID pelo
listener da porta via Get-NetTCPConnection; psutil nao e requisito).
Relatorio JSON em %LOCALAPPDATA%\\Temp\\opencode\\soak_report.json
(override com --report). A chave vem de MUSE_API_KEY ou, se ausente, de
gateway-api-key.txt na raiz do repo ou em MUSE_STATE_DIR; nunca e impressa
nem gravada no relatorio.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:18081"
TIMEOUT_S = 120.0
CYCLE = 8  # requests de chat por ciclo da carga mista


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


_OPENER = urllib.request.build_opener(_NoRedirect)


def _is_conn_refused(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ConnectionRefusedError):
        return True
    return getattr(reason, "errno", None) in (111, 10061)


def http_request(base_url: str, api_key: str, path: str,
                 body: dict | None = None, stream: bool = False) -> dict:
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
            if _is_conn_refused(exc) and attempts <= 3:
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
        if ttft_s is None:
            ttft_s = time.monotonic() - started
        chunks += 1
        try:
            payload = json.loads(data)
            delta = payload["choices"][0].get("delta") or {}
            content = delta.get("content")
            if isinstance(content, str):
                chars += len(content)
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    return {"sse_chunks": chunks, "sse_chars": chars,
            "sse_done": done, "ttft_s": ttft_s}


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
              "is_server": None, "error": None}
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
                 interval_s: float):
        self.base_url = base_url
        self.api_key = api_key
        self.chats = chats
        self.interval_s = interval_s
        self.port = urllib.parse.urlparse(base_url).port or 18081
        self.run_id = uuid.uuid4().hex[:8]
        self.records: list[dict] = []
        self.samples: list[dict] = []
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
        return rec

    def health_metrics_round(self, phase: str, rounds: int = 10):
        last_metrics = None
        for _ in range(rounds):
            res = http_request(self.base_url, self.api_key, "/healthz")
            self.record(phase, "healthz", res)
            res = http_request(self.base_url, self.api_key, "/metrics?tail=1")
            self.record(phase, "metrics", res)
            if isinstance(res["payload"], dict):
                last_metrics = res["payload"]
        return last_metrics

    def chat(self, rtype: str, body: dict, validate, stream: bool = False,
             path: str = "/v1/chat/completions") -> dict:
        res = http_request(self.base_url, self.api_key, path, body,
                           stream=stream)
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
                    rec["chain_turn"] = turn
                    payload = res["payload"]
                    prev_id = payload.get("id") if isinstance(payload, dict) \
                        else None
                if chat_seq % 10 == 0:
                    sample = sample_process(self.port,
                                            f"after_chat_{chat_seq}")
                    self.samples.append(sample)
                    errors = sum(1 for r in self.records if not r["ok"])
                    print(json.dumps({
                        "progress_chats": chat_seq, "errors": errors,
                        "rss_mb": sample["rss_mb"],
                        "threads": sample["threads"]}), flush=True)

    def run_edges(self) -> None:
        # Bordas sem backend pesado; rate limit apenas medido no /metrics.
        res = http_request(self.base_url, self.api_key,
                           "/v1/chat/completions", {
                               "model": "muse", "stream": False,
                               "response_format": {"type": "bogus"},
                               "messages": [{"role": "user",
                                             "content": "hi"}]})
        self.record("edges", "edge_bogus_response_format", res, expected=400)
        res = http_request(self.base_url, "invalid-soak-key",
                           "/v1/chat/completions", {
                               "model": "muse", "stream": False,
                               "messages": [{"role": "user",
                                             "content": "hi"}]})
        self.record("edges", "edge_invalid_key", res, expected=401)

    def run(self) -> dict:
        started_at = _now_iso()
        started = time.monotonic()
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
        client_usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
        for rec in self.records:
            if rec["phase"] == "load" and rec["usage"]:
                client_usage["input_tokens"] += rec["usage"]["input_tokens"]
                client_usage["output_tokens"] += \
                    rec["usage"]["output_tokens"]
                client_usage["requests"] += 1
        anomalies = self.anomalies(process, consumption)
        return {
            "meta": {
                "started_at": started_at, "finished_at": _now_iso(),
                "duration_s": round(duration_s, 1),
                "base_url": self.base_url, "chats_planned": self.chats,
                "interval_s": self.interval_s, "run_id": self.run_id,
                "total_requests": len(self.records),
            },
            "summary_by_type": summary,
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


def default_report_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "Temp" / "opencode" / "soak_report.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Opt-in stability soak test for muse-gateway.")
    parser.add_argument("--run", action="store_true",
                        help="actually run against the deployed gateway")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--chats", type=int, default=120,
                        help="chat requests, multiple of 8 (default 120)")
    parser.add_argument("--interval", type=float, default=4.5,
                        help="min seconds between chat starts (default 4.5)")
    parser.add_argument("--report", default=None,
                        help="report JSON path (default: "
                             "%%LOCALAPPDATA%%\\Temp\\opencode\\"
                             "soak_report.json)")
    args = parser.parse_args(argv)
    if not args.run:
        print(json.dumps({"case": "skipped",
                          "reason": "opt-in required: pass --run"}))
        return 0
    base_url = args.base_url.rstrip("/")
    if not _is_loopback_base(base_url):
        print(json.dumps({"error": "--base-url must be a loopback URL"}))
        return 2
    if args.chats < CYCLE or args.chats % CYCLE != 0:
        print(json.dumps({"error": "--chats must be a multiple of 8"}))
        return 2
    def _load_key() -> str:
        env_key = (os.environ.get("MUSE_API_KEY") or "").strip()
        if env_key:
            return env_key
        state_dir = (os.environ.get("MUSE_STATE_DIR") or "").strip()
        base = Path(state_dir) if state_dir else Path(__file__).resolve().parent.parent
        return (base / "gateway-api-key.txt").read_text(encoding="utf-8").strip()

    try:
        api_key = _load_key()
    except OSError:
        print(json.dumps({"error": "gateway-api-key.txt not readable"}))
        return 2
    if not api_key:
        print(json.dumps({"error": "gateway-api-key.txt is empty"}))
        return 2
    report = Soak(base_url, api_key, args.chats, args.interval).run()
    report_path = Path(args.report) if args.report else default_report_path()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=True),
                           encoding="utf-8")
    print(json.dumps({
        "report": str(report_path),
        "duration_s": report["meta"]["duration_s"],
        "total_requests": report["meta"]["total_requests"],
        "errors": len(report["errors"]),
        "anomalies": len(report["anomalies"]),
        "rss_delta_mb": report["process"]["rss_delta_mb"],
    }), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
