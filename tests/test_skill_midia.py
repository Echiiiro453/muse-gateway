"""Regressões offline. Copiar para tests/test_skill_midia.py e rodar via pytest."""
import asyncio
import json
import pytest
import server
from test_turn_policy_repro import (
    gateway_env, _invoke_events, _run_round, _tool_body, _text_events)
from test_media_proxy import media_env, VM_URL, _done, FakeReq

@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("final", ["Conferência concluída.", "12 testes passaram."])
def test_skill_ida_volta(gateway_env, stream, final, monkeypatch):
    monkeypatch.setenv("MUSE_TURN_POLICY", "on")
    async def rodar():
        args = {"name": "prova-muse"}
        fn = {"name": "skill", "description": "Carregar prova-muse",
              "parameters": {"type": "object", "properties": {"name": {"type": "string"}},
                             "required": ["name"]}}
        corpo = _tool_body(f"Carregue a skill prova-muse e responda apenas com a frase exata: {final}", stream=stream,
                           tools=[{"type": "function", "function": fn}])
        evento = _invoke_events("prova-1")
        evento[0]["payload"].update(command_id="skill", params_json=json.dumps(args))
        gateway_env.chat_script.append(evento)
        r, _ = await _run_round(corpo)
        assert r["calls"] == [{"id": "prova-1", "name": "skill", "arguments": args}]
        prova = "inicio-á" + (" instrução " * 600) + " fim-ç"
        corpo["messages"].extend([
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "prova-1", "type": "function", "function":
                 {"name": "skill", "arguments": json.dumps(args)}}]},
            {"role": "tool", "tool_call_id": "prova-1", "content": prova}])
        gateway_env.continue_script.append(_text_events(final))
        gateway_env.chat_script.append(_text_events("Uma segunda resposta não solicitada."))
        r, _ = await _run_round(corpo)
        assert len(gateway_env.recorded_continues) == 1
        assert gateway_env.recorded_continues[0]["invoke_results"] == [("prova-1", prova)]
        assert not server.state["pending_invokes"]
        assert len(gateway_env.recorded_chats) == 1, "Geração extra após resposta terminal"
        assert final == r["text"].strip()
    asyncio.run(rodar())

@pytest.mark.parametrize("fmt", ["url", "b64_json"])
@pytest.mark.parametrize("tipo", ["imagem", "video", "citacao",
                                  "contradicao_bucket", "recurso_imagem",
                                  "recurso_contraditorio", "recurso_ambiguo"])
def test_contrato_imagem(gateway_env, media_env, monkeypatch, fmt, tipo):
    monkeypatch.setitem(server.state, "media_proxy", True)
    class Req(FakeReq):
        headers = {}
        async def json(self):
            return {"prompt": "Gere uma imagem de um cubo", "response_format": fmt}
    downloads = {"n": 0}
    async def carregar(info):
        downloads["n"] += 1
        return b"fixture"
    monkeypatch.setattr(server, "_media_load", carregar)
    if tipo == "citacao":
        gateway_env.chat_script.append(_text_events(
            "Referência anterior: ![rascunho](https://example.invalid/media/rascunho.png)"))
    elif tipo == "contradicao_bucket":
        # review R8 (I13): o bucket de videos manda sobre o kind do item —
        # um item "image" dentro de data.videos nao vira imagem no Images.
        item = {"kind": "image", "mime": "image/webp", "label": "confusa",
                "variants": {"original": VM_URL}}
        evento = {"type": "event", "event": "delta.presentation", "payload":
                  {"kind": "video", "data": {"videos": [item]}}}
        gateway_env.chat_script.append([evento, _done()])
    elif tipo.startswith("recurso"):
        # review R8 (I13): variantes do fallback resources — legitima,
        # contradicao kind x mime e candidato ambiguo (sem kind e sem mime).
        ambiguo = tipo == "recurso_ambiguo"
        mime = "" if ambiguo else ("video/mp4" if tipo == "recurso_contraditorio"
                                   else "image/webp")
        res = {"kind": "" if ambiguo else "image", "mime_type": mime,
               "label": "rec",
               "metadata": json.dumps({"variants": {"original": VM_URL},
                                       "mime_type": mime})}
        gateway_env.chat_script.append([_done(resources=[res])])
    else:
        video = tipo == "video"
        item = {"mime": "video/mp4" if video else "image/webp", "label": tipo,
                "variants": {"original": VM_URL.replace(".webp", ".mp4") if video else VM_URL}}
        evento = {"type": "event", "event": "delta.presentation", "payload":
                  {"kind": "video" if video else "image", "data":
                   {"videos" if video else "images": [item]}}}
        gateway_env.chat_script.append([evento, _done()])
    resp = asyncio.run(server.oa_images(Req()))
    if tipo in ("imagem", "recurso_imagem"):
        assert isinstance(resp, dict) and len(resp["data"]) == 1
        assert resp["data"][0][fmt]
        assert downloads["n"] == (1 if fmt == "b64_json" else 0)
    else:
        assert getattr(resp, "status_code", None) == 502, "Sucesso sem imagem gerada"
        assert downloads["n"] == 0, "Origem rejeitada nao deve disparar download"

@pytest.mark.parametrize("stream", [False, True])
def test_chat_video_preserva_evento(gateway_env, media_env, monkeypatch, stream):
    monkeypatch.setitem(server.state, "media_proxy", True)
    item = {"mime": "video/mp4", "label": "video",
            "variants": {"original": VM_URL.replace(".webp", ".mp4")}}
    evento = {"type": "event", "event": "delta.presentation", "payload":
              {"kind": "video", "data": {"videos": [item]}}}
    gateway_env.chat_script.append([evento, evento, _done()])
    corpo = _tool_body("Crie um vídeo de um cubo", stream=stream, tools=[])
    r, _ = asyncio.run(_run_round(corpo))
    assert len(gateway_env.recorded_chats) == 1
    assert len(server.state["media_map"]) == 1
    token, meta = next(iter(server.state["media_map"].items()))
    assert meta["mime"] == "video/mp4"
    assert r["text"].count("/media/" + token) == 1
