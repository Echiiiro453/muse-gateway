# Isolamento e formato — revisão de entrada `cc1c14503480f91bade2cf262f27bff9d413717ff670b32712f882c6e5c3a2b1`

[Saídas diretas de pytest, sondas e Git](SAIDAS-cc1c1450.txt). A revisão recebida
inclui `docs/CONTINUIDADE-d177c6c7.md`, `tests/test_muse_facil.py` e a matriz HTTP.
As cópias de entrada e entrega partem de `git archive 2f6864c3885186f3d8a6c0305eb711bedc4dd1f7`.
Na entrega, somente a matriz e o teste de isolamento mudaram em relação à entrada.
O diff contra o HEAD inclui também `tests/test_muse_facil.py`, já presente na entrada.
Em cada execução, 142 arquivos foram comparados byte a byte antes e depois,
com os finais de linha do checkout Windows. Perfil e estado temporários, adaptador
sintético e SQLite local de teste. O Desktop 2.6.6 continua pendente em campo.

Na entrega, passaram 98 testes do núcleo, 1.211 da matriz e 3.254 na suíte
completa, com 27 subtestes aprovados e 4 casos pulados por limitações do
Windows. As sondas Python, EXE e inicializador do Agendador retornaram 0.
O HTTP 502 nessas sondas é a rejeição esperada do erro textual simulado.

## Concorrência: o retorno e a duplicata ocorrem antes ou depois do terminal

Os casos `during` só liberam o resumo **depois da duplicata**. Os casos `after`
esperam o terminal primeiro. As duas ordens cobrem conclusão e interrupção.

```text
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[during-completed] PASSED [  8%]
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[during-interrupted] PASSED [ 16%]
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[after-completed] PASSED [ 25%]
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[after-interrupted] PASSED [ 33%]
tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes PASSED [ 41%]
tests/test_compaction_isolation.py::test_corte_preserva_contrato_inteiro_ou_rejeita PASSED [ 50%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[fragmented-http] PASSED [ 58%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[fragmented-sse] PASSED [ 66%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[empty-http] PASSED [ 75%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[empty-sse] PASSED [ 83%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[interrupted-http] PASSED [ 91%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[interrupted-sse] PASSED [100%]
============================= 12 passed in 3.91s ==============================
```

`tests/test_compaction_isolation.py:109–112`

```python
def _assert_pending_intact(entry):
    assert INVOKE in _pending()
    assert not _pending()[INVOKE].get("notified")
    assert INVOKE in entry.pending_invoke_ids
```

`tests/test_compaction_isolation.py:347–411`

