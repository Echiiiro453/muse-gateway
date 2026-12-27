"""Contrato proposto. Use o adaptador simulado, sem credenciais reais."""
import asyncio
import json

import pytest
import server
from scripts import muse_facil
from test_turn_policy_repro import gateway_env, _text_events
from test_compaction_isolation import _http_client, _summary_body

MSG = "Encontrei um problema ao responder. Tente novamente."
VALIDO = "Resumo de teste. " + "A" * 35


def test_c01_config_v2_publica_e_seleciona_alias(tmp_path, monkeypatch):
    monkeypatch.delenv("MUSE_API_KEY", raising=False)
    cfg = muse_facil.config_for(2, tmp_path, 18081)
    models = cfg["providers"]["muse"]["models"]
    assert "muse" in models
    assert "muse-compaction" in models
    assert cfg["agents"]["compaction"]["model"] == "muse/muse-compaction"


def test_c02_sinal_explicito_sem_adivinhar_pela_conversa():
    for alias in ("muse-compaction", "muse-compact", "muse/muse-compaction"):
        assert server._compaction_signal({"model": alias})
    assert server._compaction_signal({"request_kind": "compaction"})
    assert not server._compaction_signal(_summary_body(signal=None))


def call(fake, text, stream=False, split=False):
    async def scenario():
        events = _text_events(text)
        if split:
            events[:1] = [_text_events(text[:19])[0], _text_events(text[19:])[0]]
        fake.chat_script.append(events)
        body = _summary_body(signal="model", stream=stream)
        body["messages"].insert(0, {"role": "system", "content":
            "Preserve exactly the following headings in order: ## Alpha, ## Beta."})
        async with _http_client() as http:
            return await http.post("/v1/chat/completions", json=body)
    return asyncio.run(scenario())


def test_c03_sem_segundo_formato_no_alias(gateway_env):
    response = call(gateway_env, "## Alpha\nTeste\n## Beta\nRevisar")
    assert response.status_code == 200
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert "## Alpha" in prompt and "## Beta" in prompt
    assert "Estruture o resumo com, nesta ordem" not in prompt


@pytest.mark.parametrize("stream,split", [(False, False), (True, True)])
def test_c04_erro_nao_vira_resumo(gateway_env, stream, split):
    server.state["metrics_history"] = []
    response = call(gateway_env, MSG, stream, split)
    assert len(gateway_env.recorded_chats) == 1
    if stream and response.status_code == 200:
        frames = [json.loads(line[5:].strip()) for line in response.text.splitlines()
                  if line.startswith("data:") and line[5:].strip() not in ("", "[DONE]")]
        assert any(f.get("error") for f in frames)
        assert not any(c.get("finish_reason") == "stop" or
                       c.get("delta", {}).get("content")
                       for f in frames for c in f.get("choices", []))
    else:
        assert response.status_code == 502
        assert response.json().get("error")
    hist = [r for r in server.state["metrics_history"] if r.get("ev") == "turn"]
    assert hist and hist[-1]["ok"] is False


@pytest.mark.parametrize("text", [VALIDO, "Exemplo de mensagem de erro: " + MSG])
def test_c05_sem_falso_positivo_por_tamanho_ou_citacao(gateway_env, text):
    assert len(VALIDO) == len(MSG) == 52
    body = {"model": "muse", "messages": [{"role": "user",
            "content": "Transcreva a frase de teste."}]}
    async def scenario():
        gateway_env.chat_script.append(_text_events(text))
        async with _http_client() as http:
            response = await http.post("/v1/chat/completions", json=body)
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == text
    asyncio.run(scenario())
