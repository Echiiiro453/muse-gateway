#!/usr/bin/env python
r"""Watchdog EXTERNO do muse-gateway (fase 3 do backlog).

Diferenca pro watchdog INTERNO (muse/metrics.py, task no lifespan):
este roda FORA do processo — cobre o caso que o interno nao ve:
processo morto, porta nao escuta, event loop travado (processo vivo,
mas o /healthz nao responde). Rodado pelo Scheduled Task
"muse-gateway-watchdog" a cada 5min.

Probe: GET /healthz (Bearer do gateway-api-key.txt). Opcional --chat:
POST /v1/chat/completions de 1 frase (geracao real, ~2-5s — use para
diagnostico, nao deixe ligado sempre).

Falha: 3 consecutivas (guardado em watchdog_state.json) = ALERTA,
registrado em watchdog.jsonl no %LOCALAPPDATA%\muse-gateway\. Ok:
estado zerado. Exit code 0 ok / 1 falha (Last Run Result do task).

Uso manual:  python scripts\watchdog.py [--chat] [--verbose]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
if __package__:
    from .local_http import local_opener, require_local
else:
    from local_http import local_opener, require_local

ROOT = Path(__file__).resolve().parent.parent
_LOGDIR_ENV = os.environ.get("MUSE_STATE_DIR")
LOGDIR = Path(_LOGDIR_ENV) if _LOGDIR_ENV else \
    Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "muse-gateway"
BASE = os.environ.get("MUSE_GW_BASE") or \
    f"http://127.0.0.1:{os.environ.get('MUSE_GW_PORT', '18081')}"
ALERTA_APOS = 3
TIMEOUT_S = 15.0
CHAT_TIMEOUT_S = 90.0

# muse M5 (r-obs): sem proxy do ambiente — o Bearer de loopback nunca
# deve sair da maquina (se um no_proxy faltar, o urlopen mandaria pro
# proxy HTTP do registro)
_OPENER = local_opener()


def _ler_key() -> str:
    env_key = (os.environ.get("MUSE_API_KEY") or "").strip()
    if env_key:
        return env_key
    base = Path(_LOGDIR_ENV) if _LOGDIR_ENV else ROOT
    f = base / "gateway-api-key.txt"
    return f.read_text(encoding="utf-8").strip()


def _get(path: str, key: str, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(
        require_local(BASE + path), headers={"Authorization": f"Bearer {key}"})
    with _OPENER.open(req, timeout=timeout) as r:
        return r.status, r.read()


def _post(path: str, key: str, body: dict, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(
        require_local(BASE + path), method="POST",
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"},
        data=json.dumps(body).encode("utf-8"))
    with _OPENER.open(req, timeout=timeout) as r:
        return r.status, r.read()


def _estado() -> dict:
    try:
        st = json.loads((LOGDIR / "watchdog_state.json").read_text("utf-8"))
    except Exception:
        return {"falhas": 0, "ultimo_ok": None, "alertado": False}
    # muse M5 (r-obs): shape validado — estado corrompido/quebrado nao
    # derruba o script (defaulta)
    if not isinstance(st, dict):
        st = {}
    try:
        st["falhas"] = max(0, int(st.get("falhas", 0)))
    except (TypeError, ValueError):
        st["falhas"] = 0
    st["alertado"] = st.get("alertado") is True
    return st


def _salvar(st: dict) -> None:
    """Escrita ATOMICA (muse M5: write_text direto pode ser lido pela
    proxima execucao antes de terminar — tmp + os.replace)."""
    try:
        LOGDIR.mkdir(parents=True, exist_ok=True)
        alvo = LOGDIR / "watchdog_state.json"
        # muse B3 (r-obs2): tmp com pid — execucoes concorrentes
        # (manual x Scheduled Task) nao disputam o mesmo arquivo
        tmp = alvo.with_suffix(f".json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(st), encoding="utf-8")
        os.replace(tmp, alvo)
    except Exception as e:
        print(f"[watchdog] falha salvando estado: {e!r}", file=sys.stderr)


def _alertar(rec: dict) -> None:
    try:
        LOGDIR.mkdir(parents=True, exist_ok=True)
        with (LOGDIR / "watchdog.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=True) + "\n")
    except Exception as e:
        print(f"[watchdog] falha gravando alerta: {e!r}", file=sys.stderr)
    print(f"*** [watchdog] ALERTA: {rec.get('erro')}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat", action="store_true",
                    help="probe de geracao real (1 frase, ~2-5s)")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    ok, erro = False, None
    try:
        key = _ler_key()
        st_http, body = _get("/healthz", key, TIMEOUT_S)
        info = json.loads(body)
        ok = st_http == 200 and info.get("ok") is True
        if not ok:
            erro = f"healthz: http={st_http} ok={info.get('ok')} " \
                   f"erro={str(info.get('error'))[:120]}"
        elif args.chat:
            # muse baixa (r-obs): "broken" continha "ok" — agora o
            # criterio e HTTP 200 (o texto vai pro estado/verbose)
            st2, b2 = _post("/v1/chat/completions", key, {
                "model": "muse", "stream": False,
                "messages": [{"role": "user",
                              "content": "Responda apenas: ok"}]},
                CHAT_TIMEOUT_S)
            txt = ""
            try:
                txt = json.loads(b2)["choices"][0]["message"]["content"]
            except Exception:
                txt = b2[:80].decode("utf-8", "replace")
            if st2 != 200:
                ok = False
                erro = f"chat ping: http={st2} conteudo={txt[:80]!r}"
    except urllib.error.URLError as e:
        ok, erro = False, f"sem resposta do gateway: {e!r}"
    except Exception as e:
        ok, erro = False, repr(e)[:200]

    dur = round((time.time() - t0) * 1000)
    st = _estado()
    rec = {"ts": time.time(), "ok": ok, "probe_ms": dur,
           "chat": args.chat, "erro": erro}
    if ok:
        st["falhas"] = 0
        st["alertado"] = False
        st["ultimo_ok"] = rec["ts"]
        if args.verbose:
            print(f"[watchdog] ok em {dur}ms")
    else:
        st["falhas"] = int(st.get("falhas", 0)) + 1
        if st["falhas"] >= ALERTA_APOS and not st.get("alertado"):
            rec["ev"] = "watchdog_alerta"
            rec["falhas_consecutivas"] = st["falhas"]
            _alertar(rec)
            st["alertado"] = True
        elif args.verbose:
            print(f"[watchdog] falha {st['falhas']}/{ALERTA_APOS}: {erro}")
    _salvar(st)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
