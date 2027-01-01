# Compactação — revisão externa `301ef9ce0cd285f2deb66f07e8d81bd6cc0083694af394381d230e0507098504`

## Resultados do código final, 27/12/2026 UTC

HEAD `2f6864c3885186f3d8a6c0305eb711bedc4dd1f7`. Os seis caminhos da revisão têm o mesmo conteúdo Git em
`c207ac0d411f3bb39254c8170f5d34e4aa9e6ef4` e neste HEAD. Os dois commits
posteriores só mudaram `scripts/estado_externo.py` e `tests/test_estado_externo.py`.
O auditor anterior detectou essas mudanças e parou. As execuções abaixo usam
o HEAD atual, incluindo as duas alterações. Os 137 demais arquivos do manifesto
anterior permanecem idênticos. `git diff --exit-code c207ac0 HEAD --` com
os nove caminhos do fim desta página retornou 0.

Cada execução usou `git archive` em pasta isolada, finais de linha do checkout,
perfil e estado temporários. Conferência byte a byte antes e depois: 142/142.
SHA-256 do manifesto UTF-8/LF: `bf63a2d685f25b79933bab90be57eeb105cfb899c275dc34d2e661df57832f3a`.

Saídas diretas (omitidas barras de progresso):

```text
2026-12-27T16:26:51.207999+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1176 passed in 14.58s
2026-12-27T16:27:06.979531+00:00 exit = 0

2026-12-27T16:26:45.220722+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
3214 passed, 4 skipped, 27 subtests passed in 678.32s (0:11:18)
2026-12-27T16:38:05.914434+00:00 exit = 0

2026-12-27T16:26:36.929810+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
93 passed, 27 subtests passed in 6.58s
2026-12-27T16:26:45.441232+00:00 exit = 0

2026-12-27T16:26:45.307882+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
2026-12-27T16:27:58.880557+00:00 exit = 0
```

O HTTP 502 é esperado nas três sondas de falha simulada. A seleção e a aplicação pelo Desktop 2.6.6 continuam pendentes de validação em campo.

## Responses: somente o alias reconhece `response_format`

`server.py:9591–9610`

```python
    summary_alias = _compaction_alias(body)
    text_cfg = body.get("text") if isinstance(body, dict) else None
    text_format = text_cfg.get("format") \
        if isinstance(text_cfg, dict) else None
    meta["text_cfg"] = dict(text_cfg) if isinstance(text_cfg, dict) else {}
    format_path = ("text", "format")
    if summary_alias and body.get("response_format") is not None:
        if text_format is not None:
            return _oa_err(400, "conflicting output formats", "invalid_request_error")
        text_format = body["response_format"]
        format_path = ("response_format",)
    fmt_spec, error = _parse_response_format(
        text_format, field=".".join(format_path), compaction=compaction)
    if not error and compaction:
        error = await _capture_summary_schema(request, fmt_spec, *format_path)
    if error:
        return _oa_err(400, error, "invalid_request_error")
    if fmt_spec and (not compaction or summary_alias):
        chat["response_format"] = text_format
        meta["text_format"] = text_format
```

`tests/test_compaction_http.py:924–946`

```python
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("options,reason", [
    pytest.param({"text": {"format": {"type": "json_object"}},
                  "response_format": {"type": "json_object"}},
                 "conflicting output formats", id="both-formats"),
    pytest.param({"response_format": {"type": "json_schema"}},
                 "requires a schema object", id="invalid-extension"),
])
def test_responses_response_format_requires_alias(gateway_env, monkeypatch, stream,
                                                  options, reason):
    path, body = _request("responses", stream)
    body.update(options, model=ALIAS, request_kind="compaction")
    _assert_rejected_before_generation(gateway_env, monkeypatch, path, body, reason)

    # Same fields without the alias: only text.format belongs to Responses.
    reply = "Objetivo: manter o guia legado."
    response, stored = _run(gateway_env, monkeypatch, "responses", stream,
                            _events([reply]), model="muse", request_kind="compaction",
                            **options)
    _assert_valid("responses", stream, response, stored, reply)
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert prompt.count(server.COMPACTAO_GUIA) == 1
    assert "Retorne somente JSON" not in prompt
```

`tests/test_compaction_http.py:965–972`

```python
    response = asyncio.run(scenario())
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/json")
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert reason in error["message"]
    assert not opened and not gateway_env.recorded_chats
    assert not gateway_env.recorded_continues and not stored
```

## Sessão original: entrega única e tentativa duplicada

`tests/test_compaction_isolation.py:365–376`

