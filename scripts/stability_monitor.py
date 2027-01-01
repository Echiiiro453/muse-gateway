"""Monitor de estabilidade do muse-gateway (opt-in via automacao).

Rodado a cada 6h pela automacao: healthz + metrics + RSS/threads do
processo + 1 chat json_object minucso. Anexa uma linha JSON em
stability_monitor.log e imprime MONITOR {...} na saida. Sempre exit 0 —
a automacao decide alerta pelo conteudo.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from urllib.parse import urlparse
if __package__:
    from .local_http import local_opener, require_local
else:
    from local_http import local_opener, require_local

_OPENER = local_opener()

# P13: overrides de teste (defaults identicos ao contrato de producao —
# a automacao nao define estas variaveis e segue usando 18081/key real).
BASE = os.environ.get("MUSE_MONITOR_BASE",
                      "http://127.0.0.1:18081").rstrip("/")
MON_PORT = urlparse(BASE).port or (443 if BASE.startswith("https") else 80)
# Caminho do deploy local onde o monitor e executado pela automacao.
KEY_PATH = (os.environ.get("MUSE_MONITOR_KEY_PATH")
            or r"C:\Users\andrey\Documents\Projeto Padrão\muse-gateway\gateway-api-key.txt")
LOG = os.path.join(os.environ.get("LOCALAPPDATA", "."), "Temp", "opencode",
                   "stability_monitor.log")

out = {"ts": datetime.now(timezone.utc).isoformat(), "ok": True, "checks": {}}
try:
    with open(KEY_PATH, encoding="utf-8") as f:
        KEY = f.read().strip()
    if not KEY:
        raise ValueError("empty key file")
except Exception as e:
    KEY = ""
    out["ok"] = False
    out["checks"]["key"] = {"err": str(e)[:200]}


def get(path):
    req = urllib.request.Request(require_local(BASE + path),
                                 headers={"Authorization": "Bearer " + KEY})
    with _OPENER.open(req, timeout=15) as r:
        return json.loads(r.read().decode())


# 1) healthz
try:
    h = get("/healthz")
    out["checks"]["healthz"] = {"ok": bool(h.get("ok")),
                                "version": h.get("version")}
    if not h.get("ok"):
        out["ok"] = False
except Exception as e:
    out["ok"] = False
    out["checks"]["healthz"] = {"err": str(e)[:200]}

# 2) metrics
try:
    m = get("/metrics")
    rl = m.get("rate_limit", {})
    cons = m.get("consumption", {})
    tot = cons.get("total") or {}
    out["checks"]["metrics"] = {
        "rpm": rl.get("rpm"),
        "rejected_total": rl.get("rejected_total"),
        "active_keys": rl.get("active_keys"),
        "requests": tot.get("requests"),
        "input_tokens": tot.get("input_tokens"),
        "output_tokens": tot.get("output_tokens"),
    }
except Exception as e:
    out["ok"] = False
    out["checks"]["metrics"] = {"err": str(e)[:200]}

# 3) processo do gateway (RSS, threads, handles, uptime) — pelo PID que
# ESCUTA a 18081 (autoritativo; CommandLine pode casar processo errado)
try:
    ps = (
        f"$p = (Get-NetTCPConnection -LocalPort {MON_PORT} -State Listen | "
        "Select-Object -First 1).OwningProcess\n"
        "if (-not $p) { Write-Output 'NOPROC' } else {\n"
        "  $p1 = Get-Process -Id $p\n"
        "  Write-Output ('PROC ' + [math]::Round($p1.WorkingSet64/1MB,1) + ' ' + "
        "$p1.Threads.Count + ' ' + $p1.HandleCount + ' ' + "
        "$p1.StartTime.ToUniversalTime().ToString('o'))\n"
        "}"
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-Command", ps],
        capture_output=True, text=True, timeout=30)
    line = (r.stdout or "").strip().splitlines()
    line = line[-1].strip() if line else ""
    if line.startswith("PROC "):
        parts = line.split()
        out["checks"]["proc"] = {"rss_mb": float(parts[1]),
                                 "threads": int(parts[2]),
                                 "handles": int(parts[3]),
                                 "started": parts[4]}
    else:
        out["ok"] = False
        out["checks"]["proc"] = {"err": (line or (r.stderr or "")[:120])[:200]}
except Exception as e:
    out["ok"] = False
    out["checks"]["proc"] = {"err": str(e)[:200]}

# 4) chat json_object ponta a ponta (1 request minucso)
try:
    body = json.dumps({
        "model": "muse",
        "messages": [{"role": "user",
                      "content": 'Responda com o objeto JSON {"status":"ok"} '
                                 'e nada mais.'}],
        "response_format": {"type": "json_object"},
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        require_local(BASE + "/v1/chat/completions"), data=body,
        headers={"Authorization": "Bearer " + KEY,
                 "Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with _OPENER.open(req, timeout=120) as r:
        resp = json.loads(r.read().decode())
    dt = round(time.time() - t0, 2)
    parsed = json.loads(resp["choices"][0]["message"]["content"])
    chat_ok = isinstance(parsed, dict) and parsed.get("status") == "ok"
    out["checks"]["chat_json"] = {"ok": chat_ok, "latency_s": dt}
    if not chat_ok:
        out["ok"] = False
except urllib.error.HTTPError as e:
    out["ok"] = False
    out["checks"]["chat_json"] = {"err": "HTTP %s" % e.code}
except Exception as e:
    out["ok"] = False
    out["checks"]["chat_json"] = {"err": str(e)[:200]}

try:
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=True) + "\n")
except Exception:
    pass

print("MONITOR " + json.dumps(out, ensure_ascii=True))
sys.exit(0)
