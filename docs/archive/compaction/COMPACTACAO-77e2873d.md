# Compactação — revisão externa `77e2873d892fd88f1c7ee4464f7ba68107ce1a8b8a678342c33914e0889ac0a8`

O único arquivo adicionado na entrada foi `docs/PROVA-301ef9ce.md` (360 linhas,
SHA-256 local `beb736691c5fa20716ef30ee3e6a8376f0d599c71acd0a74a017c08152058415`).
O manifesto incorporado ali identifica a árvore testada. Reconstruí essa árvore
com `git archive` de `2f6864c3885186f3d8a6c0305eb711bedc4dd1f7` e os finais de linha do checkout.
Executei a matriz e a suíte em dois estados, sempre em cópias e perfis temporários
com adaptador sintético. Os 142 arquivos de cada cópia foram comparados byte a
byte antes e depois. Só a matriz de testes mudou; servidor e adaptador são os mesmos.

## Saídas diretas em 27/12/2026 UTC, sem barras de progresso

Entrada 77e2873d, SHA-256 do manifesto de 142 arquivos: `bf63a2d685f25b79933bab90be57eeb105cfb899c275dc34d2e661df57832f3a`.

```text
2026-12-27T16:42:40.251173+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1176 passed in 14.38s
2026-12-27T16:42:55.825799+00:00 exit = 0
2026-12-27T16:43:36.406585+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3214 passed, 4 skipped, 27 subtests passed in 695.14s (0:11:35)
2026-12-27T16:55:13.918938+00:00 exit = 0
```

Entrega com mais 29 casos na matriz. SHA-256 do manifesto: `47cf369c8941293fe9fdc8a3bfc326842c4336e7297acea2c398e50851a1519b`.
O único delta executável é `tests/test_compaction_http.py`, aplicado com `git apply`
antes do pytest. SHA-256 do diff: `97023e5fcda579925f2992d9498ac37ab5d08f8362430925e60aa2921425f710`.

```text
2026-12-27T16:43:36.787658+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
1205 passed in 16.37s
2026-12-27T16:43:54.407204+00:00 exit = 0
2026-12-27T16:43:30.671953+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3243 passed, 4 skipped, 27 subtests passed in 691.06s (0:11:31)
2026-12-27T16:55:04.023617+00:00 exit = 0
2026-12-27T16:43:30.671953+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
93 passed, 27 subtests passed in 5.57s
2026-12-27T16:43:37.393853+00:00 exit = 0
2026-12-27T16:43:36.756811+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
2026-12-27T16:44:27.479643+00:00 exit = 0
```

Os quatro skips dependem de symlinks ou modo POSIX no Windows. As sondas
injetam a frase de falha e esperam 502. O aceite e a aplicação no Desktop
2.6.6 continuam pendentes. O limite é de 524.288 caracteres agregados,
não de bytes ou de memória total do processo.

## Uma geração, texto retido até o terminal

O desvio da rota ocorre antes do consumo de ferramenta. O cliente usa zero
reenvios. Fragmentos de texto só entram no buffer enquanto couberem.

`server.py:6748–6753`

```python
    if _compaction_signal(body) is not None:
        async with aclosing(_run_compaction_round(
                request, body, protocol, result, turn_id=turn_id)) as isolated:
            async for item in isolated:
                yield item
        return
```

`server.py:6454–6460`

```python
                    result["summary_started"] = True
                    events = chat_events(
                        request, entry.client, prompt,
                        session_id=session_id, items=items,
                        media_seen=set(), turn_id=turn_id,
                        task_tracking=False, single_generation=True,
                        render_media=False, ping_until_output=True)
```

`server.py:4848–4850`

```python
        send = (getattr(client, "chat_once", client.chat)
                if single_generation else client.chat)
        agen = send(session_id, prompt, items=items)
```

`muse/client.py:2776–2778`

```python
    def chat_once(self, session_id: str, message: str, items=None):
        """Resumo descartável: inclusive reset antes do primeiro delta é final."""
        return self.chat(session_id, message, items=items, _retries=0)
```

`server.py:6086–6092`

```python
_SUMMARY_MAX_CHARS = 512 * 1024
_PROVIDER_FAILURE = "Encontrei um problema ao responder. Tente novamente."


def _failure_text(text: str) -> bool:
    return isinstance(text, str) and (
        unicodedata.normalize("NFC", text.strip()) == _PROVIDER_FAILURE)
```

