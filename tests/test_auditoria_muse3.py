import asyncio
import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_recuperacao_estabilidade import TransportHarness, _reset, _chunk, _text_ev, _done_ev

frases = [
    "Auditoria somente leitura do muse-gateway 8fbe664 — vou verificar o dispositivo pareado e ler o código para mapear resiliência HTTP, streaming interrompido e risco de duplicação com linhas verificáveis.",
    "Auditoria somente leitura do turn_policy em 8fbe664 — vou ler o código e os testes no seu PC para mapear lacunas e falsos positivos com exemplos.",
    "Auditando o `server.py` do muse-gateway em modo somente leitura — verificando o dispositivo pareado e o contexto salvo antes de ler o arquivo.",
    "Vou ler o arquivo.",
]

@pytest.mark.parametrize("api", list(t._PATHS))
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("caso", ["m1","m2","m3","controle","prova","parcial","promessa"])
def test_publico(p0, api, stream, caso):
    bloqueado = caso in ("m1","m2","m3","controle")
    prompt = "Audite o código em modo somente leitura. Não altere nada." if bloqueado else "Leia o arquivo e rode os testes."
    body = t._request_p0(api, stream, prompt, ["read_file","run_tests"])
    async def step():
        parts,calls,reason,rid = t._public_p0(api,stream,await t._post_p0(api,body))
        return "".join(parts).strip(),calls,rid
    async def run():
        call = t._invoke_p0([("i1","read_file")])
        if bloqueado:
            texto = frases[["m1","m2","m3","controle"].index(caso)]
            p0.chat_script.append(t._text_events(texto)[:1]+call)
            saida,calls,_ = await step()
            assert not calls and not t.server.state["pending_invokes"]
            assert t.server.TURN_READ_ONLY_NOTE in saida
            assert saida == t.server.TURN_READ_ONLY_NOTE
        elif caso == "parcial":
            p0.chat_script.extend([t._text_events("Resultado par", "interrupted"),t._text_events("Resultado completo.")])
            assert (await step())[0] == "Resultado completo."
        else:
            p0.chat_script.append(call)
            texto,calls,rid = await step()
            assert calls == [("i1","read_file")]
            t._return_p0(api,body,texto,calls,rid,[("i1","Arquivo lido. Conteúdo: x = 1")])
            p0.continue_script.append(t._text_events("Rodei os testes. Todos os 12 testes passaram." if caso=="prova" else "Vou rodar os testes."))
            p0.chat_script.append(t._invoke_p0([("i2","run_tests")]))
            saida,calls,_ = await step()
            if caso == "prova":
                assert "12 testes passaram" not in saida
                # Bloqueio explícito por falta de evidência também é aceitável.
                if not calls:
                    assert "[gateway]" in saida
                    return
            assert calls == [("i2","run_tests")]
    asyncio.run(run())

def test_reset_ambiguo(tmp_path):
    from muse.client import MuseError
    commits = tmp_path / "recebidos.txt"
    h = TransportHarness([[_reset()],[_chunk(_text_ev("ok"),_done_ev())]], commit_file=commits)
    try:
        asyncio.run(h.collect_chat())
    except MuseError as exc:
        assert exc.kind == "outcome_unknown"
    assert commits.read_text(encoding="utf-8").splitlines() == ["/chat/stream"]
    assert len(h.sends) == 1
