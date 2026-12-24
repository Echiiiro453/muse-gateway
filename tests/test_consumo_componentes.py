"""Perfis reprodutíveis de consumo estimado; não são faturamento do backend."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402


def _profile(n, selected=False, repeat=False):
    descriptions = [
        f"skill_{i}: orientações para tarefa_{i} com critérios e evidências "
        "obrigatórias que não podem ser omitidas."
        for i in range(n)
    ]
    catalogue = "\n".join(descriptions)
    selected_body = ("SKILL SELECIONADA: preservar verificações, "
                     "estado e evidências de execução. " * 8) if selected else ""
    system = "Regra fixa: verificar antes de concluir.\n" + catalogue
    if selected_body:
        system += "\n" + selected_body
        if repeat:
            system += "\n" + selected_body
    body = {
        "model": "muse",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "Histórico: pedido anterior confirmado."},
            {"role": "assistant", "content": "Evidência: conclusão anterior."},
            {"role": "user", "content": "Execute a tarefa atual e confira evidências."},
        ],
        "tools": [{"type": "function", "function": {
            "name": "provar", "description": "Registra evidências do resultado",
            "parameters": {"type": "object", "properties": {
                "status": {"type": "string"}}, "required": ["status"]}}}],
    }
    prompt, tools, items = asyncio.run(server.build_prompt(body, "openai"))
    return {
        "prompt": prompt, "tokens": server._input_usage_estimate(prompt, tools, items),
        "fixed_tokens": server.estimate_tokens("Regra fixa: verificar antes de concluir."),
        "catalogue_tokens": server.estimate_tokens(catalogue),
        "selected_tokens": server.estimate_tokens(selected_body),
        "tools_tokens": server._estimate_json_tokens(
            server.bridge.commands_from_tools(tools)),
        "media_bytes": 0,
    }


def test_catalogo_nao_exige_carregar_todos_os_corpos():
    profiles = {n: _profile(n) for n in (0, 1, 10, 50)}
    assert [profiles[n]["tokens"] for n in (0, 1, 10, 50)] == sorted(
        profiles[n]["tokens"] for n in (0, 1, 10, 50))
    assert profiles[50]["tokens"] > profiles[10]["tokens"] > profiles[1]["tokens"]
    assert all(p["fixed_tokens"] > 0 and p["tools_tokens"] > 0
               and p["media_bytes"] == 0 for p in profiles.values())
    one_body = _profile(50, selected=True)
    repeated = _profile(50, selected=True, repeat=True)
    assert one_body["tokens"] > profiles[50]["tokens"]
    assert repeated["tokens"] > one_body["tokens"]
    assert repeated["selected_tokens"] == one_body["selected_tokens"]
    assert "SKILL SELECIONADA" in one_body["prompt"]
    assert one_body["prompt"].count("SKILL SELECIONADA") == 8
    assert repeated["prompt"].count("SKILL SELECIONADA") == 16


def test_usage_por_segmento_nao_e_consumo_reportado_pelo_provedor():
    profile = _profile(1, selected=True)
    text = "Resposta demonstrável."
    usage = server._usage_openai({"input_tokens": profile["tokens"]}, text, [])
    assert usage["estimated"] is True
    assert usage["total_tokens"] == (usage["prompt_tokens"]
                                     + usage["completion_tokens"])
    assert usage["completion_tokens"] == server.estimate_tokens(text)
    assert "cost" not in usage


def test_bytes_binarios_nao_viram_tokens_de_base64():
    prompt = "Descreva a imagem entregue."
    small = [{"type": "image", "filename": "amostra.png",
              "mime_type": "image/png", "data_base64": "A" * 400}]
    large = [{**small[0], "data_base64": "A" * 400_000}]
    assert server._attachment_usage_repr(small)[0]["bytes"] == 300
    assert server._attachment_usage_repr(large)[0]["bytes"] == 300_000
    assert 0 <= (server._input_usage_estimate(prompt, items=large)
                 - server._input_usage_estimate(prompt, items=small)) <= 2
    assert server._input_usage_estimate(prompt, items=large) < 200
