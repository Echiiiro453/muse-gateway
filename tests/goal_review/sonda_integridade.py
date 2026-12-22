"""Rodar em processo próprio com a raiz do projeto como argumento."""
import asyncio
import contextlib
import io
import sys
from unittest.mock import patch

import testar as h


def casos():
    d, c = h.DONE, h.CONT
    corte = (h.BROKEN, "interrupted")
    yield "done_limpo", [d], "complete", 1
    yield "continue_limpo", [c], "continue", 1
    yield "cerca", ["```json\n" + d + "\n```"], "complete", 1
    yield "equivalentes", [d + "\n" + d], "complete", 1
    yield "retomada", [corte, c], "continue", 2
    for fase in ("failed", "cancelled", "canceled", "interrupted"):
        yield "done_" + fase, [(d, fase)] * 2, "paused", 2
    yield "recuperacao_falhou", [corte, (d, "failed")], "paused", 2
    yield "resgate_falhou", ["texto", (d, "failed")], "paused", 2
    yield "opostos_cd", [c + "\n" + d] * 2, "paused", 2
    yield "opostos_dc", [d + "\n" + c] * 2, "paused", 2
    yield "vetor", ["[" + d + "]"] * 2, "paused", 2
    yield "aninhado", ['{"evidence":' + d + '}'] * 2, "paused", 2
    yield "campo_repetido", ['{"verdict":"continue","verdict":"done","reason":"x"}'] * 2, "paused", 2
    yield "janela", [c + "\n{}" * 8 + "\n" + d] * 2, "paused", 2
    yield "orcamento_vazio", ["", "texto", d], "paused", 2
    yield "orcamento_corte", [corte, corte, d], "paused", 2
    yield "invoke", [h.RAW_TOOL, d], "paused", 1


async def medir(juiz, formato, stream, seq, esperado, teto):
    async with h.start() as (http, m):
        historico, _ = await h.main_steps(http, m, stream)
        passo = juiz.step(begin=True, objective=h.OBJ, shell=False, user=None)
        geracoes = []
        validos = h.s._RESCUE["review_valido"]
        while passo["type"] == "generate":
            assert len(geracoes) < 2
            body = h.make(historico + [dict(role="user", content=passo["prompt"])], stream)
            if formato == "obj":
                body["response_format"] = {"type": "json_object"}
            if formato == "schema":
                body["response_format"] = h.SCHEMA
            inicio = len(m.calls)
            m.feed(*seq)
            r = await h.request(http, body)
            geracoes.append(len(m.calls) - inicio)
            m.queue.clear()  # Descarta apenas respostas simuladas não consumidas neste pedido.
            assert r["http"] == 200 and not r["tools"]
            assert not h.s.state["pending_invokes"]
            passo = juiz.step(text=r["text"])
        delta = h.s._RESCUE["review_valido"] - validos
        ok = passo["action"] == esperado and all(1 <= n <= teto for n in geracoes)
        if esperado == "paused":
            ok = ok and len(geracoes) == 2 and passo.get("reason") == h.PAUSE and delta == 0
        else:
            ok = ok and len(geracoes) == 1 and delta == 1
        return ok, passo["action"], geracoes, delta


async def main():
    sys.addaudithook(h.no_network)
    total = falhas = 0
    with patch.object(h.s, "MuseClient", h.FakeClient), h.Reviewer() as juiz:
        for nome, seq, esperado, teto in casos():
            for formato in ("base", "obj", "schema"):
                for stream in (False, True):
                    with contextlib.redirect_stdout(io.StringIO()):
                        ok, acao, geracoes, delta = await medir(juiz, formato, stream, seq, esperado, teto)
                    total += 1
                    if not ok:
                        falhas += 1
                        print("FALHA", nome, formato, stream, esperado, acao, geracoes, delta)
    print("CASOS", total, "FALHAS", falhas)
    return int(total != 120 or falhas != 0)


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    finally:
        h.TEMP.cleanup()