```python
            await started.wait()
            _assert_pending_intact(entry)
            gateway_env.continue_script.append(_text_events(FINAL))
            late, _ = await _run_round(_continuation())
            release.set()
            result, _ = await summary
        assert result["truncated"] and late["text"] == FINAL
        assert len(gateway_env.recorded_continues) == 1
        delivery = gateway_env.recorded_continues[0]
        assert delivery["session_id"] == gateway_env.recorded_chats[0]["session_id"]
        assert delivery["invoke_results"] == [(INVOKE, "12 testes passaram")]
        assert INVOKE not in _pending() and not expired_errors
```

`tests/test_compaction_isolation.py:174–195`

```python
        assert (gateway_env.recorded_chats[1]["session_id"]
                != gateway_env.recorded_chats[0]["session_id"])
        assert expired_errors == []
        _assert_pending_intact(entry)

        # O resultado tardio continua sendo aceito exatamente uma vez.
        gateway_env.continue_script.append(_text_events(FINAL))
        late, _ = await _run_round(_continuation())
        await _drain_bg()
        assert late["text"] == FINAL
        assert len(gateway_env.recorded_continues) == 1
        assert gateway_env.recorded_continues[0]["invoke_results"] == [
            (INVOKE, "12 testes passaram")]
        assert INVOKE not in _pending()

        gateway_env.chat_script.append(_text_events(
            "Conferi o historico achatado e os 12 testes passaram."))
        dup, _ = await _run_round(_continuation())
        await _drain_bg()
        assert dup.get("text")
        assert len(gateway_env.recorded_continues) == 1
        assert expired_errors == []
```

## Configuração: V1, V2, JSON/JSONC e agente de outro provedor

O assistente mantém o arquivo ativo e grava a sugestão em outro arquivo. O usuário escolhe se altera o agente ao fazer o merge manual.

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

`scripts/muse_facil.py:307–320`

```python
def _compaction_conflict(data):
    if not isinstance(data, dict):
        return False
    agents = data.get("agents")
    if not isinstance(agents, dict):
        return False
    compaction = agents.get("compaction")
    if not isinstance(compaction, dict):
        return False
    model = compaction.get("model")
    # Qualquer escolha existente fora de muse/ é preservada; o valor em si
    # nunca sai daqui (só o booleano), para não expor dado da configuração.
    return (isinstance(model, str) and bool(model.strip())
            and not model.strip().startswith("muse/"))
```

`scripts/muse_facil.py:455–464`

```python
    target = folder / "opencode.json"
    custom = _custom_config_env()
    existing = any((folder / name).exists() for name in _CONFIG_NAMES)
    if not existing and not custom:
        try:
            with target.open("x", encoding="utf-8") as fh:
                fh.write(content)
            return target, True, "none"
        except FileExistsError:
            pass
```

`scripts/muse_facil.py:471–483`

```python
    status = (compaction_conflict_status(folder, custom=custom)
              if version == 2 else "unknown")
    fragment = fragment_for(version, content, status)
    tag = hashlib.sha256(fragment.encode()).hexdigest()[:10]
    suffix = "exemplo.jsonc" if version == 2 else "exemplo.json"
    snippet = folder / f"muse-v{version}-{tag}.{suffix}"
    try:
        with snippet.open("x", encoding="utf-8", newline="\n") as fh:
            fh.write(fragment)
    except FileExistsError:
        if snippet.read_text(encoding="utf-8") != fragment:
            raise SetupError("Já há um exemplo diferente com este nome. Renomeie-o para continuar.")
    return snippet, False, status
```

`tests/test_muse_facil.py:213–228`

```python
            if version == 1:
                # V1 preservado: sem alias de resumo e sem bloco de agentes.
                self.assertEqual(set(data), {"provider"})
                self.assertEqual(set(provider["models"]), {"muse"})
                self.assertEqual(provider["npm"], "@ai-sdk/openai-compatible")
                self.assertIs(provider["models"]["muse"]["tool_call"], True)
            else:
                self.assertEqual(provider["package"],
                                 "@opencode/ai/providers/openai-compatible")
                self.assertEqual(set(provider["models"]), {"muse", "muse-compaction"})
                resumo = provider["models"]["muse-compaction"]
                self.assertEqual(resumo["name"], "Muse • somente resumo")
                self.assertEqual(resumo["limit"], provider["models"]["muse"]["limit"])
                self.assertEqual(resumo["limit"], {"context": 200000, "output": 32768})
                self.assertEqual(data["agents"],
                                 {"compaction": {"model": "muse/muse-compaction"}})
```

`tests/test_muse_facil.py:238–255`