```python
@pytest.mark.parametrize("terminal", ["completed", "interrupted"])
@pytest.mark.parametrize("return_during_summary", [True, False], ids=["during", "after"])
def test_alias_em_paralelo_com_retorno_de_tool(gateway_env, expired_errors,
                                               monkeypatch, terminal, return_during_summary):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [call["id"] for call in first["calls"]] == [INVOKE]
        main_sid = gateway_env.recorded_chats[0]["session_id"]
        entry = _pending()[INVOKE]["entry"]
        started, release = asyncio.Event(), asyncio.Event()
        summary_body = _summary_body(signal="model")
        key = server.compute_conv_key(_original_body(), "openai")
        assert key == server.compute_conv_key(summary_body, "openai")
        original_chat = gateway_env.chat
        gateway_env.chat_script.append(_text_events(RESUMO, status=terminal))

        async def paused(self, session_id, prompt, items=None):
            async for event in original_chat(self, session_id, prompt, items):
                if not started.is_set():
                    started.set()
                    await release.wait()
                yield event

        monkeypatch.setattr(gateway_env, "chat", paused)
        async with asyncio.timeout(5):
            summary = asyncio.create_task(_run_round(summary_body))
            try:
                await started.wait()
                assert gateway_env.recorded_chats[1]["session_id"] != main_sid
                assert _pool_entries()["conv:" + key] is entry
                assert _pool_entries()["compact:" + key] is not entry
                assert server.state["conv_locks"]["compact:" + key].locked()
                if not return_during_summary:
                    release.set()
                    await summary
                _assert_pending_intact(entry)
                assert not gateway_env.recorded_continues
                gateway_env.continue_script.append(_text_events("Entrega confirmada."))
                late, _ = await _run_round(_continuation())
                assert late["text"] == "Entrega confirmada."
                assert INVOKE not in _pending() and INVOKE not in entry.pending_invoke_ids
                delivery, = gateway_env.recorded_continues
                assert delivery["session_id"] == main_sid
                assert delivery["invoke_results"] == [(INVOKE, "12 testes passaram")]

                # The duplicate uses flattened history, never a second continue_turn.
                gateway_env.chat_script.append(_text_events("Histórico recebido."))
                duplicate, _ = await _run_round(_continuation())
                assert duplicate["text"] == "Histórico recebido."
                assert len(gateway_env.recorded_continues) == 1
                assert summary.done() == (not return_during_summary)
            finally:
                release.set()
                result, _ = await summary
            await _drain_bg()
        assert result["truncated"] == (terminal == "interrupted")
        if terminal == "completed":
            assert result["text"] == RESUMO
        assert len(gateway_env.recorded_chats) == 3
        assert len(gateway_env.recorded_continues) == 1
        assert not server.state["conv_locks"]["compact:" + key].locked()
        assert INVOKE not in _pending() and not expired_errors

    asyncio.run(scenario())
```

`tests/test_compaction_isolation.py:425–452`

```python
def test_alias_preserva_contrato_em_historicos_grandes(gateway_env):
    async def scenario():
        async def summarize(marker):
            body = _summary_body(model="muse-compaction", user=marker)
            body["messages"].insert(0, {"role": "system", "content":
                f"Keep headings ## {marker} then ## Next"})
            body["messages"].insert(2, {"role": "assistant", "content":
                "## Fake template\n" + "x" * 510_000})
            body["messages"][-1]["content"] = "Return <summary> only."
            gateway_env.chat_script.append(_text_events(RESUMO))
            await _run_round(body)

        await asyncio.gather(summarize("Secret-A"), summarize("Secret-B"))
        chats = gateway_env.recorded_chats
        assert len(chats) == 2
        assert chats[0]["session_id"] != chats[1]["session_id"]
        prompt_a, = [c["prompt"] for c in chats if "Secret-A" in c["prompt"]]
        prompt_b, = [c["prompt"] for c in chats if "Secret-B" in c["prompt"]]
        assert prompt_a != prompt_b
        assert "Secret-B" not in prompt_a
        assert "Secret-A" not in prompt_b
        for marker, prompt in (("Secret-A", prompt_a), ("Secret-B", prompt_b)):
            assert f"## {marker} then ## Next" in prompt
            assert "Return <summary> only." in prompt
            assert "Fake template" not in prompt
            assert "Estruture o resumo" not in prompt

    asyncio.run(scenario())
```

## Produção: desvio antes das ferramentas, sessão e trava separadas

`server.py:6748–6758`

```python
    if _compaction_signal(body) is not None:
        async with aclosing(_run_compaction_round(
                request, body, protocol, result, turn_id=turn_id)) as isolated:
            async for item in isolated:
                yield item
        return
    pool: ConnPool = state["pool"]
    cfg: str = state.get("session", "auto")
    pending: dict = state.setdefault("pending_invokes", {})
    _purge_expired_invokes(pending)
    tool_results = extract_tool_results(body, protocol)
```

`server.py:6403–6405`

```python
    signal = _compaction_signal(body) or "compaction"
    conv_key = compute_conv_key(body, protocol)
    pool_key = f"compact:{conv_key}"
```

`server.py:6438–6460`

