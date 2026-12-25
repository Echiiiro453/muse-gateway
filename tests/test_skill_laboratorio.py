"""Laboratório de skills da missão Muse Gateway.

Prova de leitura integral de um SKILL.md de fixture: o executor (o próprio
teste) abre o arquivo e devolve o conteúdo como tool result; o gateway
transporta o resultado para o backend via invoke-result; um backend falso
"observador" responde SOMENTE pelo que realmente recebeu (nunca por script
de texto pronto), o que torna impossível êxito inventado.

Cobertura:
1. leitura integral com marcadores aleatórios por execução (nada do
   marcador existe antes da 1ª chamada; conteúdo chega idêntico ao arquivo);
2. controle negativo de truncamento (linha de controle removida -> detector
   nomeia o corte e o texto final nunca confirma o que não veio);
3. isolamento entre duas conversas usando a MESMA skill (conclusões fora de
   ordem, associação provada por invoke_id e session_id);
4. tamanhos de corpo (1/8/32/64/96 KiB exatos em bytes UTF-8) com registro
   chars vs bytes;
5. UTF-8 com acentos, emoji, CJK, CRLF e bloco de código;
6. URL markdown no resultado NÃO ativa mídia (media_map intocado);
7. erros controlados: nome inexistente e resultado vazio nunca viram entrega.

Zero rede, zero sleeps: o harness ScriptedMuseClient roda em memória.
"""

import asyncio
import json
import re
import secrets
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from test_turn_policy_repro import (  # noqa: E402
    ScriptedMuseClient,
    _invoke_events,
    _run_round,
    _text_events,
    _tool_body,
    gateway_env,
)

# ---------------------------------------------------------------------------
# Fixture SKILL.md (workspace temporário por teste via tmp_path)
# ---------------------------------------------------------------------------

# Modelo de leitura da missão: a pasta recebe o nome do front matter.
_MODELO_SKILL = """---
name: prova-muse
description: Confere a integridade de uma instrução longa de laboratório quando o usuário pede a prova de leitura.
---

# Prova de leitura

Localize as três linhas de controle deste documento.
Retorne um objeto JSON com as chaves inicio, meio e fim nessa ordem.
Use os valores encontrados literalmente. Se faltar uma linha, retorne o nome da linha ausente.

inicio = {{VALOR_INICIO}}

Trecho inicial da amostra. Preserve os acentos de “conexão”, “vídeo” e “ação”.

meio = {{VALOR_MEIO}}

Trecho final da amostra. Um resultado incompleto não é uma leitura confirmada.

fim = {{VALOR_FIM}}
"""

# Parágrafo Unicode de preenchimento: nunca cita valores das linhas de
# controle e mistura larguras de 1/3/4 bytes para chars != bytes.
_PREENCHIMENTO = (
    "Parágrafo de preenchimento do laboratório: acentos de conexão, vídeo e "
    "ação; trecho CJK 漢字テスト; símbolo alquímico 🜲; o preenchimento nunca "
    "cita valores de controle.\n\n"
)

_RE_LINHA_CONTROLE = re.compile(r"^(inicio|meio|fim) = (.*)$", re.MULTILINE)
_RE_URL_IMAGEM_MD = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")


def _marcadores():
    """Três marcadores aleatórios POR EXECUÇÃO (só existem no arquivo)."""
    return {chave: secrets.token_hex(8) for chave in ("inicio", "meio", "fim")}


