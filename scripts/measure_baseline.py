#!/usr/bin/env python
r"""Baseline de desempenho do proxy (P14) — SEM conta real.

Mede o OVERHEAD PROPRIO do gateway com backend SIMULADO (cliente
scriptado, zero rede): rodadas de texto via _run_chat_round_impl,
cancelamentos no meio do stream e tamanho do estado ao final. Serve
para COMPARAR BUILDS com carga equivalente (politica do plano: poucos
outliers do modelo nao comprovam regressao do proxy).

Numeros de TTFT/throughput COM backend real continuam sendo medição de
conta (operacional) — este script nao os substitui.

Hermetico por construção: MUSE_STATE_DIR aponta para diretorio
temporario novo ANTES de importar server; journal/prewarm/watchdog/
keepalive desligados; nenhum request HTTP e nenhum acesso de rede.

Uso:
  python scripts\measure_baseline.py [--rounds 100] [--cancel 10]
                                     [--json-out CAMINHO]

Exit code: 0 ok / 2 argumento invalido / 1 falha. Saida em JSON de uma
linha com NUMEROS apenas (sem conteudo de conversa).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _erro_de_args(args) -> str | None:
    if isinstance(args.rounds, bool) or not isinstance(args.rounds, int) \
            or not 1 <= args.rounds <= 2000:
        return "--rounds deve ficar entre 1 e 2000"
    if isinstance(args.cancel, bool) or not isinstance(args.cancel, int) \
            or not 0 <= args.cancel <= args.rounds:
        return "--cancel deve ficar entre 0 e --rounds"
    return None


# ---------- backend simulado (sem rede) ----------

class _ScriptedClient:
    """MuseClient de mentira: eventos fixos, cede o loop por evento."""

    ultima_sessao = "sid-baseline"

    def __init__(self, cookies_file, vm_id=None, origin="x", shared=None):
        self._fechado = False
        self.dedicated = False

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        self._fechado = True

    async def open_session(self) -> str:
        return _ScriptedClient.ultima_sessao

    def forget_session(self, sid) -> None:
        pass

    async def _register_device_commands_impl(self, wanted, node_id=None,
                                             display_name=None):
        return {"ok": True}

    async def _cancel_chat(self, session_id) -> None:
        pass

    async def chat(self, session_id, prompt, items=None):
        for i in range(20):
            await asyncio.sleep(0)  # cancelamento pode cair aqui
            yield {"type": "event", "event": "delta.text_append",
                   "payload": {"text": "bloco de texto " * 8}}
        yield {"type": "event", "event": "delta.message_done",
               "payload": {"status": "completed"}}

    async def continue_turn(self, session_id, invoke_results,
                            pre_text: str = ""):
        async for ev in self.chat(session_id, ""):
            yield ev


def _corpo() -> dict:
    return {"model": "muse",
            "messages": [{"role": "user",
                          "content": "Carga de baseline do proxy."}]}


async def _uma_rodada(cancel_ready: asyncio.Event | None = None) -> float:
    result: dict = {}
    t0 = time.perf_counter()
    async for _item in server._run_chat_round_impl(
            _RequestFake(), _corpo(), "openai", result):
        if cancel_ready is not None and _item[0] == "text":
            # Barreira no primeiro conteudo: cancelamento mid-stream
            # independente da velocidade do SO/CPU. Um sleep de 1ms
            # podia deixar a rodada inteira terminar antes de cancel().
            cancel_ready.set()
            await asyncio.Event().wait()
    return (time.perf_counter() - t0) * 1000.0


class _RequestFake:
    headers: dict = {}

    async def is_disconnected(self) -> bool:
        return False


def _pct(amostras: list[float], p: float) -> float:
    if not amostras:
        return 0.0
    ordenada = sorted(amostras)
    idx = min(len(ordenada) - 1, max(0, int(round(p / 100 * len(ordenada) - 1))))
    return ordenada[idx]


def _resumo(amostras: list[float]) -> dict:
    return {"n": len(amostras),
            "p50_ms": round(_pct(amostras, 50), 2),
            "p95_ms": round(_pct(amostras, 95), 2),
            "media_ms": round(statistics.fmean(amostras), 2)
            if amostras else 0.0,
            "max_ms": round(max(amostras), 2) if amostras else 0.0}


def main() -> int:
    ap = argparse.ArgumentParser(description="baseline P14 do proxy")
    ap.add_argument("--rounds", type=int, default=100)
    ap.add_argument("--cancel", type=int, default=10)
    ap.add_argument("--json-out", default=None,
                    help="caminho do relatorio; default: so stdout")
    args = ap.parse_args()
    erro = _erro_de_args(args)
    if erro:
        print(f"[baseline] {erro}", file=sys.stderr, flush=True)
        return 2

    # hermetico ANTES de importar server: estado em temp, sem bg tasks
    tmp = tempfile.mkdtemp(prefix="muse-baseline-")
    os.environ["MUSE_STATE_DIR"] = tmp
    os.environ["MUSE_TURNS_JOURNAL"] = "0"
    os.environ["MUSE_PREWARM"] = "0"
    os.environ["MUSE_WATCHDOG_S"] = "0"
    os.environ["MUSE_KEEPALIVE_S"] = "0"
    sys.path.insert(0, str(REPO))
    global server  # noqa: PLW0603 — import com env ja setado vira global
    import server  # noqa: E402
    server.MuseClient = _ScriptedClient
    server._load_node_ids = lambda n: [f"node-{i}" for i in range(n)]

    async def cenario() -> dict:
        pool = server.ConnPool("dummy-cookies.txt", max_conns=4)
        server.state.update({
            "api_key": "k-baseline-local", "port": 0, "session": "auto",
            "cookies_file": "dummy-cookies.txt", "sessions": {},
            "pending_invokes": {}, "command_names": {}, "conv_locks": {},
            "pool": pool,
        })
        try:
            texto: list[float] = []
            cancelados = 0
            for _ in range(args.rounds):
                texto.append(await _uma_rodada())
            for _ in range(args.cancel):
                pronto = asyncio.Event()
                t = asyncio.create_task(_uma_rodada(pronto))
                try:
                    await asyncio.wait_for(pronto.wait(), timeout=5)
                finally:
                    t.cancel()
                    try:
                        await t
                    except asyncio.CancelledError:
                        cancelados += 1
            for _ in range(30):
                await asyncio.sleep(0)
            return {
                "rounds": _resumo(texto),
                "cancelamentos_pedidos": args.cancel,
                "cancelamentos_ok": cancelados,
                "estado_final": {
                    "pool_entries": pool.stats()["entries"],
                    "pending_invokes": len(server.state["pending_invokes"]),
                    "bg_tasks": len(server._BG_TASKS),
                    "sessoes": len(server.state["sessions"]),
                },
                "ambiente": {
                    "python": sys.version.split()[0],
                    "plataforma": sys.platform,
                    "build_sha": os.environ.get("MUSE_BUILD_SHA",
                                                "nao-definido"),
                    "amostras": args.rounds,
                    "nota": "backend simulado — mede APENAS o overhead "
                            "do proxy; TTFT real exige conta",
                },
            }
        finally:
            await pool.close_all()

    try:
        dados = asyncio.run(cenario())
    except Exception as e:
        print(f"[baseline] falhou: {type(e).__name__}: {e}",
              file=sys.stderr, flush=True)
        return 1
    linha = json.dumps(dados, ensure_ascii=True)
    if args.json_out:
        try:
            Path(args.json_out).write_text(linha + "\n", encoding="utf-8")
        except OSError as e:
            print(f"[baseline] falha ao escrever --json-out: {e}",
                  file=sys.stderr, flush=True)
            return 1
    print(linha, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