```python
    def test_never_overwrite(self):
        for name in ("opencode.jsonc", "opencode.json", "config.json", "config.jsonc"):
            folder = self.folder / name
            folder.mkdir(parents=True)
            original = folder / name
            raw = (b'// do not reformat\r\n{"custom": 1,}\r\n'
                   if name.endswith(".jsonc") else
                   b'{ "providers": {"other": {"models": {}}}, "custom": 1 }\r\n')
            original.write_bytes(raw)
            dests = set()
            for _ in range(2):
                dest, active = app.save_config(folder, 2, self.state, 18081)
                self.assertFalse(active)
                self.assertNotEqual(original, dest)
                # Existente preservado byte a byte, nas duas chamadas.
                self.assertEqual(original.read_bytes(), raw)
                dests.add(dest)
            self.assertEqual(len(dests), 1)
```

`tests/test_muse_facil.py:359–382`

```python
    def test_conflict_fragment_and_gui_preserve_choice_without_values(self):
        self.folder.mkdir(parents=True)
        original = self.folder / "opencode.jsonc"
        raw = ('// config sintética\n'
               '{"providers": {"provedor-secreto": {"settings": '
               '{"apiKey": "valor-secreto"}}},\n'
               ' "note": "https://example.invalid//x",\n'
               ' "agents": {"compaction": '
               '{"model": "provedor-secreto/modelo-secreto",},},}\n').encode()
        original.write_bytes(raw)
        dests = set()
        for _ in range(2):
            dest, active, status = app._save_config(self.folder, 2, self.state, 18081)
            self.assertEqual(status, "conflict")
            self.assertFalse(active)
            self.assertEqual(original.read_bytes(), raw)
            dests.add(dest)
        self.assertEqual(len(dests), 1)
        text = dest.read_text(encoding="utf-8")
        self.assertIn("CONFLITO DETECTADO", text)
        for segredo in ("provedor-secreto", "modelo-secreto", "valor-secreto"):
            self.assertNotIn(segredo, text)
            self.assertNotIn(segredo, app.config_notice(2, active, status))
        self.assertEqual(fragment_body(text), app.config_for(2, self.state, 18081))
```

## Execução direcionada adicional (já coberta pela suíte)

```text
tests/test_compaction_http.py::test_responses_response_format_requires_alias[both-formats-http] PASSED [ 14%]
tests/test_compaction_http.py::test_responses_response_format_requires_alias[both-formats-sse] PASSED [ 28%]
tests/test_compaction_http.py::test_responses_response_format_requires_alias[invalid-extension-http] PASSED [ 42%]
tests/test_compaction_http.py::test_responses_response_format_requires_alias[invalid-extension-sse] PASSED [ 57%]
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool PASSED [ 71%]
tests/test_muse_facil.py::SetupTests::test_conflict_fragment_and_gui_preserve_choice_without_values PASSED [ 85%]
tests/test_muse_facil.py::SetupTests::test_never_overwrite PASSED        [100%]
====================== 7 passed, 29 deselected in 2.17s =======================
```

## SHA-256 dos seis arquivos da revisão e dos trechos complementares

```text
ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e docs/COMPACTION.md
85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded docs/P0-42765a8c.md
25ffd1d7eea54d1bcb5a504efc7a872f8ced6581b7540d0c197dcdeca7d3b765 docs/RESULTADOS-42765a8c.md
6847fba7747703d6fc9c7d106828c442f120b6a902894f35297ea632f7a2caf2 docs/auditar_p0_42765a8c.py
66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741 server.py
1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34 tests/test_compaction_http.py
6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  tests/test_muse_facil.py
```

## Conferência independente dos bytes

Na raiz do checkout testado, o código abaixo recompõe o manifesto de 142
arquivos a partir dos 139 originais e dos três documentos adicionais da revisão.
Os hashes são dos bytes locais do Windows, incluindo os finais de linha.

```python
from pathlib import Path
from hashlib import sha256
import subprocess

doc = Path("docs/P0-42765a8c.md").read_text(encoding="utf8")
raw = doc.split("## Manifesto corrigido", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
old = {p: h for h, p in (row.split("  ", 1) for row in raw.splitlines())}
paths = set(old) | {"docs/P0-42765a8c.md", "docs/RESULTADOS-42765a8c.md",
                    "docs/auditar_p0_42765a8c.py"}
current = {p: sha256(Path(p).read_bytes()).hexdigest() for p in sorted(paths)}
changed = {p for p in old if old[p] != current[p]}
assert changed == {"scripts/estado_externo.py", "tests/test_estado_externo.py"}
for p in changed:
    blob = subprocess.check_output(["git", "show", "c207ac0:" + p])
    assert sha256(blob.replace(b"\n", b"\r\n")).hexdigest() == old[p]
manifest = "".join(f"{h}  {p}\n" for p, h in current.items())
assert len(current) == 142
assert sha256(manifest.encode()).hexdigest() == "bf63a2d685f25b79933bab90be57eeb105cfb899c275dc34d2e661df57832f3a"
```