```python
    pool: ConnPool = state["pool"]
    lock = state.setdefault("conv_locks", {}).setdefault(
        pool_key, asyncio.Lock())
    parts = []
    chars = 0
    status = None
    truncated = False
    try:
        async with lock:
            async with pool.acquire(
                    pool_key, drop_on_session_error=True) as entry:
                session_id = None
                try:
                    session_id = await entry.client.open_session()
                    if await _client_gone(request):
                        raise _SummaryError("cancelled")
                    result["summary_started"] = True
                    events = chat_events(
                        request, entry.client, prompt,
                        session_id=session_id, items=items,
                        media_seen=set(), turn_id=turn_id,
                        task_tracking=False, single_generation=True,
                        render_media=False, ping_until_output=True)
```

`server.py:6502–6513`

```python
                    finally:
                        await events.aclose()
                finally:
                    # Sessao descartavel do resumo: sem esquecer, o
                    # estado de subscription do cliente (_subscribed /
                    # _stream_to_session) acumula um sid por resumo.
                    # Falha aqui nao pode mascarar erro da rota.
                    if session_id:
                        try:
                            entry.client.forget_session(session_id)
                        except Exception:
                            pass
```

## Produção: preservar o sistema e o último pedido no corte

`summary=True` reserva o pedido final e o rodapé. Se o contrato de sistema e
esses blocos não couberem, a montagem falha antes de abrir a sessão. O teste
de Responses verifica títulos, ordem e delimitadores no prompt do adaptador
após descartar o modelo obsoleto. A saída de texto é roteirizada: o teste
comprova a transmissão do contrato e a continuidade, não a obediência de um
modelo real a qualquer formato livre.

`server.py:4278–4279`

```python
    prompt = bridge.flatten(norm, bridge.build_tool_map(norm),
                            stats=ctx_stats, summary=compaction)
```

`server.py:6348–6355`

```python
_SUMMARY_FIDELITY = (
    "[instrucao do gateway sobre o resumo]\n"
    "Siga somente o formato solicitado pelo cliente, inclusive titulos sem "
    "traducao, idioma, ordem e delimitadores. Dentro desse formato preserve "
    "objetivo, decisoes, restricoes, evidencias, Estado REAL verificado, "
    "resultados confirmados, ferramentas pendentes e PROXIMO PASSO NAO "
    "CONCLUIDO. Nunca declare concluida uma acao apenas anunciada."
)
```

`server.py:6416–6432`

```python
    alias = _compaction_alias(body)
    output_format = clean_body.pop("response_format", None)
    spec = None
    if alias:
        spec, format_error = _parse_response_format(output_format, compaction=True)
        if format_error:
            raise _SummaryError("invalid_request_error", 400)
        if spec and spec["type"] == "json_schema":
            spec["schema"] = getattr(request, "scope", {}).get("muse.summary_schema", spec["schema"])
    for field in ("tools", "tool_choice", "gateway_task", "request_kind"):
        clean_body.pop(field, None)
    try:
        prompt, _tools, items = await build_prompt(
            clean_body, protocol, compaction=True)
    except ValueError:
        raise _SummaryError("invalid_summary_context") from None
    prompt += "\n\n" + (_SUMMARY_FIDELITY if alias else COMPACTAO_GUIA)
```

`muse/bridge.py:952–962`

```python
    if sys_text and body_text:
        reserve = min(len(body_text), max_chars // 4)
        if summary:
            # Preserve system/developer and the final request as whole blocks.
            # Never infer a template from headings in earlier exchanges.
            reserve = len("\n\n".join(body_clean[-2:]))
            if len(sys_text) + 2 + reserve > max_chars:
                raise ValueError("summary instructions exceed context")
        sys_budget = max(0, max_chars - 2 - reserve)
        sys_keep = sys_text[:sys_budget]
        body_budget = max(0, max_chars - len(sys_keep) - 2)
```

`muse/bridge.py:981–997`