def _montar_conteudo(marcadores, alvo_bytes=None):
    """Monta o conteúdo do SKILL.md no modelo da missão.

    Com alvo_bytes, intercala parágrafos Unicode de preenchimento nos vãos
    ENTRE as linhas de controle (e no fim do arquivo) e ajusta a cauda até o
    tamanho EXATO em bytes UTF-8: a composição final usa caracteres de
    largura conhecida (4 bytes emoji, 3 bytes CJK, 1 byte ASCII), então o
    ajuste nunca corta um caractere no meio nem toca nas linhas de controle.
    """
    texto = _MODELO_SKILL
    for chave, valor in marcadores.items():
        texto = texto.replace("{{VALOR_" + chave.upper() + "}}", valor)
    if alvo_bytes is None:
        return texto
    faltam = alvo_bytes - len(texto.encode("utf-8"))
    if faltam < 0:
        raise ValueError(f"alvo {alvo_bytes}B menor que o modelo base")
    # Vãos de intercalação: logo depois de cada linha de controle e o fim.
    cabeca_inicio = f"inicio = {marcadores['inicio']}\n\n"
    cabeca_meio = f"meio = {marcadores['meio']}\n\n"
    pontos = [
        texto.find(cabeca_inicio) + len(cabeca_inicio),
        texto.find(cabeca_meio) + len(cabeca_meio),
        len(texto),
    ]
    vez = 0
    # Cada inserção é "\n" + parágrafo: debita o tamanho COMPLETO da
    # inserção (o byte do \n conta), senão o alvo estoura N bytes.
    # ATENÇÃO: posições em `texto` são índices de CARACTERES — o deslocamento
    # dos pontos usa len() (chars); o orçamento faltam usa encode() (bytes).
    ins_bytes = len(("\n" + _PREENCHIMENTO).encode("utf-8"))
    while faltam >= ins_bytes:
        idx = pontos[vez % 3]
        insercao = "\n" + _PREENCHIMENTO
        texto = texto[:idx] + insercao + texto[idx:]
        # Todo ponto a partir de idx (incluindo o usado) avança o tamanho da
        # inserção EM CARACTERES; assim o próximo parágrafo do mesmo vão fica
        # depois dele, sem nunca cair dentro de uma linha de controle.
        pontos = [p + len(insercao) if p >= idx else p for p in pontos]
        faltam -= len(insercao.encode("utf-8"))
        vez += 1
    # Ajuste fino: completa os bytes restantes com larguras conhecidas.
    if faltam:
        prefixo = "\n"
        if faltam > len(prefixo.encode("utf-8")):
            texto += prefixo
            faltam -= len(prefixo.encode("utf-8"))
        cauda = []
        while faltam >= 4:
            cauda.append("🜲")
            faltam -= 4
        while faltam >= 3:
            cauda.append("漢")
            faltam -= 3
        cauda.append("x" * faltam)
        texto += "".join(cauda)
    assert len(texto.encode("utf-8")) == alvo_bytes
    return texto


def _criar_skill_prova(base, alvo_bytes=None):
    """Cria <base>/.opencode/skills/prova-muse/SKILL.md (pasta = nome do
    front matter) e devolve (caminho, marcadores)."""
    marcadores = _marcadores()
    pasta = Path(base) / ".opencode" / "skills" / "prova-muse"
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / "SKILL.md"
    conteudo = _montar_conteudo(marcadores, alvo_bytes=alvo_bytes)
    # Sanidade estrutural da fixture: as três linhas de controle chegam
    # inteiras (o gerador de preenchimento nunca pode dividir uma linha).
    assert detectar_corte(marcadores, conteudo) == []
    # Escrita em BYTES: write_text traduziria \n para \r\n no Windows e
    # quebraria os alvos de tamanho exato em bytes.
    caminho.write_bytes(conteudo.encode("utf-8"))
    assert caminho.read_bytes().decode("utf-8") == conteudo
    assert "name: prova-muse" in conteudo  # pasta == nome do front matter
    return caminho, marcadores


def detectar_corte(esperados, recebido):
    """Linhas de controle esperadas que NÃO chegaram no conteúdo recebido
    (ordem canônica inicio, meio, fim). [] significa leitura integral."""
    return [chave for chave in ("inicio", "meio", "fim")
            if f"{chave} = {esperados[chave]}" not in recebido]


