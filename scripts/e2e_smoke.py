"""Smoke E2E opt-in do muse-gateway (TEST-02).

Sem opt-in, o script nao faz rede e sai com codigo 0. Para rodar contra um
gateway local ja iniciado:

    MUSE_E2E_SMOKE=1 MUSE_E2E_API_KEY=... python scripts/e2e_smoke.py

Tambem aceita ``--run`` no lugar de ``MUSE_E2E_SMOKE=1``. A URL base pode
ser trocada com ``MUSE_E2E_BASE_URL``. Cada caso imprime uma linha JSON;
erros tambem sao uma linha JSON ASCII, sem traceback nem segredo.
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import ipaddress
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from types import ModuleType

DEFAULT_BASE_URL = "http://127.0.0.1:18081"
TIMEOUT_S = 150


def _emit(payload: dict) -> None:
    # Saida maquina-legivel: exatamente um objeto JSON por linha.
    print(json.dumps(payload, ensure_ascii=True), flush=True)


def _load_probe() -> ModuleType:
    # Reaproveita o PDF minimo e o prompt do probe versionado ao lado.
    probe_path = Path(__file__).resolve().with_name(
        "probe_attachment_acceptance.py")
    spec = importlib.util.spec_from_file_location("e2e_smoke_probe", probe_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("probe module unavailable")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


def _is_loopback_base(base_url: str) -> bool:
    # A key vai no Authorization: base livre + redirect cross-host do
    # urllib exfiltraria a key. So loopback — IP literal 127.0.0.1/::1
    # OU "localhost" (resolvido pela propria maquina; host externo de
    # DNS rejeitado), sem credencial embutida na URL.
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
    # Nunca seguir redirect com Authorization (nem a partir de loopback).
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(base_url: str, api_key: str, path: str,
             body: dict | None = None) -> tuple[int, bytes]:
    headers = {"Authorization": "Bearer " + api_key}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        base_url + path, data=data, headers=headers)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_S) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _chat_text(data: bytes) -> str:
    try:
        payload = json.loads(data)
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError):
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str))
    return ""


def _require(case: str, condition: bool) -> None:
    if not condition:
        raise RuntimeError(case + " failed")


def run_smoke(base_url: str, api_key: str) -> None:
    probe = _load_probe()

    # Caso 1: PDF valido com marcador oculto precisa ser lido pelo backend.
    marker = "PROBE-" + uuid.uuid4().hex[:12]
    item = probe.build_item("pdf", marker)
    _require("pdf_gateway", item is not None)
    status, data = _request(base_url, api_key, "/v1/chat/completions", {
        "model": "muse",
        "stream": False,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": probe.PROMPT},
            {"type": "input_file", "filename": "e2e.pdf",
             "file_data": "data:application/pdf;base64," + item["data_base64"]},
        ]}],
    })
    marker_found = marker in _chat_text(data)
    _emit({"case": "pdf_gateway", "http": status,
           "marker_found": marker_found})
    _require("pdf_gateway", status == 200 and marker_found)

    # Caso 2: bytes invalidos nao podem derrubar o request nem a resposta.
    # A prova de que eles nao chegam aos items fica no teste offline.
    status, data = _request(base_url, api_key, "/v1/chat/completions", {
        "model": "muse",
        "stream": False,
        "messages": [{"role": "user", "content": [
            {"type": "text",
             "text": "Reply briefly: was the attachment unavailable?"},
            {"type": "input_file", "filename": "invalid.pdf",
             "file_data": "data:application/pdf;base64," + base64.b64encode(
                 b"MZ not a pdf").decode("ascii")},
        ]}],
    })
    response_nonempty = bool(_chat_text(data).strip())
    _emit({"case": "invalid_attachment", "http": status,
           "response_nonempty": response_nonempty})
    _require("invalid_attachment", status == 200 and response_nonempty)

    # Casos auxiliares: upload por filesystem nao existe; metricas e saude
    # precisam responder no gateway autenticado.
    status, _ = _request(base_url, api_key, "/fs/upload", {})
    _emit({"case": "fs_upload", "http": status})
    _require("fs_upload", status == 404)

    status, _ = _request(base_url, api_key, "/metrics")
    _emit({"case": "metrics", "http": status})
    _require("metrics", status == 200)

    status, _ = _request(base_url, api_key, "/healthz")
    _emit({"case": "healthz", "http": status})
    _require("healthz", status == 200)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Opt-in end-to-end smoke test for muse-gateway.")
    parser.add_argument(
        "--run", action="store_true",
        help="run the smoke test (same opt-in as MUSE_E2E_SMOKE=1)")
    args = parser.parse_args(argv)

    opt_in = os.environ.get("MUSE_E2E_SMOKE", "").strip().lower()
    if not args.run and opt_in not in ("1", "true"):
        _emit({"case": "skipped",
               "reason": "opt-in required: set MUSE_E2E_SMOKE=1 or pass --run"})
        return 0

    api_key = os.environ.get("MUSE_E2E_API_KEY", "").strip()
    if not api_key:
        _emit({"error": "MUSE_E2E_API_KEY is required when running"})
        return 2

    base_url = os.environ.get("MUSE_E2E_BASE_URL", DEFAULT_BASE_URL).strip()
    base_url = base_url.rstrip("/") or DEFAULT_BASE_URL
    if not _is_loopback_base(base_url):
        _emit({"error": "MUSE_E2E_BASE_URL must be a loopback URL "
                        "(127.0.0.1, localhost or ::1)"})
        return 2
    try:
        run_smoke(base_url, api_key)
    except Exception as exc:
        # So o tipo do erro: nada de URL com credencial, corpo ou traceback.
        _emit({"error": type(exc).__name__})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
