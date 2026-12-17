#!/usr/bin/env python3
"""Probe de aceitação do backend Muse para itens de anexo (FILE/FILE_REF).

Envia itens `file`/`image` DIRETO ao client (bypass do gateway/allowlist) em
sessões novas e verifica se o backend (a) aceita no fio, (b) de fato INGERE o
conteúdo — o modelo reproduz um marcador aleatório que existe só dentro do
arquivo, nunca no prompt. 200 sozinho não prova nada: a distinção central é
REJECTED_* vs ACCEPTED_INGESTED vs ACCEPTED_IGNORED (leitura não comprovada).

Opt-in manual: cria sessões/mensagens reais na conta. `file_ref` é registrado como
NOT_TESTED (o repo não tem fluxo de upload — sondar path inventado só
provaria rejeição; se `path` for caminho na VM, seria leitura arbitrária).

Uso:
    python scripts/probe_attachment_acceptance.py --only all
    python scripts/probe_attachment_acceptance.py --only txt --repeat 2
    python scripts/probe_attachment_acceptance.py --only txt --json-out probe.json
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import contextlib
import io
import json
import math
import os
import re
import sys
import time
import uuid
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from muse.client import MuseClient, MuseError  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_COOKIES = "cookies-muse.txt"
PROMPT = ("The attached file contains exactly one token starting with "
          "PROBE-. Reply with that token and nothing else.")
# PNG 1x1 transparente conhecido-bom (controle de tipo aceito)
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAE"
    "hQGAhKmMIQAAAABJRU5ErkJggg==")

_SCENARIOS = ("txt", "pdf", "unsupported", "malformed", "image", "file_ref")


def new_marker() -> str:
    return "PROBE-" + uuid.uuid4().hex[:12]


def _minimal_pdf(marker: str) -> bytes:
    """PDF 1 página com o marcador em operador Tj — xref calculado.

    Validado por construção (magic %PDF-, offsets consistentes): se o
    backend rejeitar o pdf mas aceitar o txt, suspeite do fixture, não
    do tipo.
    """
    content = (f"BT /F1 12 Tf 72 720 Td ({marker}) Tj ET").encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (i, body))
    xref_at = out.tell()
    out.write(b"xref\n0 %d\n" % (len(objs) + 1))
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
              % (len(objs) + 1, xref_at))
    return out.getvalue()


def _zip_with(marker: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("probe.txt", marker + "\n")
    return buf.getvalue()


def build_item(scenario: str, marker: str) -> dict | None:
    """Item no schema nativo do chat.stream — apenas image/file INLINE.

    Bypass deliberado do gateway (allowlist é camada do gateway, não do
    backend): o probe mede o backend. file_ref não é enviado (NOT_TESTED).
    """
    if scenario == "txt":
        return {"type": "file", "mime_type": "text/plain",
                "data_base64": base64.b64encode(
                    (marker + "\n").encode()).decode(),
                "filename": "probe.txt"}
    if scenario == "pdf":
        return {"type": "file", "mime_type": "application/pdf",
                "data_base64": base64.b64encode(
                    _minimal_pdf(marker)).decode(),
                "filename": "probe.pdf"}
    if scenario == "unsupported":
        return {"type": "file", "mime_type": "application/zip",
                "data_base64": base64.b64encode(
                    _zip_with(marker)).decode(),
                "filename": "probe.zip"}
    if scenario == "malformed":
        return {"type": "file", "mime_type": "application/pdf",
                "data_base64": "!!!not-base64!!!",
                "filename": "probe_bad.pdf"}
    if scenario == "image":
        return {"type": "image", "mime_type": "image/png",
                "data_base64": base64.b64encode(PNG_1X1).decode(),
                "filename": "probe.png"}
    return None  # file_ref


def _sanitize_excerpt(text: str, marker: str | None = None,
                      limit: int = 200) -> str:
    """Recorte de erro seguro: sem base64/base64url longo (pode carregar
    o item), sem cookie-like com separadores, e sem o marcador."""
    cleaned = re.sub(r"[A-Za-z0-9+/=\-_.]{24,}", "<redacted-b64>",
                     text or "")
    if marker:
        cleaned = cleaned.replace(marker, "<marker>")
    return cleaned[:limit]


def classify(error: Exception | None, events: list[str], text: str,
             done_status: str | None, marker: str,
             scenario: str | None = None) -> tuple[str, dict]:
    """-> (classification, extras). Função pura, testável offline.

    REJECTED_HTTP     MuseError (status do fio) — 401/403 => AUTH;
                      429/5xx => INCONCLUSIVE_HTTP (transitório: o status
                      observado vai em http_status, sem concluir nada
                      sobre suporte ao formato), EXCETO 5xx no cenário
                      malformed (controle negativo): ali 5xx é a rejeição
                      esperada => REJECTED_HTTP, sem abortar os seguintes
    REJECTED_EVENT    stream 200 mas evento de erro / message_done != ok
    ACCEPTED_INGESTED 200 + done + marcador no texto (única prova real)
    ACCEPTED_IGNORED  conclusão sem marcador (leitura não comprovada)
    INCONCLUSIVE_TOOL veio client.invoke (sessão nova não deveria)
    INCONCLUSIVE_PARTIAL texto/eventos sem message_done (queda pós-emissão:
                      marker_found é preservado, mas turno incompleto
                      nunca é sucesso)
    TIMEOUT           deadline/idle sem message_done
    """
    if error is not None:
        status = getattr(error, "status", None)
        if status in (401, 403):
            return "AUTH", {"http_status": status}
        if status is None or getattr(error, "kind", None) != "chat_stream":
            # "chat: falhou apos reconexoes" / erro de transporte sem
            # status do fio — NÃO é recusa de item
            return "NETWORK", {"http_status": None}
        if isinstance(status, int) and 500 <= status <= 599 \
                and scenario == "malformed":
            # Controle negativo: o backend responde 500 real ao base64
            # malformado — é a rejeição esperada, não transitório.
            return "REJECTED_HTTP", {"http_status": status}
        if isinstance(status, int) and (status == 429
                                        or 500 <= status <= 599):
            return "INCONCLUSIVE_HTTP", {"http_status": status}
        return "REJECTED_HTTP", {"http_status": status}
    if any("error" in e for e in events):
        return "REJECTED_EVENT", {}
    if done_status in ("failed", "interrupted"):
        return "REJECTED_EVENT", {"message_done_status": done_status}
    if any(e == "client.invoke" for e in events):
        return "INCONCLUSIVE_TOOL", {}
    if done_status == "completed":
        return ("ACCEPTED_INGESTED" if marker in text else "ACCEPTED_IGNORED"), {}
    if "delta.message_done" in events:
        return "INCONCLUSIVE", {}
    if events or text:
        # stream fechou sem message_done (ex.: reset pós-emissão, guard
        # RETRY-01 fecha com o parcial): incompleto, não sucesso nem
        # timeout — marker_found segue registrado à parte no rec
        return "INCONCLUSIVE_PARTIAL", {}
    return "TIMEOUT", {}


async def run_scenario(client: MuseClient, scenario: str, marker: str,
                       timeout: float, idle_timeout: float) -> dict:
    """Uma sessão nova por cenário; _retries=0 pra rejeição HTTP do item
    levantar na hora (retry E do client é pra rede, não pra recusa de
    item). Reconnects de TRANSPORTE (ConnectionClosed/reset) só reenviam
    quando NADA foi emitido no turno; após qualquer emissão o turno fecha
    com o parcial, em qualquer _retries (RETRY-01). O timeout externo
    limita o cenário inteiro."""
    item = build_item(scenario, marker)
    raw = (item or {}).get("data_base64")
    if raw:
        try:
            size = len(base64.b64decode(raw, validate=True))
        except (binascii.Error, ValueError):
            size = None  # bytes decodificados inexistentes no controle negativo
    else:
        size = 0
    rec: dict = {
        "scenario": scenario,
        "item_type": (item or {}).get("type"),
        "mime_type": (item or {}).get("mime_type"),
        "filename": (item or {}).get("filename"),
        "size_bytes": size,
        "session_id": None,
        "classification": None,
        "http_status": None,
        "message_done_status": None,
        "marker_found": False,
        "text_len": 0,
        "text_head": "",
        "events_seen": [],
        "elapsed_s": None,
        "error_excerpt": None,
    }
    if scenario == "image":
        # controle: tipo sabidamente aceito, mas o arquivo não tem o
        # marcador — ACCEPTED_IGNORED é o esperado e só prova aceitação
        # no fio, não ingestão
        rec["note"] = ("control: sem marcador no arquivo; ACCEPTED_IGNORED "
                       "esperado (prova aceitacao no fio, nao ingestao)")
    if item is None:
        rec["classification"] = "NOT_TESTED"
        rec["error_excerpt"] = (
            "sem fluxo de upload no repo; semantica de path desconhecida")
        return rec
    t0 = time.monotonic()
    error: Exception | None = None
    text_parts: list[str] = []
    events: list[str] = []
    done_status: str | None = None
    try:
        # Inclui conexão/materialização e todas as tentativas de chat.
        async with asyncio.timeout(timeout):
            sid = await client.open_session()
            rec["session_id"] = sid[:8]
            async for ev in client.chat(sid, PROMPT, items=[item],
                                       timeout=timeout,
                                       idle_timeout=idle_timeout,
                                       _retries=0):
                name = ev.get("event") or ev.get("type") or "?"
                if not isinstance(name, str):
                    name = "unknown"
                events.append(name)
                p = ev.get("payload")
                if not isinstance(p, dict):
                    continue
                if name == "delta.text_append" and isinstance(p.get("text"), str):
                    text_parts.append(p["text"])
                elif name == "delta.message_done":
                    raw_status = p.get("status")
                    done_status = raw_status if isinstance(raw_status, str) else None
    except Exception as e:
        error = e
    elapsed = time.monotonic() - t0
    text = "".join(text_parts)
    cls, extras = classify(error, events, text, done_status, marker,
                           scenario=scenario)
    if isinstance(error, TimeoutError):
        cls = "TIMEOUT"
    known_events = {"delta.text_append", "delta.message_done", "client.invoke",
                    "delta.error", "error", "task.status", "delta.presentation"}
    rec.update({
        "classification": cls,
        "http_status": extras.get("http_status"),
        "message_done_status": (done_status if done_status in
                                (None, "completed", "failed", "interrupted")
                                else "unknown"),
        "marker_found": marker in text,
        "text_len": len(text),
        # Só a constatação (marker_found), nunca texto arbitrário.
        "text_head": "",  # não persistir texto arbitrário do backend
        "events_seen": [e if e in known_events else "unknown"
                        for e in events[:40]],
        "elapsed_s": round(elapsed, 2),
        "error_excerpt": type(error).__name__ if error else None,
    })
    return rec


def _erro_de_args(args) -> str | None:
    """Mensagem ASCII de argumento inválido, ou None. Vale pro CLI e pra
    chamada direta de main_async — antes de abrir arquivo ou client."""
    if getattr(args, "only", None) not in _SCENARIOS + ("all",):
        return ("--only deve ser um de: "
                + ", ".join(_SCENARIOS + ("all",)))
    repeat = getattr(args, "repeat", None)
    if isinstance(repeat, bool) or not isinstance(repeat, int) \
            or not 1 <= repeat <= 5:
        return ("--repeat deve ficar entre 1 e 5 (cenarios reais na "
                "conta - rate-limit/flag)")
    for v in (getattr(args, "timeout", None),
              getattr(args, "idle_timeout", None)):
        # range primeiro: NaN/inf/huge falham na comparação sem OverflowError
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not 0 < v <= 600 or not math.isfinite(v):
            return "timeouts devem ser finitos e ficar entre 0 e 600 segundos"
    return None


async def main_async(args) -> int:
    erro = _erro_de_args(args)
    if erro:
        print(f"[probe] {erro}", file=sys.stderr, flush=True)
        return 2
    cookies = args.cookies or os.environ.get("MUSE_COOKIES") or DEFAULT_COOKIES
    scenarios = ([args.only] if args.only != "all" else list(_SCENARIOS))
    out_f = None
    if args.json_out:
        # recusar escrever por cima/acima do cookie file (append JSON
        # corromperia a credencial)
        if (os.path.normcase(os.path.realpath(args.json_out)) ==
                os.path.normcase(os.path.realpath(cookies)) or
                (os.path.exists(args.json_out) and os.path.exists(cookies)
                 and os.path.samefile(args.json_out, cookies))):
            print(f"[probe] --json-out não pode ser o cookie file",
                  file=sys.stderr, flush=True)
            return 2
        # Novo artefato apenas: impede seguir symlink/hardlink e sobrescrever
        # credenciais ou outro arquivo existente.
        out_f = open(args.json_out, "x", encoding="utf-8")
    client = MuseClient(cookies)
    blocked = False
    exit_code = 0
    json_close_failed = False
    try:
        for scenario in scenarios:
            for rep in range(1, args.repeat + 1):
                name = scenario if args.repeat == 1 else f"{scenario}#{rep}"
                marker = new_marker()
                try:
                    # Logs do client podem conter resposta/URL de transporte.
                    # Só os registros estruturados abaixo vão para stdout.
                    with open(os.devnull, "w") as sink:
                        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                            rec = await run_scenario(client, scenario, marker,
                                                     args.timeout, args.idle_timeout)
                except Exception as e:
                    # traceback completo pode embutir a exceção encadeada
                    # original (URL com tokens na query) — imprime só o
                    # tipo + mensagem sanitizada, sem __context__
                    print(f"[probe] {name}: FALHA no probe: "
                          f"{type(e).__name__}",
                          file=sys.stderr, flush=True)
                    blocked = True
                    break
                rec["scenario"] = name
                line = json.dumps(rec, ensure_ascii=False)
                print(line, flush=True)
                if out_f:
                    out_f.write(line + "\n")
                    out_f.flush()
                if rec["classification"] in ("AUTH", "NETWORK", "TIMEOUT",
                                              "INCONCLUSIVE_HTTP",
                                              "INCONCLUSIVE_PARTIAL"):
                    print("[probe] execução inconclusiva; encerrando cenários",
                          file=sys.stderr, flush=True)
                    blocked = True
                    break
            if blocked:
                break
        exit_code = 2 if blocked else 0
    finally:
        # Fechamento nunca derruba o probe nem vaza: só o tipo da exceção,
        # sem mensagem/traceback (pode embutir token/texto bruto). Falha
        # no close do --json-out pode deixar JSON incompleto => exit 2;
        # falha no close do client não muda o exit code.
        if out_f:
            try:
                out_f.close()
            except Exception as e:
                json_close_failed = True
                print(f"[probe] falha ao fechar --json-out: "
                      f"{type(e).__name__}", file=sys.stderr, flush=True)
        try:
            with open(os.devnull, "w") as sink:
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    await client.close()
        except Exception as e:
            print(f"[probe] falha ao fechar client: {type(e).__name__}",
                  file=sys.stderr, flush=True)
    return 2 if json_close_failed else exit_code


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Probe de aceitacao do backend Muse para anexos")
    ap.add_argument("--cookies", default=None,
                    help="path do cookie file (default MUSE_COOKIES ou "
                         "cookies-muse.txt)")
    ap.add_argument("--only", choices=list(_SCENARIOS) + ["all"],
                    default="txt")
    ap.add_argument("--timeout", type=float, default=180.0,
                    help="timeout absoluto do turno (s)")
    ap.add_argument("--idle-timeout", type=float, default=90.0,
                    help="timeout de silencio (s)")
    ap.add_argument("--json-out", default=None,
                    help="novo arquivo JSONL (não pode existir)")
    ap.add_argument("--repeat", type=int, default=1,
                    help="repeticoes por cenario (ACCEPTED_IGNORED "
                         "suspeito)")
    args = ap.parse_args()
    erro = _erro_de_args(args)
    if erro:
        ap.error(erro)
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        # Sem mensagem nem traceback: exceções encadeadas podem conter tokens.
        print(f"[probe] falha: {type(e).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