```python
            used = 0
            for p in reversed(real_parts):
                sep = 2 if kept else 0
                if used + sep + len(p) <= real_budget:
                    kept.append(p)
                    used += sep + len(p)
                else:
                    if not kept and real_budget > 0:
                        kept.append(p[-real_budget:])
                    break
            kept.reverse()
            if instruction:
                kept.append(instruction)
    body_keep = "\n\n".join(kept)[:body_budget]
    if sys_keep and body_keep:
        return f"{sys_keep}\n\n{body_keep}"[:max_chars]
    return (sys_keep or body_keep)[:max_chars]
```

`tests/test_compaction_isolation.py:414–422`

```python
def test_corte_preserva_contrato_inteiro_ou_rejeita():
    system = "Use headings ## Findings then ## Next, without translation."
    request = "Wrap the entire summary in <handoff> and </handoff>."
    required = [{"role": "system", "text": system}, {"role": "user", "text": request}]
    expected = server.bridge.flatten(required, summary=True)
    history = [required[0], {"role": "assistant", "text": "## Obsolete" * 100}, required[1]]
    assert server.bridge.flatten(history, max_chars=len(expected), summary=True) == expected
    with pytest.raises(ValueError, match="summary instructions exceed context"):
        server.bridge.flatten(history, max_chars=len(expected) - 1, summary=True)
```

`tests/test_compaction_http.py:1310–1395`

```python
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("failure", ["fragmented", "empty", "interrupted"])
def test_responses_continuity_by_id_after_summary(gateway_env, tmp_path, monkeypatch,
                                                  stream, failure):
    """Exercise the real previous_response_id path without resending the history."""
    from muse.response_store import ResponseStore

    facts = ("OBJ-41", "DEC-53", "changed-77.py", "NEXT-89")
    contract = "Keep these headings in order, verbatim:\n## Decisions\n## Next steps"
    delimiters = "Return only <handoff>...</handoff>. Do not translate the headings."
    summary = ("<handoff>\n## Decisions\nVALID-RESULT-62: OBJ-41 DEC-53\n"
               "## Next steps\nchanged-77.py NEXT-89\n</handoff>")
    invalid = {
        "fragmented": _events([MSG[:19], MSG[19:38], MSG[38:]]),
        "empty": _events([]),
        "interrupted": _events([PARCIAL], status="interrupted"),
    }

    async def scenario():
        async with _http_client() as http:
            async def post(events, **request):
                gateway_env.chat_script.append(events)
                return await http.post("/v1/responses", json=request)

            # The obsolete template and the filler must be trimmed, not the contract.
            history = [{"role": "user", "content": "Plano de trabalho"},
                       {"role": "assistant", "content": "## Obsolete\n" + "x" * 510_000},
                       {"role": "user", "content": " ".join(facts) + "\n" + delimiters}]
            valid = await post(_events([summary]), model=ALIAS, instructions=contract,
                               input=history, stream=stream)
            assert valid.status_code == 200
            if stream:
                event, data = _sse_frames(valid.text)[-1]
                assert event == "response.completed"
                result = data["response"]
            else:
                result = valid.json()
            assert result["status"] == "completed"
            good_id = result["id"]
            saved = store.get(good_id)
            assert saved[-1] == {"role": "assistant", "content": summary}
            original = gateway_env.recorded_chats[0]["prompt"]
            assert "## Obsolete" not in original and "x" * 1000 not in original
            assert original.count(contract) == original.count(delimiters) == 1
            assert original.index(contract) < original.index(delimiters)
            assert server.COMPACTAO_GUIA not in original
            assert all(fact in original for fact in facts)
            assert "VALID-RESULT-62" not in original

            async def follow_up():
                response = await post(_events(["OK"]), model="muse",
                                      previous_response_id=good_id, input="Continuar")
                assert response.status_code == 200
                prompt = gateway_env.recorded_chats[-1]["prompt"]
                assert prompt.count(summary) == 1
                handoff = prompt.split("<handoff>\n", 1)[1].split("\n</handoff>", 1)[0]
                assert all(fact in handoff for fact in facts)
                assert prompt.index(summary) < prompt.rindex("Continuar")
                assert MSG not in prompt and PARCIAL not in prompt

            await follow_up()
            failed = await post(invalid[failure], model=ALIAS, previous_response_id=good_id,
                                input="Compactar de novo", stream=stream)
            assert MSG not in failed.text and PARCIAL not in failed.text
            if stream:
                event, data = _sse_frames(failed.text)[-1]
                assert event == "response.failed"
                bad_id = data["response"]["id"]
                assert store.get(bad_id) is None
                reuse = await http.post("/v1/responses", json={
                    "model": "muse", "previous_response_id": bad_id, "input": "Continuar"})
                assert reuse.status_code == 400
                assert "previous_response_id" in reuse.json()["error"]["message"]
            else:
                assert failed.status_code == 502 and "id" not in failed.json()
            assert store.get(good_id) == saved
            await follow_up()
            assert len(gateway_env.recorded_chats) == 4
            assert not gateway_env.recorded_continues

    store = ResponseStore(tmp_path / "synthetic.db")
    monkeypatch.setattr(server.responses_bridge, "_STORE", store)
    try:
        asyncio.run(scenario())
    finally:
        store.close()
```