def montar_resposta_de_marcadores(invoke_results):
    """Resposta construída SOMENTE do que o observador recebeu.

    Ecoa os valores das linhas de controle presentes (nunca inventa um
    marcador que não veio), aponta a linha ausente quando falta algo,
    transporta URLs markdown como TEXTO e, no erro/vazio, declara
    honestamente que nada foi confirmado.
    """
    partes = []
    for inv_id, conteudo in invoke_results:
        if not conteudo:
            partes.append(f"leitura de {inv_id}: resultado vazio recebido - "
                          "nada a confirmar")
            continue
        achados = dict(_RE_LINHA_CONTROLE.findall(conteudo))
        if not achados:
            partes.append(
                f"leitura de {inv_id}: nenhum marcador de controle no "
                f"resultado recebido ({len(conteudo)} caracteres) - "
                "leitura não confirmada")
            continue
        eco = [f"{chave}={achados[chave]}"
               for chave in ("inicio", "meio", "fim") if chave in achados]
        ausentes = [chave for chave in ("inicio", "meio", "fim")
                    if chave not in achados]
        if ausentes:
            eco.append("LINHA AUSENTE NO RESULTADO: " + ", ".join(ausentes))
        else:
            eco.append("leitura completa das três linhas de controle")
        urls = _RE_URL_IMAGEM_MD.findall(conteudo)
        if urls:
            eco.append("url recebida como texto: " + urls[0])
        partes.append(f"leitura de {inv_id}: " + " | ".join(eco))
    return "Observado no resultado da skill: " + " ; ".join(partes)


class ClienteObservador(ScriptedMuseClient):
    """Backend falso que responde SOMENTE pelo que realmente observou.

    Cada continue_turn registra o resultado recebido e monta o texto final
    a partir dele (montar_resposta_de_marcadores) — sem script pronto, não
    existe caminho para êxito inventado. O registro em recorded_continues
    repete o contrato da classe-base, que aqui é sobrescrito de propósito.
    """

    observado = []  # [[(invoke_id, conteudo), ...], ...] por chamada

    async def continue_turn(self, session_id, invoke_results, pre_text=""):
        ScriptedMuseClient.recorded_continues.append({
            "session_id": session_id,
            "invoke_results": list(invoke_results),
            "pre_text": pre_text,
        })
        ClienteObservador.observado.append(list(invoke_results))
        texto = montar_resposta_de_marcadores(invoke_results)
        for ev in _text_events(texto):
            yield ev


@pytest.fixture()
def observador(gateway_env, monkeypatch):
    """Ambiente do gateway + backend observador (monkeypatch restaurado
    pela própria fixture monkeypatch ao fim do teste)."""
    monkeypatch.setattr(server, "MuseClient", ClienteObservador)
    ClienteObservador.observado.clear()
    return ClienteObservador


def _ferramenta_skill():
    return {"type": "function", "function": {
        "name": "skill",
        "description": "Carrega a skill pedida pelo nome e devolve o texto "
                       "integral do arquivo",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string"}}, "required": ["name"]}}}


async def _rodada_invoke(corpo, invoke_id, args):
    """Rodada 1: o modelo pede a skill; o gateway encerra no invoke."""
    evento = _invoke_events(invoke_id)
    evento[0]["payload"].update(command_id="skill",
                                params_json=json.dumps(args))
    ScriptedMuseClient.chat_script.append(evento)
    r, _ = await _run_round(corpo)
    assert r["calls"] == [{"id": invoke_id, "name": "skill",
                           "arguments": args}]
    return r


async def _rodada_entrega(corpo, invoke_id, args, conteudo):
    """Rodada 2: o EXECUTOR (teste) devolve o conteúdo lido do arquivo como
    tool result; o observador responde só pelo que recebeu."""
    corpo["messages"].extend([
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": invoke_id, "type": "function",
             "function": {"name": "skill",
                          "arguments": json.dumps(args)}}]},
        {"role": "tool", "tool_call_id": invoke_id, "content": conteudo},
    ])
    return await _run_round(corpo)


