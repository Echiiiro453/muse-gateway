# Isolamento de compactação — entrada `69fe87c2b663ce17e66b27964b3446a1a303453ae0029b3343e1a4df2c37f0d2`

O resumo fica bloqueado em outra sessão até a entrega e a repetição do mesmo
resultado. O teste exige uma única chamada a `continue_turn`, na sessão original,
com o ID e resultado exatos, tanto para resumo concluído quanto interrompido.

Resultados das cópias isoladas, com os manifestos e comandos abaixo:

```text
69fe87c2 matrix: 1205 passed in 16.17s
69fe87c2 suite: 3243 passed, 4 skipped, 27 subtests passed in 710.21s (0:11:50)
Entrega matrix: 1205 passed in 17.21s
Entrega suite: 3244 passed, 4 skipped, 27 subtests passed in 700.43s (0:11:40)
```

## Execução direcionada — saída do pytest (UTC)

```text
2026-12-27T16:59:08.605511+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -vv tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[completed] PASSED [ 33%]
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool[interrupted] PASSED [ 66%]
tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes PASSED [100%]
============================== 3 passed in 2.94s ==============================
2026-12-27T16:59:12.617648+00:00 exit = 0
```

Controle negativo em outra cópia: inseri `prompts = [prompts[0] + prompts[1], ""]`
antes de selecionar os marcadores. O caso indevido foi rejeitado:

```text
    assert prompt_a != prompt_b
========================= 1 failed, 2 passed in 2.01s =========================
2026-12-27T17:00:03.495111+00:00 exit = 1
```

Também executei as asserções antigas e novas sobre pares sintéticos em ambas
as ordens. As antigas aceitavam dois marcadores no mesmo prompt e o outro
vazio. As novas rejeitaram essa mistura e aceitaram as duas ordens válidas.

## Teste completo e verificação da pendência — `tests/test_compaction_isolation.py:109–112,347–400`

```python
def _assert_pending_intact(entry):
    assert INVOKE in _pending()
    assert not _pending()[INVOKE].get("notified")
    assert INVOKE in entry.pending_invoke_ids


@pytest.mark.parametrize("terminal", ["completed", "interrupted"])
def test_alias_em_paralelo_com_retorno_de_tool(gateway_env, expired_errors,
                                               monkeypatch, terminal):
    async def scenario():
        gateway_env.chat_script.append(_invoke_events(INVOKE))
        first, _ = await _run_round(_original_body())
        assert [call["id"] for call in first["calls"]] == [INVOKE]
        main_sid = gateway_env.recorded_chats[0]["session_id"]
        entry = _pending()[INVOKE]["entry"]
        started, release = asyncio.Event(), asyncio.Event()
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
            summary = asyncio.create_task(_run_round(_summary_body(signal="model")))
            try:
                await started.wait()
                assert gateway_env.recorded_chats[1]["session_id"] != main_sid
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
                assert not summary.done()
            finally:
                release.set()
                result, _ = await summary
            await _drain_bg()
        assert result["truncated"] == (terminal == "interrupted")
        if terminal == "completed":
            assert result["text"] == RESUMO
        assert len(gateway_env.recorded_chats) == 3
        assert len(gateway_env.recorded_continues) == 1
        assert INVOKE not in _pending() and not expired_errors

    asyncio.run(scenario())
```

## Histórico simultâneo — `tests/test_compaction_isolation.py:403–429`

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
        prompts = [c["prompt"] for c in gateway_env.recorded_chats]
        assert len(prompts) == 2
        prompt_a, = [p for p in prompts if "Secret-A" in p]
        prompt_b, = [p for p in prompts if "Secret-B" in p]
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

## Vínculo com a revisão de entrada

Base Git `2f6864c3885186f3d8a6c0305eb711bedc4dd1f7`. Os dois arquivos informados na revisão externa foram
preservados antes da edição e comparados com o checkout antes e depois das execuções.
O relatório é documentação. A matriz foi aplicada à base com `git apply`.
Na entrega, o único delta adicional de teste é `tests/test_compaction_isolation.py`.
`git diff --exit-code HEAD -- server.py muse scripts` retornou 0.

SHA-256 dos arquivos locais da entrada, produção e teste atualizado:

```text
864846aa5db9a7a0e5e7c72ca3b8c5d1fcd4eb96b70f4a4653b1b44166a1d2f1  docs/COMPACTACAO-77e2873d.md
dc62e2e99320870a7b3ba02772be2e2efa8b7711f167a7a509e20aac2fba0de4  tests/test_compaction_http.py
66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741  server.py
6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
6fa0daa18ecffba3f33266a2c51d8b9c5d79247d2f6fb76a4f51aff33415029b  tests/test_compaction_isolation.py
```