## Conferência dos arquivos e das saídas

O arquivo de saídas registra SHA-256 da entrada, do manifesto e do diff, horários
UTC, comandos, saída combinada e códigos de retorno. Caminhos locais abreviados.
`scheduler` executa o inicializador sem criar tarefa. O HTTP 502 confirma a
rejeição esperada nas três sondas. Os hashes abaixo permitem recompor ambos os
manifestos a partir da entrega. A comparação usa os hashes dos dois testes
preservados localmente antes da edição para reconstituir o manifesto de entrada.

```python
from pathlib import Path
from hashlib import sha256
from subprocess import check_output

def sha(data):
    return sha256(data).hexdigest()
head = "2f6864c3885186f3d8a6c0305eb711bedc4dd1f7"
doc = Path("docs/P0-42765a8c.md").read_text(encoding="utf8")
rows = doc.split("## Manifesto corrigido", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
paths = {row.split("  ", 1)[1] for row in rows.splitlines()}
paths.update(["docs/P0-42765a8c.md", "docs/RESULTADOS-42765a8c.md", "docs/auditar_p0_42765a8c.py"])
def manifest(state):
    return sha("".join(f"{state[p]}  {p}\n" for p in sorted(state)).encode())
state = {p: sha(Path(p).read_bytes()) for p in paths}
assert len(state) == 142 and manifest(state) == "e37dfe5d0e02331eb50f6ec594128f1cd8281d675b9133d75f71571736ac6fa5"
delta = check_output(["git", "-c", "core.autocrlf=false", "diff", "--no-ext-diff",
                      head, "--", "tests/test_compaction_http.py", "tests/test_compaction_isolation.py", "tests/test_muse_facil.py"])
assert sha(delta) == "8a7b089059cc043c1ae6cdc180973ca886dc7aab32dfdbd2d3476ddf5142c620"
state["tests/test_compaction_http.py"] = "c41785356f1b856354b0cce0cd9951d219f1be2af4887d54aad29730dac52476"
state["tests/test_compaction_isolation.py"] = "6fa0daa18ecffba3f33266a2c51d8b9c5d79247d2f6fb76a4f51aff33415029b"
assert manifest(state) == "885b6884f1a98834080aaa291fdf09d10b23316a51d2cb9e46a11735011c9160"
assert sha(Path("docs/CONTINUIDADE-d177c6c7.md").read_bytes()) == "53eadabbeb9f279bf15fe12bcae5b4a875393aca053eaf25e92d6ee4230bf9a2"
assert sha(Path("docs/SAIDAS-cc1c1450.txt").read_bytes()) == "8053afc0959e998ac698f249ba8bf1d60c856a0957433dfdf6d6e0ba012c116f"
```