async def _ciclo_skill(conteudo, invoke_id="prova-1", args=None, texto=""):
    """Rodada 1 + rodada 2 do padrão de rodada com skill (anexo B)."""
    args = args or {"name": "prova-muse"}
    corpo = _tool_body(texto or ("Carregue a skill prova-muse e confirme a "
                                 "leitura integral do arquivo."),
                       stream=False, tools=[_ferramenta_skill()])
    await _rodada_invoke(corpo, invoke_id, args)
    return await _rodada_entrega(corpo, invoke_id, args, conteudo)


# ---------------------------------------------------------------------------
# 1) Leitura integral com marcadores aleatórios
# ---------------------------------------------------------------------------

def test_leitura_integral_com_marcadores_aleatorios(observador, tmp_path):
    caminho, marcadores = _criar_skill_prova(tmp_path, alvo_bytes=2048)
    conteudo = caminho.read_text(encoding="utf-8")
    valores = list(marcadores.values())

    args = {"name": "prova-muse"}
    corpo = _tool_body("Carregue a skill prova-muse e confirme a leitura "
                       "integral do arquivo.",
                       stream=False, tools=[_ferramenta_skill()])

    async def rodar():
        await _rodada_invoke(corpo, "prova-1", args)
        # (a) Nenhum marcador existia antes da 1ª chamada: nem no prompt
        # efetivo nem no corpo OpenAI (tools/instruções/descrição).
        prompt_1 = ScriptedMuseClient.recorded_chats[0]["prompt"]
        for marcador in valores:
            assert marcador not in prompt_1
            assert marcador not in json.dumps(corpo)
        return await _rodada_entrega(corpo, "prova-1", args, conteudo)

    r, _ = asyncio.run(rodar())

    # (b) O invoke recebido pelo observador é o conteúdo integral,
    # IDÊNTICO ao arquivo (comparação de str completo).
    assert len(ClienteObservador.observado) == 1
    assert ClienteObservador.observado[0] == [("prova-1", conteudo)]
    # (c) O texto final ecoa inicio/meio/fim observados, nessa ordem.
    pos = [r["text"].find(marcadores[chave])
           for chave in ("inicio", "meio", "fim")]
    assert all(p >= 0 for p in pos)
    assert pos == sorted(pos)
    assert "leitura completa das três linhas de controle" in r["text"]
    # (d) 1 chat, 1 continue, zero pendências (nenhuma geração extra).
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert ScriptedMuseClient.recorded_continues[0]["invoke_results"] == \
        [("prova-1", conteudo)]
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1


# ---------------------------------------------------------------------------
# 2) Controle negativo: truncamento simulado do executor
# ---------------------------------------------------------------------------

def test_controle_negativo_truncamento(observador, tmp_path):
    caminho, marcadores = _criar_skill_prova(tmp_path, alvo_bytes=2048)
    conteudo = caminho.read_text(encoding="utf-8")

    # Controle positivo do detector: no conteúdo integral não há corte.
    assert detectar_corte(marcadores, conteudo) == []

    # O executor REMOVE a linha de controle final antes de devolver.
    linhas = conteudo.splitlines(keepends=True)
    cortado = "".join(l for l in linhas if not l.startswith("fim = "))
    assert f"fim = {marcadores['fim']}" not in cortado

    args = {"name": "prova-muse"}
    corpo = _tool_body("Carregue a skill prova-muse e confirme a leitura "
                       "integral do arquivo.",
                       stream=False, tools=[_ferramenta_skill()])

    async def rodar():
        await _rodada_invoke(corpo, "prova-1", args)
        return await _rodada_entrega(corpo, "prova-1", args, cortado)

    r, _ = asyncio.run(rodar())

    recebido = ClienteObservador.observado[0][0][1]
    assert recebido == cortado
    # O detector nomeia EXATAMENTE o corte.
    assert detectar_corte(marcadores, recebido) == ["fim"]
    # O texto final NUNCA contém o marcador de fim (nunca êxito inventado);
    # o observador aponta a linha ausente em vez de afirmar entrega.
    assert marcadores["fim"] not in r["text"]
    assert "LINHA AUSENTE NO RESULTADO: fim" in r["text"]
    assert marcadores["inicio"] in r["text"]
    assert marcadores["meio"] in r["text"]
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert ScriptedMuseClient.recorded_continues[0]["invoke_results"] == \
        [("prova-1", cortado)]
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1


