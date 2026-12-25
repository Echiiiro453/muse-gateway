import asyncio
import json
import server
from test_sessao_longa_ensaio import CONVS, _client, _body_new, _conv_for_prompt, _drain_bg
from test_turn_policy_repro import gateway_env, _text_events, ScriptedMuseClient

def test_seis(gateway_env, monkeypatch):
    import test_sessao_longa_ensaio as ensaio
    convs=[{k:v.replace("C0",f"C{i}") for k,v in CONVS[0].items()} for i in range(6)]
    monkeypatch.setattr(ensaio, "CONVS", convs)
    monkeypatch.setitem(server.state,"pool",server.ConnPool("dummy-cookies.txt",max_conns=6))
    barreira=asyncio.Barrier(6)
    picos=[]
    monkeypatch.setenv("MUSE_RATE_LIMIT_RPM", "0")
    donos, ativos, estimativas = {}, set(), []
    pico = 0
    class Cliente(ScriptedMuseClient):
        async def chat(self, session_id, prompt, items=None):
            nonlocal pico
            nome = _conv_for_prompt(prompt)["label"]
            assert donos.setdefault(session_id, nome) == nome
            assert session_id not in ativos
            ativos.add(session_id)
            pico = max(pico, len(ativos))
            try:
                if await asyncio.wait_for(barreira.wait(), 3)==0: picos.append(1)
                for evento in _text_events("Resultado da conversa " + nome + "."):
                    yield evento
            finally:
                ativos.remove(session_id)
    monkeypatch.setattr(server,"MuseClient",Cliente)
    async def rodar():
        async with _client() as http:
            async def enviar(conv,i):
                resposta = await http.post("/v1/chat/completions",json=_body_new(conv,i,tools=False))
                assert resposta.status_code == 200
                r = resposta.json()
                assert r["choices"][0]["message"]["content"].strip() == "Resultado da conversa " + conv["label"] + "."
                u=r["usage"]
                assert u["total_tokens"] == u["prompt_tokens"]+u["completion_tokens"]
                assert u["estimated"] is True
                estimativas.append(u["total_tokens"])
            for i in range(100):
                await asyncio.gather(*(enviar(c,i) for c in convs))
            await _drain_bg()
    asyncio.run(rodar())
    print("SONDA",len(estimativas),"PICO",pico,"SESSOES",len(donos),"TOKENS_EST",sum(estimativas))
    assert len(estimativas)==600 and pico==len(donos)==6 and len(picos)==100
    assert not ativos and not server.state["pending_invokes"]
