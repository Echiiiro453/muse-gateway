# Continuidade e falhas de compactação — entrada `d177c6c72f68925d7c0cca132d20e5dfb43cec8266aa486551f1fb5e81ad1f1f`

O teste de continuidade usa `/v1/responses` via ASGI, o armazenamento SQLite
real em pasta temporária e o adaptador de geração sintético. A requisição
seguinte envia apenas `model=muse`, `previous_response_id` e `input=Continuar`.
O teste verifica o prompt efetivamente recebido pelo adaptador. A etiqueta
`VALID-RESULT-62` só existe no resumo válido. Depois de uma tentativa inválida,
o mesmo ID continua recuperando o resumo, sem conteúdo parcial. A seleção e
a aplicação pelo Desktop 2.6.6 permanecem pendentes de validação em campo.

## Execuções finais (27/12/2026 UTC)

Cada comando usou uma cópia de `git archive 2f6864c3885186f3d8a6c0305eb711bedc4dd1f7` com
o diff dos três testes aplicado, finais de linha locais, perfil e estado
temporários. Conferidos os mesmos 142 arquivos antes e depois de cada comando.
O núcleo inclui o novo caso V2→V1. A matriz inclui os seis novos casos de
continuidade. Os 94 testes direcionados são um subconjunto da suíte.

```text
2026-12-27T17:17:29.829454+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
95 passed, 27 subtests passed in 5.55s
2026-12-27T17:17:36.540847+00:00 exit = 0
2026-12-27T17:17:29.805545+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1211 passed in 15.52s
2026-12-27T17:17:46.537960+00:00 exit = 0
2026-12-27T17:17:29.782726+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3251 passed, 4 skipped, 27 subtests passed in 640.04s (0:10:40)
2026-12-27T17:28:12.163144+00:00 exit = 0
2026-12-27T17:17:29.782726+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
2026-12-27T17:18:19.844385+00:00 exit = 0
2026-12-27T17:17:35.908411+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider -vv tests/test_muse_facil.py tests/test_compaction_http.py -k continuity_by_id or preserve_coexisting or falha_depois_do_ping or alias_resumo_invalido_e_erro_terminal
===================== 94 passed, 1149 deselected in 3.67s =====================
2026-12-27T17:17:40.798599+00:00 exit = 0
```

HTTP 502 nas sondas é a rejeição esperada. Os quatro skips dependem de
symlinks ou de permissões POSIX no Windows. IDs do pytest conferidos
individualmente para os três tipos de falha:

| API | HTTP | SSE | SSE após ping |
|---|---:|---:|---:|
| Chat Completions | 3/3 | 3/3 | 3/3 |
| Responses | 3/3 | 3/3 | 3/3 |
| Anthropic Messages | 3/3 | 3/3 | 3/3 |

## Asserções de falha textual fragmentada, vazio e interrupção

`tests/test_compaction_http.py:157–205`

```python
def _assert_invalid(protocol, stream, response, remembered, forbidden):
    # Nada invalido e entregue nem guardado para previous_response_id.
    assert remembered == []
    assert forbidden not in response.text
    if not stream or response.status_code == 502:
        assert response.status_code == 502, response.text
        payload = response.json()
        assert payload.get("error"), payload
        assert not {"choices", "output", "output_text", "content", "stop_reason", "id"} & payload.keys()
        if protocol == "anthropic":
            assert payload.get("type") == "error"
        return
    # SSE ja commitado: terminal de erro do protocolo, sem sucesso.
    assert response.status_code == 200, response.text
    frames = _sse_frames(response.text)
    assert frames, response.text
    types = [payload.get("type") or event for event, payload in frames]
    assert "[DONE]" not in types
    if protocol == "chat":
        assert frames[-1][1].get("error")
        # No choices at all: neither assistant content nor a finish_reason.
        assert not any(payload.get("choices") for _, payload in frames)
    elif protocol == "responses":
        assert types[-1] == "response.failed", types
        failed = frames[-1][1]["response"]
        assert failed["status"] == "failed" and failed["error"]
        assert failed["output"] == [] and not failed.get("output_text")
        assert "response.output_item.done" not in types
        assert "response.completed" not in types
        assert "response.incomplete" not in types
        assert not any(
            payload.get("delta") for _event, payload in frames
            if payload.get("type") == "response.output_text.delta")
        assert not any(
            payload.get("text") for _event, payload in frames
            if payload.get("type") == "response.output_text.done")
    else:
        assert types[-1] == "error", types
        assert frames[-1][1]["error"]
        assert "content_block_start" not in types
        assert "message_stop" not in types
        assert not any(
            (payload.get("delta") or {}).get("text")
            for _event, payload in frames
            if payload.get("type") == "content_block_delta")
        assert not any(
            (payload.get("delta") or {}).get("stop_reason")
            for _event, payload in frames
            if payload.get("type") == "message_delta")
```