# ---------------------------------------------------------------------------
# 3) Isolamento: duas conversas, mesma skill, conclusões fora de ordem
# ---------------------------------------------------------------------------

def test_isolamento_duas_conversas_mesma_skill(observador, tmp_path):
    caminho_a, marcadores_a = _criar_skill_prova(tmp_path / "conversa-a",
                                                 alvo_bytes=2048)
    caminho_b, marcadores_b = _criar_skill_prova(tmp_path / "conversa-b",
                                                 alvo_bytes=1024)
    conteudo_a = caminho_a.read_text(encoding="utf-8")
    conteudo_b = caminho_b.read_text(encoding="utf-8")
    # Corpos e marcadores DISTINTOS (tamanhos e valores aleatórios).
    assert len(conteudo_a) != len(conteudo_b)
    for chave in ("inicio", "meio", "fim"):
        assert marcadores_a[chave] != marcadores_b[chave]

    args = {"name": "prova-muse"}
    corpo_a = _tool_body("Conversa A: carregue a skill prova-muse e confira "
                         "a leitura integral do arquivo.",
                         stream=False, tools=[_ferramenta_skill()])
    corpo_b = _tool_body("Conversa B: carregue a skill prova-muse e confira "
                         "a leitura integral do arquivo.",
                         stream=False, tools=[_ferramenta_skill()])

    async def rodar():
        # Conversa A pede a skill (prova-1) e fica pendente...
        await _rodada_invoke(corpo_a, "prova-1", args)
        # ...conversa B pede a mesma skill (prova-2) enquanto A pendência.
        await _rodada_invoke(corpo_b, "prova-2", args)
        # Conclusões FORA de ordem: B conclui PRIMEIRO. O observador responde
        # por chamada (cada continue_turn recebe os próprios invoke_results),
        # então a ordem do script não pode cruzar os resultados; a associação
        # é provada pelos invoke_id distintos (prova-1 vs prova-2).
        r_b, _ = await _rodada_entrega(corpo_b, "prova-2", args, conteudo_b)
        r_a, _ = await _rodada_entrega(corpo_a, "prova-1", args, conteudo_a)
        return r_a, r_b

    r_a, r_b = asyncio.run(rodar())

    sid_a = ScriptedMuseClient.recorded_chats[0]["session_id"]
    sid_b = ScriptedMuseClient.recorded_chats[1]["session_id"]
    cont = ScriptedMuseClient.recorded_continues
    assert len(cont) == 2
    # Primeira conclusão = B (fora de ordem): recebeu SOMENTE o resultado B.
    assert cont[0]["invoke_results"] == [("prova-2", conteudo_b)]
    assert cont[0]["session_id"] == sid_b
    # Segunda conclusão = A: recebeu SOMENTE o resultado A.
    assert cont[1]["invoke_results"] == [("prova-1", conteudo_a)]
    assert cont[1]["session_id"] == sid_a
    assert ClienteObservador.observado[0] == [("prova-2", conteudo_b)]
    assert ClienteObservador.observado[1] == [("prova-1", conteudo_a)]
    # Nada cruzado: texto de B só tem marcadores/id de B; texto de A só de A.
    assert "leitura de prova-2" in r_b["text"]
    assert "prova-1" not in r_b["text"]
    for chave in ("inicio", "meio", "fim"):
        assert marcadores_b[chave] in r_b["text"]
        assert marcadores_a[chave] not in r_b["text"]
    assert "leitura de prova-1" in r_a["text"]
    assert "prova-2" not in r_a["text"]
    for chave in ("inicio", "meio", "fim"):
        assert marcadores_a[chave] in r_a["text"]
        assert marcadores_b[chave] not in r_a["text"]
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 2


