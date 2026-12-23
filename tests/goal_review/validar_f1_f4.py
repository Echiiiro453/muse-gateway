"""Rodar sozinho, com a raiz do muse-gateway como argumento."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import testar as h
from scripts import backup_state as backup


async def verificar(revisor, formato, stream, respostas):
    async with h.start() as (http, modelo):
        historico, _ = await h.main_steps(http, modelo, stream)
        p = revisor.step(begin=True, objective=h.OBJ, shell=False, user=None)
        antes = h.s._RESCUE["review_valido"]
        tentativas = 0
        while p["type"] == "generate":
            tentativas += 1
            assert tentativas <= 2
            corpo = h.make(historico + [dict(role="user", content=p["prompt"])], stream)
            if formato == "obj":
                corpo["response_format"] = {"type": "json_object"}
            elif formato == "schema":
                corpo["response_format"] = h.SCHEMA
            inicio = len(modelo.calls)
            modelo.feed(*respostas)
            r = await h.request(http, corpo)
            modelo.queue.clear()
            assert 1 <= len(modelo.calls) - inicio <= 2
            assert r["http"] == 200 and not r["tools"] and not h.s.state["pending_invokes"]
            p = revisor.step(text=r["text"])
        return p["action"], h.s._RESCUE["review_valido"] - antes, tentativas


async def revisar():
    # Windows cria o self-pipe do event loop com socketpair. Instale a
    # guarda depois desse bootstrap, antes de qualquer caso da sonda.
    sys.addaudithook(h.no_network)
    d, c = h.DONE, h.CONT
    raiz = json.dumps(dict(json.loads(c), evidence=json.loads(d)))
    duplo_a = d + '\n{"verdict":"done","verdict":"continue","reason":"conflito"}'
    duplo_b = c + '\n{"verdict":"continue","verdict":"done","reason":"conflito"}'
    casos = [
        ("F1", [raiz]*2, "continue"),
        ("F2_controle", ["["*512 + d + "]"*512]*2, "paused"),
        ("F2", ["["*513 + d + "]"*513]*2, "paused"),
        ("F3a", [duplo_a]*2, "paused"),
        ("F3b", [duplo_b]*2, "paused"),
        ("resgate", ["texto", raiz], "continue"),
        ("lista", [c + "\n[" + d + "]"]*2, "continue"),
        ("exemplo", [c + '\n{"exemplo":' + d + '}']*2, "continue"),
    ]
    erros = total = 0
    with patch.object(h.s, "MuseClient", h.FakeClient), h.Reviewer() as juiz:
        for nome, seq, alvo in casos:
            for fmt in ("base", "obj", "schema"):
                if nome in ("resgate", "lista", "exemplo") and fmt != "schema":
                    continue
                for stream in (False, True):
                    with contextlib.redirect_stdout(io.StringIO()):
                        acao, validos, pedidos = await verificar(juiz, fmt, stream, seq)
                    total += 1
                    esperado = (alvo, 0, 2) if alvo == "paused" else (alvo, 1, 1)
                    if (acao, validos, pedidos) != esperado:
                        erros += 1
                        print("FALHA", nome, fmt, stream, acao, validos, pedidos)
    print("REVISOES", total, "FALHAS", erros)
    return total == 36 and erros == 0


def cli(*args):
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        rc = backup.main([str(x) for x in args])
    return rc, json.loads(log.getvalue())


def restaurar():
    with tempfile.TemporaryDirectory() as pasta:
        p = Path(pasta).resolve()
        origem, saida, alvo = p/"origem", p/"saida", p/"novo"
        origem.mkdir()
        itens = {"a.txt": b"primeiro", "b.txt": b"segundo"}
        for nome, dados in itens.items():
            (origem/nome).write_bytes(dados)
        rc, meta = cli("--state-dir", origem, "--out", saida, "--label", "controle")
        assert rc == 0 and meta["ok"]
        args = ("--restore", saida/meta["zip"], "--into", alvo)
        original = backup._rename_sem_substituir
        atingiu = False

        def interromper(a, b, *pos, **kw):
            nonlocal atingiu
            ret = original(a, b, *pos, **kw)
            if Path(b).resolve() == alvo and not atingiu:
                atingiu = True
                raise KeyboardInterrupt("interrupcao sintetica")
            return ret

        with patch.object(backup, "_rename_sem_substituir", interromper):
            rc, res = cli(*args)
        assert atingiu, "A falha precisa atingir a fronteira real de publicacao"
        vazio = not alvo.exists() or (alvo.is_dir() and not any(alvo.iterdir()))
        retry, _ = cli(*args)
        certo = all((alvo/n).is_file() and (alvo/n).read_bytes() == v for n, v in itens.items())
        ok = (rc != 0 and res.get("ok") is False and res.get("estado_publicacao") == "revertido"
              and vazio and retry == 0 and certo)
        print("RESTORE", "OK" if ok else "FALHA", "vazio", vazio, "retry", retry)
        return ok


if __name__ == "__main__":
    try:
        a = asyncio.run(revisar())
        b = restaurar()
        raise SystemExit(0 if a and b else 1)
    finally:
        h.TEMP.cleanup()