`server.py:6466–6470`

```python
                            if kind == "truncated":
                                truncated = True
                                continue
                            if kind == "disconnected":
                                raise _SummaryError("cancelled")
```

`server.py:6494–6503`

```python
                            text = extract_text(ev)
                            if not isinstance(text, str):
                                raise _SummaryError("invalid_summary_format")
                            if text:
                                chars += len(text)
                                if chars > _SUMMARY_MAX_CHARS:
                                    raise _SummaryError("summary_too_large")
                                parts.append(text)
                    finally:
                        await events.aclose()
```

`server.py:6518–6526`

```python
    finally:
        full = result["text"] = "".join(parts)
        result["calls"] = None
        result["truncated"] = truncated or status != "completed"
        result["summary_terminal"] = status == "completed"
    result["summary_reason"] = _summary_reason(status, truncated, full, spec)
    if result["summary_reason"] == "ok":
        # Publish once, after release of pool, lock and disposable session.
        yield ("text", full)
```

`server.py:6321–6345`

```python
def _summary_reason(status, truncated, text, spec=None):
    stop_reason = _summary_stop_reason(status)
    if stop_reason:
        return stop_reason
    if status == "failed":
        return status
    if truncated:
        return "truncated"
    if status is None:
        return "missing_terminal"
    if status != "completed":
        return "invalid_terminal"
    # The SSE transport encodes after yield. Reject an undeliverable
    # aggregate here, before any protocol publishes text or records success.
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return "invalid_summary_encoding"
    if not text.strip():
        return "empty_summary"
    if _failure_text(text):
        return "provider_failure_text"
    if spec and not _summary_json_valid(text, spec):
        return "invalid_summary_format"
    return "ok"
```

`server.py:8514–8519`

```python
        if compaction and result.get("summary_reason") != "ok":
            raise _SummaryError(result.get("summary_reason", "missing_terminal"))
        ok = True
    except (GeneratorExit, asyncio.CancelledError):
        result["turn_reason"] = "cancelled"
        raise
```

## Erro e cancelamento nas três APIs

Em HTTP o erro interrompe o processamento antes da resposta válida. Em SSE já
aberto, cada protocolo retorna o erro antes do terminal de sucesso. Responses
só registra o texto pelo caminho de sucesso. Journal e métricas podem guardar
o motivo da falha. O teste de cancelamento ASGI interrompe a requisição com
texto parcial, antes do terminal, e observa os bytes efetivamente enviados.

`server.py:9008–9015`

```python
    except _SummaryError as exc:
        if first and not committed:
            raise
        yield _sse({"error": {"message": str(exc), "type": exc.error_type,
                              "code": exc.kind}})
        return
    finally:
        await agen.aclose()
```

`server.py:9905–9912`

```python
    except _SummaryError as exc:
        if not started and not committed:
            raise
        yield ev("error", {"type": "error", "error": {
            "type": exc.error_type, "message": str(exc)}})
        return
    finally:
        await agen.aclose()
```

`server.py:9635–9641`

```python
    try:
        async for _ in agen:
            pass
    except MuseError as e:
        return _generation_error(e, _oa_err)
    finally:
        await agen.aclose()
```

`server.py:9660–9665`

```python
    # Render a summary before making its previous_response_id reusable.
    rendered = JSONResponse(response) if compaction else response
    responses_bridge.remember_response(
        meta["response_id"],
        responses_bridge.messages_for_store(chat["messages"], text, calls))
    return rendered
```

`muse/responses_bridge.py:831–836`

```python
    except Exception as e:
        yield failed_sse(meta, e)
        return
    finally:
        try:
            await agen.aclose()
```

`muse/responses_bridge.py:913–919`

```python
    on_complete = meta.get("on_complete")
    if on_complete is not None:
        try:
            on_complete(emitted, calls)
        except Exception as e:
            _log(f"on_complete falhou: {e!r}")
    yield emit("response.completed",
```

`tests/test_compaction_http.py:111–117`

```python
def _run(fake, monkeypatch, protocol, stream, events, *, number_literal=None, **options):
    remembered = []
    monkeypatch.setattr(
        server.responses_bridge, "remember_response",
        lambda response_id, messages: remembered.append(
            (response_id, messages)))
    fake.chat_script.append(copy.deepcopy(events))
```