# ---------------------------------------------------------------------------
# 4) Tamanhos de corpo exatos em bytes (probe de truncamento do gateway)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kib", [1, 8, 32, 64, 96])
def test_tamanhos_corpo(observador, tmp_path, kib):
    alvo = kib * 1024
    caminho, marcadores = _criar_skill_prova(tmp_path, alvo_bytes=alvo)
    conteudo = caminho.read_text(encoding="utf-8")

    r, _ = asyncio.run(_ciclo_skill(conteudo))

    recebido = ClienteObservador.observado[0][0][1]
    if recebido != conteudo:
        # Probe (comportamento real): só aceitável se o gateway sinalizou
        # truncamento/erro de forma EXPLÍCITA — nunca êxito inventado.
        explicito = bool(r.get("truncated") or r.get("incomplete"))
        pytest.fail(
            f"resultado divergiu do arquivo em {kib} KiB "
            f"(recebidos {len(recebido)} chars de {len(conteudo)}); "
            f"truncamento/erro explícito no gateway: {explicito}")
    # COMPORTAMENTO REAL OBSERVADO (probe executado nesta suíte): o gateway
    # NÃO trunca tool result em nenhum tamanho testado — até 96 KiB o
    # conteúdo cruza extract_tool_results -> pending -> continue_turn sem
    # recorte. Asserção de integridade integral nas 5 sizes; o relatório
    # registra "sem truncamento no gateway".
    assert recebido == conteudo
    bytes_recebidos = len(recebido.encode("utf-8"))
    assert bytes_recebidos == alvo  # o tamanho EXATO em bytes chegou ao backend
    chars = len(recebido)
    # Registro chars vs bytes (o preenchimento Unicode faz chars < bytes).
    print(f"[tamanhos] alvo={alvo}B chars={chars} bytes={bytes_recebidos}")
    assert chars <= bytes_recebidos
    assert bytes_recebidos - chars > 0, \
        "preenchimento multi-byte esperado (chars != bytes)"
    for marcador in marcadores.values():
        assert marcador in r["text"]
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1


# ---------------------------------------------------------------------------
# 5) UTF-8: acentos, emoji, CJK, CRLF e bloco de código
# ---------------------------------------------------------------------------

def test_utf8_crlf_emoji_cjk_codigo(observador, tmp_path):
    caminho, marcadores = _criar_skill_prova(tmp_path)
    extra = (
        "\r\nSeção de transporte: conexão, vídeo e ação acentuados.\r\n"
        "Símbolo alquímico 🜲 e ideogramas 漢字テスト na mesma linha.\r\n"
        "\r\n```python\r\nprint(\"conexão 🜲 漢字\")  # código com backticks\r\n"
        "```\r\n"
    )
    texto = caminho.read_bytes().decode("utf-8") + extra
    caminho.write_bytes(texto.encode("utf-8"))
    assert b"\r\n" in caminho.read_bytes()

    # Leitura real SEM tradução de quebras: read_text clássico usaria
    # universal newlines do Python e normalizaria CRLF->LF ANTES do gateway,
    # o que esconderia o CRLF desta prova. open(newline="") devolve a string
    # exatamente como gravada no arquivo.
    with open(caminho, "r", encoding="utf-8", newline="") as fh:
        conteudo = fh.read()
    assert "\r\n" in conteudo
    assert "🜲" in conteudo and "漢字" in conteudo and "```" in conteudo

    r, _ = asyncio.run(_ciclo_skill(conteudo))

    recebido = ClienteObservador.observado[0][0][1]
    # Integridade str completo: char a char, incluindo CRLF, emoji, CJK e
    # o bloco de código com backticks.
    assert recebido == conteudo
    assert "\r\n" in recebido
    assert "🜲" in recebido and "漢字" in recebido
    assert "```python" in recebido
    bytes_recebidos = len(recebido.encode("utf-8"))
    assert bytes_recebidos == len(caminho.read_bytes())
    print(f"[utf8] chars={len(recebido)} bytes={bytes_recebidos}")
    for marcador in marcadores.values():
        assert marcador in r["text"]
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1