`tests/test_compaction_http.py:264–272`

```python
@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True],
                         ids=["sem-sse", "com-sse"])
@pytest.mark.parametrize("events,forbidden", INVALID)
def test_alias_resumo_invalido_e_erro_terminal(
        gateway_env, monkeypatch, protocol, stream, events, forbidden):
    response, remembered = _run(
        gateway_env, monkeypatch, protocol, stream, events)
    _assert_invalid(protocol, stream, response, remembered, forbidden)
```

`tests/test_compaction_http.py:286–306`

```python
@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("events,forbidden", [
    pytest.param(_events([MSG[:19], MSG[19:38], MSG[38:]]), MSG[:19], id="fragmented"),
    pytest.param(_events([]), "PRIVATE", id="empty"),
    pytest.param(_events([PARCIAL], status="interrupted"), PARCIAL, id="interrupted"),
    pytest.param(_events([PARCIAL], status="cancelled"), PARCIAL, id="cancelled"),
    pytest.param(_events([PARCIAL], done=False, truncated=True), PARCIAL, id="truncated"),
])
def test_falha_depois_do_ping(gateway_env, monkeypatch, protocol, events, forbidden):
    original = server.chat_events

    async def ping(*args, **kwargs):
        assert kwargs["ping_until_output"]
        yield "ping", None
        async for item in original(*args, **kwargs):
            yield item

    monkeypatch.setattr(server, "chat_events", ping)
    response, stored = _run(gateway_env, monkeypatch, protocol, True, events)
    assert response.status_code == 200
    _assert_invalid(protocol, True, response, stored, forbidden)
```

## IDs, histórico longo e reutilização após falha

```text
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[fragmented-http] PASSED [ 94%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[fragmented-sse] PASSED [ 95%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[empty-http] PASSED [ 96%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[empty-sse] PASSED [ 97%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[interrupted-http] PASSED [ 98%]
tests/test_compaction_http.py::test_responses_continuity_by_id_after_summary[interrupted-sse] PASSED [100%]
```

`tests/test_compaction_http.py:1310–1384`

```python
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("failure", ["fragmented", "empty", "interrupted"])
def test_responses_continuity_by_id_after_summary(gateway_env, tmp_path, monkeypatch,
                                                  stream, failure):
    """Exercise the real previous_response_id path without resending the history."""
    from muse.response_store import ResponseStore

    facts = ("OBJ-41", "DEC-53", "changed-77.py", "NEXT-89")
    summary = "VALID-RESULT-62: " + " | ".join(facts)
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

            history = [{"role": "user", "content": "Plano de trabalho"},
                       {"role": "assistant", "content": "x" * 510_000},
                       {"role": "user", "content": " ".join(facts) + " — Resuma."}]
            valid = await post(_events([summary]), model=ALIAS, input=history, stream=stream)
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
            assert all(fact in original for fact in facts)
            assert "VALID-RESULT-62" not in original

            async def follow_up():
                response = await post(_events(["OK"]), model="muse",
                                      previous_response_id=good_id, input="Continuar")
                assert response.status_code == 200
                prompt = gateway_env.recorded_chats[-1]["prompt"]
                assert prompt.count(summary) == 1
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

## Configuração em disco e coexistência de JSON e JSONC

```text
tests/test_muse_facil.py::SetupTests::test_v2_then_v1_preserve_coexisting_json_and_jsonc PASSED [  1%]
```

`scripts/muse_facil.py:233–247`

```python
    limit = {"context": 200000, "output": 32768}
    model = {"name": "Muse", "limit": dict(limit)}
    provider = {"name": "Muse Gateway", "models": {"muse": model}}
    if version == 1:
        provider.update(npm="@ai-sdk/openai-compatible", options=settings)
        model["tool_call"] = True
        return {"provider": {"muse": provider}}
    if version == 2:
        provider.update(package="@opencode/ai/providers/openai-compatible", settings=settings)
        # Alias só para o resumo/compactação, com os mesmos limites do muse.
        # O uso normal continua em muse/muse; quem resume é o agente abaixo.
        provider["models"]["muse-compaction"] = {
            "name": "Muse • somente resumo", "limit": dict(limit)}
        return {"providers": {"muse": provider},
                "agents": {"compaction": {"model": "muse/muse-compaction"}}}