`tests/test_compaction_http.py:128–132`

```python
    response = asyncio.run(scenario())
    # Uma unica geracao: sem retry, nudge ou continuation escondidos.
    assert len(fake.recorded_chats) == 1
    assert fake.recorded_continues == []
    return response, remembered
```

`tests/test_compaction_http.py:157–202`

```python
def _assert_invalid(protocol, stream, response, remembered, forbidden):
    # Nada invalido e entregue nem guardado para previous_response_id.
    assert remembered == []
    assert forbidden not in response.text
    if not stream or response.status_code == 502:
        assert response.status_code == 502, response.text
        payload = response.json()
        assert payload.get("error"), payload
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
        assert any(payload.get("error") for _event, payload in frames)
        choices = [choice for _event, payload in frames
                   for choice in payload.get("choices") or []
                   if isinstance(choice, dict)]
        assert not any(choice.get("finish_reason") for choice in choices)
        assert not any((choice.get("delta") or {}).get("content")
                       for choice in choices)
    elif protocol == "responses":
        assert types[-1] == "response.failed", types
        assert "response.completed" not in types
        assert "response.incomplete" not in types
        assert not any(
            payload.get("delta") for _event, payload in frames
            if payload.get("type") == "response.output_text.delta")
        assert not any(
            payload.get("text") for _event, payload in frames
            if payload.get("type") == "response.output_text.done")
    else:
        assert "error" in types, types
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

`tests/test_compaction_http.py:261–269`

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

`tests/test_compaction_http.py:283–303`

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

`tests/test_compaction_http.py:1051–1064`

```python
@pytest.mark.parametrize("protocol", ["chat", "responses", "anthropic"])
@pytest.mark.parametrize("stream", [False, True], ids=["http", "sse"])
@pytest.mark.parametrize("overflow", [False, True], ids=["exact", "one-over"])
def test_limite_de_memoria(gateway_env, monkeypatch, protocol, stream, overflow):
    assert server._SUMMARY_MAX_CHARS == 512 * 1024
    prefix = "x" * (server._SUMMARY_MAX_CHARS - 1)
    fragments = [prefix, "á"] + (["!"] if overflow else [])
    response, stored = _run(gateway_env, monkeypatch, protocol, stream, _events(fragments))
    if overflow:
        _assert_invalid(protocol, stream, response, stored, "x" * 32)
        assert "summary_too_large" in response.text
    else:
        _assert_valid(protocol, stream, response, stored, prefix + "á")
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())
```

`tests/test_compaction_http.py:1120–1129`

```python
    asyncio.run(scenario())
    wire = b"".join(sent).decode()
    assert len(starts) == 1 and closed == starts
    assert not stored and not gateway_env.recorded_continues
    assert PARCIAL not in wire
    for marker in ("[DONE]", "response.completed", "message_stop", "response.output_text.delta",
                   "content_block_delta", '"finish_reason":"stop"'):
        assert marker not in wire
    assert not metrics[-1]["ok"] and metrics[-1]["outcome"] == "cancelled"
    assert not any(lock.locked() for lock in server.state["conv_locks"].values())