# ---------------------------------------------------------------------------
# 6) URL markdown no resultado NÃO ativa mídia
# ---------------------------------------------------------------------------

def test_resultado_com_url_markdown_nao_ativa_midia(observador, tmp_path):
    caminho, marcadores = _criar_skill_prova(tmp_path)
    texto = caminho.read_bytes().decode("utf-8") + (
        "\nReferência transportada como texto puro: "
        "![exemplo](https://example.invalid/x.png)\n")
    caminho.write_bytes(texto.encode("utf-8"))
    conteudo = caminho.read_text(encoding="utf-8")

    r, _ = asyncio.run(_ciclo_skill(conteudo))

    recebido = ClienteObservador.observado[0][0][1]
    assert recebido == conteudo
    # A URL chega ao texto final COMO TEXTO (eco honesto do observador).
    assert "https://example.invalid/x.png" in r["text"]
    # Nenhuma mídia foi gerada: media_map vazio/inexistente e nenhuma
    # reescrita para o proxy /media/ no texto final.
    assert not server.state.get("media_map")
    assert "/media/" not in r["text"]
    for marcador in marcadores.values():
        assert marcador in r["text"]
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1


# ---------------------------------------------------------------------------
# 7) Erros controlados: nome inexistente e resultado vazio
# ---------------------------------------------------------------------------

def test_nome_nao_encontrado(observador, tmp_path):
    args = {"name": "inexistente"}
    corpo = _tool_body("Carregue a skill inexistente e confirme a leitura.",
                       stream=False, tools=[_ferramenta_skill()])
    # A fixture executor devolve um erro controlado, UMA vez.
    erro = ("[gateway-skill] skill 'inexistente' não encontrada em "
            ".opencode/skills (nenhuma pasta corresponde ao nome).")

    async def rodar():
        await _rodada_invoke(corpo, "prova-1", args)
        return await _rodada_entrega(corpo, "prova-1", args, erro)

    r, _ = asyncio.run(rodar())

    # O erro chegou ao observador UMA vez e não gerou nova tentativa.
    assert len(ClienteObservador.observado) == 1
    assert ClienteObservador.observado[0] == [("prova-1", erro)]
    assert len(ScriptedMuseClient.recorded_chats) == 1
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert not r.get("calls"), "nenhuma segunda tentativa de invoke"
    assert not server.state["pending_invokes"]
    # Texto honesto: declara o que veio, não afirma entrega.
    assert "nenhum marcador de controle" in r["text"]
    assert "leitura não confirmada" in r["text"]
    assert "leitura completa das três linhas" not in r["text"]


def test_resultado_vazio_nao_e_entrega(observador, tmp_path):
    args = {"name": "prova-muse"}
    corpo = _tool_body("Carregue a skill prova-muse e confirme a leitura "
                       "integral do arquivo.",
                       stream=False, tools=[_ferramenta_skill()])

    async def rodar():
        await _rodada_invoke(corpo, "prova-1", args)
        # O executor devolve string vazia (leitura sem conteúdo).
        return await _rodada_entrega(corpo, "prova-1", args, "")

    r, _ = asyncio.run(rodar())

    # O vazio cruzou a pipeline intacto (a string "" chega ao observador).
    assert len(ClienteObservador.observado) == 1
    assert ClienteObservador.observado[0] == [("prova-1", "")]
    assert len(ScriptedMuseClient.recorded_continues) == 1
    assert ScriptedMuseClient.recorded_continues[0]["invoke_results"] == \
        [("prova-1", "")]
    # Sem exceção 500 (a rodada completou) e sem afirmação de entrega.
    assert "resultado vazio recebido" in r["text"]
    assert "leitura completa das três linhas" not in r["text"]
    assert not r.get("calls")
    assert not server.state["pending_invokes"]
    assert len(ScriptedMuseClient.recorded_chats) == 1