### Entrada 69fe87c2 — 27/12/2026 UTC

SHA-256 do manifesto dos 142 arquivos conferidos antes e depois: `47cf369c8941293fe9fdc8a3bfc326842c4336e7297acea2c398e50851a1519b`.

```text
2026-12-27T17:12:15.929302+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -vv tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool PASSED [ 50%]
tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes PASSED [100%]
============================== 2 passed in 1.41s ==============================
2026-12-27T17:12:18.365028+00:00 exit = 0
2026-12-27T17:12:15.915938+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
93 passed, 27 subtests passed in 6.84s
2026-12-27T17:12:23.863172+00:00 exit = 0
2026-12-27T16:59:08.483052+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1205 passed in 16.17s
2026-12-27T16:59:25.830992+00:00 exit = 0
2026-12-27T16:59:59.892969+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3243 passed, 4 skipped, 27 subtests passed in 710.21s (0:11:50)
2026-12-27T17:11:52.651767+00:00 exit = 0
2026-12-27T16:59:59.892460+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
2026-12-27T17:00:52.889804+00:00 exit = 0
```

### Entrega com isolamento reforçado — 27/12/2026 UTC

SHA-256 do manifesto dos 142 arquivos conferidos antes e depois: `d9122af945c6a0fc1507fc646fd51dbf84deb5834b90f30d1e7e11e05236d674`.

```text
2026-12-27T17:00:00.167794+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
94 passed, 27 subtests passed in 6.34s
2026-12-27T17:00:07.901549+00:00 exit = 0
2026-12-27T17:00:00.163277+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1205 passed in 17.21s
2026-12-27T17:00:18.782181+00:00 exit = 0
2026-12-27T17:00:00.167794+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3244 passed, 4 skipped, 27 subtests passed in 700.43s (0:11:40)
2026-12-27T17:11:43.165098+00:00 exit = 0
2026-12-27T17:00:00.182887+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
2026-12-27T17:00:52.905240+00:00 exit = 0
```

Cada execução usou uma cópia `git archive` com os finais de linha locais,
estado e perfil temporários e adaptador falso. Saídas sem barras de progresso.
As quatro omissões dependem de symlink ou modo POSIX no Windows. HTTP 502 é o
resultado esperado da falha injetada nas sondas; `scheduler` executa o script
sem registrar tarefa. Desktop 2.6.6: aceite real pendente de conferência em campo.

## Conferir os manifestos e os dois diffs na raiz do checkout Windows

```python
from hashlib import sha256
from pathlib import Path
from subprocess import check_output

head = "2f6864c3885186f3d8a6c0305eb711bedc4dd1f7"
iso = "tests/test_compaction_isolation.py"
def sha(b):
    return sha256(b).hexdigest()
assert sha(Path("docs/COMPACTACAO-77e2873d.md").read_bytes()) == "864846aa5db9a7a0e5e7c72ca3b8c5d1fcd4eb96b70f4a4653b1b44166a1d2f1"
raw = Path("docs/P0-42765a8c.md").read_text(encoding="utf8")
rows = raw.split("## Manifesto corrigido", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
paths = {r.split("  ", 1)[1] for r in rows.splitlines()}
paths.update(["docs/P0-42765a8c.md", "docs/RESULTADOS-42765a8c.md", "docs/auditar_p0_42765a8c.py"])
assert len(paths) == 142
def manifest(isolation):
    return sha("".join(f"{sha(isolation if p == iso else Path(p).read_bytes())}  {p}\n"
                       for p in sorted(paths)).encode())
assert manifest(check_output(["git", "show", head + ":" + iso])) == "47cf369c8941293fe9fdc8a3bfc326842c4336e7297acea2c398e50851a1519b"
assert manifest(Path(iso).read_bytes()) == "d9122af945c6a0fc1507fc646fd51dbf84deb5834b90f30d1e7e11e05236d674"
def diff(path):
    return sha(check_output(["git", "-c", "core.autocrlf=false", "diff", "--no-ext-diff", head, "--", path]))
assert diff("tests/test_compaction_http.py") == "97023e5fcda579925f2992d9498ac37ab5d08f8362430925e60aa2921425f710"
assert diff(iso) == "51a3424f21ffc133e977f1c525f598411ccbb9d57bfdc628931cca776deb3db0"
```