```

## Histórico longo: preservar instruções e descartar o modelo falso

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

`server.py:6425–6435`

```python
    for field in ("tools", "tool_choice", "gateway_task", "request_kind"):
        clean_body.pop(field, None)
    try:
        prompt, _tools, items = await build_prompt(
            clean_body, protocol, compaction=True)
    except ValueError:
        raise _SummaryError("invalid_summary_context") from None
    prompt += "\n\n" + (_SUMMARY_FIDELITY if alias else COMPACTAO_GUIA)
    if spec:
        prompt += "\n\nRetorne somente JSON valido, sem Markdown nem texto adicional."
        prompt += (_json_schema_prompt_block(spec, exact=True) if spec["type"] == "json_schema"
```

`muse/bridge.py:954–959`

```python
        if summary:
            # Preserve system/developer and the final request as whole blocks.
            # Never infer a template from headings in earlier exchanges.
            reserve = len("\n\n".join(body_clean[-2:]))
            if len(sys_text) + 2 + reserve > max_chars:
                raise ValueError("summary instructions exceed context")
```

`tests/test_compaction_isolation.py:381–403`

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
        for marker in ("Secret-A", "Secret-B"):
            prompt, = [p for p in prompts if marker in p]
            assert f"## {marker} then ## Next" in prompt
            assert "Return <summary> only." in prompt
            assert "Fake template" not in prompt
            assert "Estruture o resumo" not in prompt

    asyncio.run(scenario())
```

## Migração V2 e reversão

Trecho literal de `docs/COMPACTION.md:134–178`:

No assistente, selecione V2. Deixe `muse/muse` para conversa, ferramentas,
revisão e subagentes. Uma configuração nova já escolhe o alias para resumos.
A V1 continua usando `provider` e `options`, sem o agente V2.

Se já existe JSON ou JSONC, o assistente grava um fragmento separado
`muse-v2-*.exemplo.jsonc` ([exemplo completo](../../../opencode-v2.example.jsonc)).
Na V2, o assistente verifica `agents.compaction.model` nos arquivos `opencode.json`,
`opencode.jsonc`, `config.json` e `config.jsonc` da pasta selecionada. A janela e
o fragmento exibem **CONFLITO DETECTADO** quando encontram uma seleção fora de
`muse/`, sem mostrar seu valor. Se não houver conflito, o aviso é diferente.
Arquivos ilegíveis ou acima de 2 MiB e configurações personalizadas exigem
conferência manual. A verificação local não resolve sobreposições do projeto.
Guarde uma cópia do original. Se `providers.muse` já está funcionando,
mescle **só** as duas entradas abaixo, preservando comentários, limites do
modelo real, referências de chave e demais opções. Não duplique chaves.
Se `agents.compaction` já usa outro provedor, mantenha a escolha do operador:
o agente pode encaminhar históricos de outras sessões ao provedor selecionado.

```json
{
  "providers": {
    "muse": {
      "models": {
        "muse-compaction": {
          "name": "Muse • somente resumo",
          "limit": { "context": 200000, "output": 32768 }
        }
      }
    }
  },
  "agents": {
    "compaction": {
      "model": "muse/muse-compaction"
    }
  }
}
```

Nesse exemplo, `agents.compaction.model` seleciona o provider `muse` e
o model `muse-compaction`. O gateway tambem aceita o model ja sem
prefixo, `muse-compaction`, quando o cliente o envia dessa forma.

Para desfazer, restaure o valor anterior de `agents.compaction.model`
(ou remova apenas o campo adicionado) e remova somente o alias criado em
`providers.muse.models`. Preserve o modelo de chat e os outros agentes.

## Comparação reproduzível dos dois estados

Na raiz do checkout Windows, o código abaixo usa os caminhos do manifesto
anterior. Verifica a referência de entrada, o arquivo de teste original, o
patch efetivo e o arquivo final. As saídas de documentação desta entrega
ficam fora dos 142 insumos.

```python
from pathlib import Path
from hashlib import sha256
from subprocess import check_output

base = "2f6864c3885186f3d8a6c0305eb711bedc4dd1f7"
test = "tests/test_compaction_http.py"
def sha(b):
    return sha256(b).hexdigest()

report = Path("docs/PROVA-301ef9ce.md").read_bytes()
assert sha(report) == "beb736691c5fa20716ef30ee3e6a8376f0d599c71acd0a74a017c08152058415"
doc = Path("docs/P0-42765a8c.md").read_text(encoding="utf8")
rows = doc.split("## Manifesto corrigido", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
paths = {line.split("  ", 1)[1] for line in rows.splitlines()}
paths.update(["docs/P0-42765a8c.md", "docs/RESULTADOS-42765a8c.md", "docs/auditar_p0_42765a8c.py"])
assert len(paths) == 142
def manifest(matrix):
    return sha("".join(f"{sha(matrix if p == test else Path(p).read_bytes())}  {p}\n"
                       for p in sorted(paths)).encode())

assert manifest(check_output(["git", "show", base + ":" + test])) == "bf63a2d685f25b79933bab90be57eeb105cfb899c275dc34d2e661df57832f3a"
assert manifest(Path(test).read_bytes()) == "47cf369c8941293fe9fdc8a3bfc326842c4336e7297acea2c398e50851a1519b"
delta = check_output(["git", "-c", "core.autocrlf=false", "diff", "--no-ext-diff", base, "--", test])
assert sha(delta) == "97023e5fcda579925f2992d9498ac37ab5d08f8362430925e60aa2921425f710"
```