```

`tests/test_muse_facil.py:230–259`

```python
    def test_v2_then_v1_preserve_coexisting_json_and_jsonc(self):
        # First install: inspect the actual profile, not config_for's return value.
        profile, active = app.save_config(self.folder, 2, self.state, 18082)
        self.assertTrue(active)
        v2 = json.loads(profile.read_bytes())
        self.assertEqual(set(v2["providers"]["muse"]["models"]), {"muse", "muse-compaction"})
        self.assertEqual(v2["agents"]["compaction"]["model"], "muse/muse-compaction")

        # Operator changes the agent and adds a second configuration.
        v2["agents"]["compaction"]["model"] = "other/summary"
        jsonc = self.folder / "config.jsonc"
        originals = {
            profile: (json.dumps(v2, indent=2).replace("\n", "\r\n") + "\r\n").encode(),
            jsonc: b'// keep comment\r\n{"custom": true,}\r\n',
        }
        for path, raw in originals.items():
            path.write_bytes(raw)

        fragment, active = app.save_config(self.folder, 2, self.state, 18082)
        self.assertFalse(active)
        self.assertIn("CONFLITO DETECTADO", fragment.read_text(encoding="utf-8"))
        legacy, active = app.save_config(self.folder, 1, self.state, 18082)
        self.assertFalse(active)
        v1 = json.loads(legacy.read_bytes())
        self.assertEqual(set(v1), {"provider"})
        self.assertEqual(set(v1["provider"]["muse"]["models"]), {"muse"})
        self.assertIn("options", v1["provider"]["muse"])
        self.assertEqual(set(self.folder.iterdir()), {profile, jsonc, fragment, legacy})
        for path, raw in originals.items():
            self.assertEqual(path.read_bytes(), raw)
```

## Vínculo por conteúdo

Os dois primeiros caminhos são os arquivos da revisão externa recebida.
Eles continuam idênticos à cópia preservada antes da edição. Em relação a essa
entrada só mudaram os testes HTTP e do assistente. O teste de isolamento já
integrava o diff local. Nenhum arquivo de produção mudou.

SHA-256 do manifesto de entrada: `d9122af945c6a0fc1507fc646fd51dbf84deb5834b90f30d1e7e11e05236d674`.
SHA-256 final: `885b6884f1a98834080aaa291fdf09d10b23316a51d2cb9e46a11735011c9160`.
SHA-256 do diff aplicado: `01cb9e6636470b717adcc16cb67f6c4d56a36fb1f7ed94e6404598bcd2a3e25e`.

```text
e1cf4ada001f98b8ddea36ca752784de9efec30f42a040bd3369c21f2b1e8939  docs/ISOLAMENTO-69fe87c2.md
6fa0daa18ecffba3f33266a2c51d8b9c5d79247d2f6fb76a4f51aff33415029b  tests/test_compaction_isolation.py
c41785356f1b856354b0cce0cd9951d219f1be2af4887d54aad29730dac52476  tests/test_compaction_http.py
eca42d619aba92adce2eb685cd457477844efcaf5932cce5e9483db15c7ce2be  tests/test_muse_facil.py
66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741  server.py
6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
0123cc722ab9100bbd5738aa705616351d73d0e1437c5d9b69f69ce9d5c3d53d  muse/response_store.py
```

Conferência em Python na raiz do checkout Windows, lendo o diff como bytes:

```python
from pathlib import Path
from hashlib import sha256
import subprocess
head = "2f6864c3885186f3d8a6c0305eb711bedc4dd1f7"
paths = ["tests/test_compaction_http.py", "tests/test_compaction_isolation.py", "tests/test_muse_facil.py"]
diff = subprocess.check_output(["git", "-c", "core.autocrlf=false", "diff",
                                "--no-ext-diff", head, "--", *paths])
assert sha256(diff).hexdigest() == "01cb9e6636470b717adcc16cb67f6c4d56a36fb1f7ed94e6404598bcd2a3e25e"
raw = Path("docs/P0-42765a8c.md").read_text(encoding="utf8")
rows = raw.split("## Manifesto corrigido", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
names = {row.split("  ", 1)[1] for row in rows.splitlines()}
names.update(["docs/P0-42765a8c.md", "docs/RESULTADOS-42765a8c.md", "docs/auditar_p0_42765a8c.py"])
manifest = "".join(f"{sha256(Path(p).read_bytes()).hexdigest()}  {p}\n" for p in sorted(names))
assert len(names) == 142 and sha256(manifest.encode()).hexdigest() == "885b6884f1a98834080aaa291fdf09d10b23316a51d2cb9e46a11735011c9160"
```
