"""Testes de regressão do ToolCallFilter, do _PREAMBLE_RE e do gatilho
de nudge de server.py.

Bug que motivou estes testes (14/12/2026): ToolCallFilter.feed() recebeu
um relatório INTEIRO (1315 chars) numa única chamada em mode="hold"; o
check ``MARKER in low`` varreu o texto todo e, como o relatório citava
"toolcall:" em qualquer posição, o filtro virou "suppress" -> feed()
devolveu "" E flush() devolveu "" -> perda total e silenciosa do
relatório. O fix: no caminho de entrega do nudge (run_chat_round), o
texto final NÃO passa mais pelo filtro. O teste (b) documenta o
comportamento perigoso do filtro para que ninguém o reintroduza ali.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import (MARKER, ToolCallFilter, _PREAMBLE_RE,
                    _presentation_markdown)  # noqa: E402
# ---------------------------------------------------------------------
# Media attachment (probe RAW 16/12): delta.presentation -> markdown.
# O anexo vem em payload.data.images[]/videos[] com variants.original.

def _presentation(images=None, videos=None):
    data = {}
    if images:
        data["images"] = images
    if videos:
        data["videos"] = videos
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "image" if images else "video",
                        "display_text": "Gato laranja (na mesa)",
                        "data": data}}


def test_presentation_imagem_vira_markdown():
    ev = _presentation(images=[{"label": "Gato laranja (na mesa)",
                                "mime": "image/webp",
                                "byte_len": 728504,
                                "width": 1408, "height": 1760,
                                "missing": False,
                                "publication_id": "pub-1",
                                "variants": {"original":
                                             "https://vm.metaaivm.com/media/raw/x.webp"}}])
    md = _presentation_markdown(ev)
    assert md == "![Gato laranja \\(na mesa\\)](https://vm.metaaivm.com/media/raw/x.webp)"


def test_presentation_video_vira_markdown():
    ev = _presentation(videos=[{"label": "clipe agua",
                                "mime": "video/mp4",
                                "byte_len": 12608095,
                                "duration_ms": 5000,
                                "missing": False,
                                "publication_id": "pub-2",
                                "variants": {"original":
                                             "https://vm.metaaivm.com/media/raw/v.mp4"}}])
    md = _presentation_markdown(ev)
    assert "![clipe agua](https://vm.metaaivm.com/media/raw/v.mp4)" == md


def test_presentation_sem_variants_nao_explode():
    ev = _presentation(images=[{"label": "x", "missing": True}])
    assert _presentation_markdown(ev) == ""
    assert _presentation_markdown({"type": "event",
                                   "event": "delta.presentation",
                                   "payload": {}}) == ""


def test_presentation_multiplas_imagens():
    ev = _presentation(images=[
        {"label": "a", "variants": {"original": "https://v/1.webp"}},
        {"label": "b", "variants": {"original": "https://v/2.webp"}}])
    md = _presentation_markdown(ev)
    assert "![a](https://v/1.webp)" in md and "![b](https://v/2.webp)" in md
    assert "\n\n" in md


def _texto(prefixo: str, total: int, enchimento: str = "x") -> str:
    """Texto sintético com exatamente ``total`` chars, começando com prefixo."""
    assert len(prefixo) <= total
    return prefixo + enchimento * (total - len(prefixo))


def _deve_disparar_nudge(full: str) -> bool:
    """Réplica da expressão do gatilho em run_chat_round (server.py ~923):

        len(full) < 250 or (len(full) < 400 and _PREAMBLE_RE.search(full[:120]))

    (as condições ``not calls`` e ``not await _client_gone(request)`` são
    de contexto da rodada, não da expressão de tamanho/preâmbulo.)
    """
    return len(full) < 250 or (
        len(full) < 400 and bool(_PREAMBLE_RE.search(full[:120]))
    )


# ---------- _nudge_delivery (dedup contra texto ja streamado) ----------
#
# Bug 14/12: continuacao pos-tool streamou 171 chars (resposta final
# legitima), o gatilho por tamanho (<250) disparou o nudge, o TURN_NUDGE
# mandou o modelo REPETIR o resultado e a entrega emitia "\n\n" + best —
# o cliente SSE recebia a resposta 2x, identica, back to back.


def test_d_nudge_repetiu_texto_streamado_retorna_skip():
    from server import _nudge_delivery

    full = "Corrigido em calc.py: media(7, 8) -> 7.5"
    modo, emitir = _nudge_delivery(full, "  " + full + "  ")
    assert modo == "skip"
    assert emitir == ""


def test_e_nudge_estendeu_texto_streamado_retorna_sufixo():
    from server import _nudge_delivery

    full = "Corrigido: media(7, 8) = 7.5"
    best = full + "\n\nVerificado em calc.py."
    modo, emitir = _nudge_delivery(full, best)
    assert modo == "suffix"
    assert emitir == "\n\nVerificado em calc.py."


def test_f_nudge_conteudo_novo_retorna_replace_com_separador():
    from server import _nudge_delivery

    modo, emitir = _nudge_delivery("vou verificar...", "Resultado: 7.5")
    assert modo == "replace"
    assert emitir == "\n\nResultado: 7.5"


def test_g_full_vazio_retorna_replace_sem_separador():
    from server import _nudge_delivery

    modo, emitir = _nudge_delivery("", "Resultado: 7.5")
    assert modo == "replace"
    assert emitir == "Resultado: 7.5"  # nada streamado: sem "\n\n" na frente


def test_h_preambulo_reemitido_com_variacao_retorna_sufixo():
    # dogfood muse (s3): o nudge re-emitu o preambulo com pequena variacao
    # no inicio ("Claro! Vou ler...") e o cliente via o preambulo 2x
    from server import _nudge_delivery

    f = "Vou ler o calc.py e executar o teste da media(3,4) em paralelo."
    best = ("Claro! " + f + "\n\nResultado: media(3,4) = 3.5")
    modo, emitir = _nudge_delivery(f, best)
    assert modo == "suffix"
    assert emitir == "\n\nResultado: media(3,4) = 3.5"


def test_i_texto_curto_nao_cai_no_fuzzy():
    from server import _nudge_delivery

    # f curto (< 30 chars) ocorrendo no MEIO do best NAO pode cortar;
    # (se fosse prefixo, startswith ja teria coberto — caso legitimo)
    modo, emitir = _nudge_delivery(
        "Ok.", "Tudo certo. Ok, segue o relatorio: " + "x" * 50)
    assert modo == "replace"
    assert emitir.startswith("\n\n")


# ---------- ToolCallFilter ----------


def test_a_relatorio_normal_500_chars_uma_chamada_retorna_inteiro():
    texto = _texto("Relatório final: tudo certo. ", 500, "a")
    assert MARKER not in texto.lower()
    flt = ToolCallFilter()
    assert flt.feed(texto) == texto
    assert flt.mode == "pass"
    # em modo pass, os próximos chunks passam direto
    assert flt.feed("continuação") == "continuação"
    assert flt.flush() == ""


def test_b_toolcall_no_meio_suprime_tudo_feed_e_flush():
    # REGRESSÃO: é exatamente o comportamento que apagou o relatório de
    # 1315 chars. Se este teste um dia falhar porque o filtro ficou
    # "esperto", ótimo — mas até lá, o nudge NÃO pode usar o filtro.
    meio = " citando toolcall: no meio do relatório "
    texto = _texto("Relatório final detalhado. ", 600, "a") + meio
    texto = _texto(texto, 1315, "b")
    assert len(texto) == 1315
    assert MARKER in texto.lower()
    flt = ToolCallFilter()
    assert flt.feed(texto) == ""
    assert flt.mode == "suppress"
    assert flt.flush() == ""
    # e continua suprimindo qualquer chunk seguinte
    assert flt.feed("mais texto") == ""
    assert flt.flush() == ""


def test_c_streaming_incremental_hold_acumula_e_libera():
    # "t" ainda pode virar "toolcall:", então segura (hold); quando o
    # acumulado deixa de ser prefixo do marker, libera tudo de uma vez.
    flt = ToolCallFilter()
    assert flt.feed("t") == ""
    assert flt.mode == "hold"
    assert flt.feed("exto normal chegando") == "texto normal chegando"
    assert flt.mode == "pass"


def test_c2_preambulo_vou_nao_fica_em_hold():
    # Documenta o comportamento real: "Vou " não é prefixo de
    # "toolcall:", então o filtro NÃO segura — passa na primeira chamada.
    # (Quem segura preâmbulo é o gatilho de nudge, não o filtro.)
    flt = ToolCallFilter()
    assert flt.feed("Vou ") == "Vou "
    assert flt.mode == "pass"
    assert flt.feed("ler o arquivo") == "ler o arquivo"


def test_d_flush_em_hold_devolve_buffer_pendente():
    flt = ToolCallFilter()
    assert flt.feed("to") == ""  # ainda pode virar "toolcall:"
    assert flt.mode == "hold"
    assert flt.flush() == "to"  # texto curto não se perde no flush
    assert flt.flush() == ""  # buffer já drenado


def test_d2_flush_so_espacos_devolve_espacos():
    flt = ToolCallFilter()
    assert flt.feed("   ") == ""
    assert flt.flush() == "   "


# ---------- _PREAMBLE_RE ----------


@pytest.mark.parametrize(
    "texto",
    [
        "Vou ler o arquivo",
        "Lendo o proto.py",
        "Vou verificar os dispositivos",
    ],
)
def test_e_preamble_re_casa_anuncios(texto):
    assert _PREAMBLE_RE.search(texto[:120])


def test_e2_preamble_re_nao_casa_o_readme_veio():
    # Limitação real documentada: anúncio com abertura imprevisível não
    # casa a regex — é por isso que o gatilho base é tamanho (< 250),
    # e a regex só estende a faixa até 400 chars.
    assert not _PREAMBLE_RE.search("O README veio truncado"[:120])


@pytest.mark.parametrize(
    "texto",
    [
        "SENHA-SECRETA-ALFA-777",
        _texto("Relatório final: análise completa dos resultados. ", 500, "a"),
    ],
)
def test_f_preamble_re_nao_casa_resposta_legitima(texto):
    assert not _PREAMBLE_RE.search(texto[:120])


# ---------- gatilho do nudge ----------


def test_g1_full_vazio_dispara():
    assert _deve_disparar_nudge("") is True


def test_g2_resposta_curta_41_chars_dispara_falso_positivo_aceito():
    full = _texto("Resposta curta já entregue. ", 41)
    assert len(full) == 41
    # falso-positivo aceito: o TURN_NUDGE pede repetir o já entregue
    assert _deve_disparar_nudge(full) is True


def test_g3_preambulo_112_chars_dispara():
    full = _texto("Vou ler o arquivo e já retorno com o relatório. ", 112)
    assert len(full) == 112
    assert _deve_disparar_nudge(full) is True


def test_g4_relatorio_500_chars_nao_dispara():
    full = _texto("Relatório final: análise completa. ", 500, "a")
    assert len(full) == 500
    assert _deve_disparar_nudge(full) is False


def test_g5_300_chars_com_vou_ler_dispara_regex_estende():
    full = _texto("Vou ler o arquivo com calma e conferir cada trecho. ", 300)
    assert len(full) == 300
    assert _deve_disparar_nudge(full) is True


def test_g6_300_chars_sem_preambulo_nao_dispara():
    full = _texto("Relatório parcial com conteúdo de verdade. ", 300, "a")
    assert len(full) == 300
    assert _deve_disparar_nudge(full) is False


def test_g7_500_chars_com_vou_nao_dispara_regex_para_em_400():
    full = _texto("Vou entregar o relatório completo a seguir. ", 500, "a")
    assert len(full) == 500
    assert _deve_disparar_nudge(full) is False


# ---------------------------------------------------------------------
# chat_events: separador de message_id (bb92e59) + fixes do review gemini
# (media 3/7): markdown com \n\n se texto imediatamente antes; chunk
# vazio da msg 1 nao apaga prev_had_text. Fake client + fake request.

import asyncio


class _FakeReq:
    async def is_disconnected(self):
        return False


class _FakeClient:
    def __init__(self, events):
        self._events = events

    async def chat(self, session_id, prompt, items=None):
        for ev in self._events:
            yield ev

    async def _cancel_chat(self, session_id):
        pass


def _ta(text, mid=None):
    p = {"text": text}
    if mid:
        p["message_id"] = mid
    return {"type": "event", "event": "delta.text_append", "payload": p}


def _pres():
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": "image", "data": {"images": [{
                "label": "img", "variants": {
                    "original": "https://v/x.webp"}}]}}}


async def _run(events):
    from server import chat_events
    c = _FakeClient(events)
    got = []
    agen = chat_events(_FakeReq(), c, "prompt", idle=0,
                       session_id="sid-a")
    async for kind, ev in agen:
        if kind == "event" and ev.get("event") == "delta.text_append":
            got.append(ev["payload"]["text"])
    return got


def test_chat_events_separador_na_troca_de_message_id():
    got = asyncio.run(_run([
        _ta("Gerando a imagem.", mid="m1"),
        _ta("Pronto, gerei.", mid="m2"),
    ]))
    assert got == ["Gerando a imagem.", "\n\nPronto, gerei."]


def test_chat_events_markdown_colado_ganha_separador():
    # media 3: presentation logo apos o texto final — sem o fix o
    # markdown sairia "gerei a imagem.[https://...]"
    got = asyncio.run(_run([
        _ta("Gerando.", mid="m1"),
        _ta("Pronto, gerei a imagem.", mid="m2"),
        _pres(),
    ]))
    assert got[-1] == "\n\n![img](https://v/x.webp)"
    assert got[-2] == "\n\nPronto, gerei a imagem."


def test_chat_events_markdown_sem_separador_se_texto_ja_termina_nl():
    # muse termina o transcript final com \n\n (probe 16/12) — injetar
    # mais daria linha em branco dupla antes do markdown
    got = asyncio.run(_run([
        _ta("Pronto, gerei a imagem.\n\n", mid="m2"),
        _pres(),
    ]))
    assert got == ["Pronto, gerei a imagem.\n\n",
                   "![img](https://v/x.webp)"]


def test_chat_events_separador_pulado_se_msg_anterior_termina_nl():
    got = asyncio.run(_run([
        _ta("Gerando.\n\n", mid="m1"),
        _ta("Pronto.", mid="m2"),
    ]))
    assert got == ["Gerando.\n\n", "Pronto."]


def test_chat_events_chunk_vazio_nao_apaga_prev_had_text():
    # media 7: text_append vazio da msg 1 no mesmo mid nao pode fazer a
    # msg 2 vir sem separador
    got = asyncio.run(_run([
        _ta("abc", mid="m1"),
        _ta("", mid="m1"),
        _ta("Pronto.", mid="m2"),
    ]))
    assert got == ["abc", "", "\n\nPronto."]


def test_chat_events_chunk_vazio_nao_apaga_prev_end_nl():
    # gemini 2a rodada: "Gerando.\n\n" + chunk vazio do mesmo mid nao
    # pode devolver prev_end_nl pra False (separador duplicaria a quebra)
    got = asyncio.run(_run([
        _ta("Gerando.\n\n", mid="m1"),
        _ta("", mid="m1"),
        _ta("Pronto.", mid="m2"),
    ]))
    assert got == ["Gerando.\n\n", "", "Pronto."]


def test_chat_events_markdown_sem_texto_antes_sem_separador():
    got = asyncio.run(_run([_pres()]))
    assert got == ["![img](https://v/x.webp)"]


def test_presentation_images_e_videos_juntos():
    # baixa 8: `or` short-circuit perdia os videos quando havia images
    ev = {"type": "event", "event": "delta.presentation",
          "payload": {"kind": "mixed", "data": {
              "images": [{"label": "a", "variants": {
                  "original": "https://v/1.webp"}}],
              "videos": [{"label": "b", "variants": {
                  "original": "https://v/2.mp4"}}]}}}
    md = _presentation_markdown(ev)
    assert "![a](https://v/1.webp)" in md
    assert "![b](https://v/2.mp4)" in md


# ---------------------------------------------------------------------
# Fixes do review muse (M4 hardening do markdown, BAIXA separador).

def test_chat_events_markdown_dedup_mesma_url():
    # muse M4: presentation reemitida (duas subscriptions, payload
    # byte-diferente escapando do seen do client) nao duplica o anexo
    got = asyncio.run(_run([_pres(), _pres()]))
    assert got == ["![img](https://v/x.webp)"]


def test_chat_events_texto_apos_markdown_mesmo_mid_nao_colar():
    # muse BAIXA: texto real com o MESMO mid depois do markdown (synthetic
    # nao tem mid) sai colado ("![..](url)Pronto") sem prev_md
    got = asyncio.run(_run([
        _ta("Veja:", mid="m1"),
        _pres(),
        _ta("Pronto.", mid="m1"),
    ]))
    assert got == ["Veja:", "\n\n![img](https://v/x.webp)", "\n\nPronto."]


def test_chat_events_pendencia_sobrevive_chunk_vazio_de_msg_nova():
    # muse BAIXA: msg nova comecando com chunk vazio nao perde o
    # separador do 1o chunk nao-vazio
    got = asyncio.run(_run([
        _ta("abc", mid="m1"),
        _ta("", mid="m2"),
        _ta("Pronto", mid="m2"),
    ]))
    assert got == ["abc", "", "\n\nPronto"]


def test_presentation_markdown_shape_inesperado_nao_explode():
    # muse M4: data como string, variants como string, items como dict
    assert _presentation_markdown({"type": "event",
                                   "event": "delta.presentation",
                                   "payload": {"data": "lixo"}}) == ""
    assert _presentation_markdown({"type": "event",
                                   "event": "delta.presentation",
                                   "payload": {"data": {"images": {
                                       "a": 1}}}}) == ""
    assert _presentation_markdown({"type": "event",
                                   "event": "delta.presentation",
                                   "payload": {"data": {"images": [{
                                       "label": "x",
                                       "variants": "lixo"}]}}}) == ""


def test_presentation_markdown_url_com_espaco_e_parentese():
    # muse M4: URL com espaco/parentese quebra markdown inline — vai
    # envolta em <...> (CommonMark)
    ev = {"type": "event", "event": "delta.presentation",
          "payload": {"data": {"images": [{
              "label": "a", "variants": {
                  "original": "https://v/x (1).webp"}}]}}}
    md = _presentation_markdown(ev)
    assert "![a](<https://v/x (1).webp>)" == md


def test_presentation_markdown_dedup_com_seen():
    ev = _pres()
    seen = set()
    assert _presentation_markdown(ev, seen=seen) == \
        "![img](https://v/x.webp)"
    assert _presentation_markdown(ev, seen=seen) == ""  # repetida: nada


def test_chat_events_texto_comecando_com_nl_nao_recebe_injecao():
    # gemini baixa 5: texto que ja comeca com \n — injetar \n\n daria
    # quebra dupla/tripla
    got = asyncio.run(_run([
        _ta("Gerando.", mid="m1"),
        _ta("\nPronto.", mid="m2"),
    ]))
    assert got == ["Gerando.", "\nPronto."]


def test_chat_events_duas_presentations_urls_diferentes_separadas():
    def pres(url):
        return {"type": "event", "event": "delta.presentation",
                "payload": {"kind": "image", "data": {"images": [{
                    "label": "img", "variants": {"original": url}}]}}}
    got = asyncio.run(_run([pres("https://v/1.webp"),
                            pres("https://v/2.webp")]))
    # primeira sem texto antes: sem prefixo; segunda com \n\n
    assert got == ["![img](https://v/1.webp)",
                   "\n\n![img](https://v/2.webp)"]


def test_presentation_markdown_url_com_menor_maior():
    # gemini baixa 5 + muse B2: < > na URL quebrariam o <...> do CommonMark
    # — percent-encode dentro do wrap
    ev = {"type": "event", "event": "delta.presentation",
          "payload": {"data": {"images": [{
              "label": "a", "variants": {"original": "https://v/<x>.webp"}}]}}}
    assert _presentation_markdown(ev) == "![a](<https://v/%3Cx%3E.webp>)"


def test_presentation_markdown_url_com_newline_e_label():
    # muse B2: newline na URL quebra ate o <...> — %0A; label com newline
    # quebra o alt-text — vira espaco
    ev = {"type": "event", "event": "delta.presentation",
          "payload": {"data": {"images": [{
              "label": "a\nb", "variants": {
                  "original": "https://v/x\ny.webp"}}]}}}
    assert _presentation_markdown(ev) == "![a b](<https://v/x%0Ay.webp>)"


def test_chat_events_synthetic_final_sem_mid_apos_markdown_ganha_separador():
    # muse M5: final que so veio no transcript (synthetic text_append SEM
    # mid, do fallback do client) colava no markdown sem o elif novo
    got = asyncio.run(_run([
        _pres(),
        _ta("Pronto, gerei."),
    ]))
    assert got == ["![img](https://v/x.webp)", "\n\nPronto, gerei."]


def test_chat_events_synthetic_final_consome_prev_md():
    # muse M5: prev_md residual (synthetic sem mid nao consumia) injetaria
    # \n\n espurio no proximo texto com mid
    got = asyncio.run(_run([
        _pres(),
        _ta("Pronto."),
        _ta("Mais texto.", mid="m1"),
    ]))
    assert got == ["![img](https://v/x.webp)",
                   "\n\nPronto.",
                   "\n\nMais texto."]


def test_chat_events_synthetic_sem_mid_apos_preambulo_puro_ganha_separador():
    # muse baixa 1 (validacao): preambulo streamou (mid), final so veio
    # no transcript (synthetic sem mid, SEM markdown no meio) — colava
    # "Vou gerar.Pronto..."
    got = asyncio.run(_run([
        _ta("Vou gerar.", mid="m1"),
        _ta("Pronto, gerei."),
    ]))
    assert got == ["Vou gerar.", "\n\nPronto, gerei."]


def test_chat_events_dois_synthetic_sem_mid_nao_duplicam_separador():
    # muse baixa 1: chunks subsequentes sem mid (mesma "mensagem") nao
    # ganham \n\n de novo — prev_msg_id="__synth__" segura
    got = asyncio.run(_run([
        _ta("Vou gerar.", mid="m1"),
        _ta("Pronto, "),
        _ta("gerei."),
    ]))
    assert got == ["Vou gerar.", "\n\nPronto, ", "gerei."]


def test_chat_events_texto_nao_string_e_payload_lixo_nao_explodem():
    # muse B2: payload lista / texto int nao derrubam o generator
    from server import chat_events

    async def collect():
        got = []
        c = _FakeClient([
            {"type": "event", "event": "delta.text_append",
             "payload": ["lixo"]},
            {"type": "event", "event": "delta.text_append",
             "payload": {"text": 7, "message_id": "m1"}},
            _ta("ok", mid="m1"),
        ])
        agen = chat_events(_FakeReq(), c, "prompt", idle=0,
                           session_id="sid-a")
        async for kind, ev in agen:
            if kind == "event" and ev.get("event") == "delta.text_append":
                t = (ev.get("payload") or {}).get("text")
                if isinstance(t, str) and t:
                    got.append(t)
        return got

    assert asyncio.run(collect()) == ["ok"]
