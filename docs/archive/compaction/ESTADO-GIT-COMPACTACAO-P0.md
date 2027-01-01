# Estado Git final — compactação P0

## Parada em error.status e payload.error.status

Base `9be6e35cb6d830ea5475b9c4d58105113eb34324`. [Patch cumulativo](COMPACTACAO-P0.patch) SHA-256 `c9f51d61f5b33eb6d61efd76ebdce2539babf5e620a1d4ad4f99805b3c6f25af`.
Referência `dd0cff4dca3826c78d5d3714b97b3a04fa4abb6b1a157a57cadc28fb0daf6d68`. Na base com o patch anterior `e08a7b03e46ca3cc52921ba7c897cf502d65abdc8cf62dd1e57678b02a338e5c` e apenas o teste HTTP atualizado: `72 failed, 796 passed in 10.81s`. [Validação completa](VALIDACAO-COMPACTACAO-P0.md).

Após o parcial, `delta.message_done` informa `payload.status=completed`, mas o objeto de erro contém uma parada. A matriz inclui 72 casos com e sem HTTP e seis controles de cota explícita. O 200 indica SSE aberto por ping e encerrado com erro. Nenhum parcial publicado, terminal de sucesso ou armazenamento. As linhas de código referem-se à cópia isolada com o patch aplicado.

```text
API modo origem HTTP tipo código motivo_métricas motivo_journal desfecho terminal armazenamentos
chat HTTP done_nested_root_interrupted_plain 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_nested_root_interrupted_plain 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_nested_root_interrupted_plain 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_nested_root_interrupted_plain 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_nested_root_interrupted_plain 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_nested_root_interrupted_plain 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_nested_root_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_nested_root_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_nested_root_interrupted_503 503 overloaded_error - interrupted interrupted failure incomplete 0
chat SSE done_nested_root_interrupted_503 200 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_nested_root_interrupted_503 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_nested_root_interrupted_503 200 overloaded_error - interrupted interrupted failure incomplete 0
chat HTTP done_nested_root_cancelled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_root_cancelled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_root_cancelled_plain 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_root_cancelled_plain 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_root_cancelled_plain 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_root_cancelled_plain 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_root_cancelled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_root_cancelled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_root_cancelled_503 503 overloaded_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_root_cancelled_503 200 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_root_cancelled_503 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_root_cancelled_503 200 overloaded_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_root_canceled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_root_canceled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_root_canceled_plain 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_root_canceled_plain 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_root_canceled_plain 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_root_canceled_plain 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_root_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_root_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_root_canceled_503 503 overloaded_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_root_canceled_503 200 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_root_canceled_503 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_root_canceled_503 200 overloaded_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_payload_interrupted_plain 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_nested_payload_interrupted_plain 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_nested_payload_interrupted_plain 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_nested_payload_interrupted_plain 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_nested_payload_interrupted_plain 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_nested_payload_interrupted_plain 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_nested_payload_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_nested_payload_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_nested_payload_interrupted_503 503 overloaded_error - interrupted interrupted failure incomplete 0
chat SSE done_nested_payload_interrupted_503 200 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_nested_payload_interrupted_503 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_nested_payload_interrupted_503 200 overloaded_error - interrupted interrupted failure incomplete 0
chat HTTP done_nested_payload_cancelled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_payload_cancelled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_payload_cancelled_plain 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_payload_cancelled_plain 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_payload_cancelled_plain 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_payload_cancelled_plain 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_payload_cancelled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_payload_cancelled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_payload_cancelled_503 503 overloaded_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_payload_cancelled_503 200 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_payload_cancelled_503 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_payload_cancelled_503 200 overloaded_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_payload_canceled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_payload_canceled_plain 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_payload_canceled_plain 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_payload_canceled_plain 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_payload_canceled_plain 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_payload_canceled_plain 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_payload_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_nested_payload_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_nested_payload_canceled_503 503 overloaded_error - cancelled cancelled cancelled incomplete 0
chat SSE done_nested_payload_canceled_503 200 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_nested_payload_canceled_503 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_nested_payload_canceled_503 200 overloaded_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_nested_payload_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP done_nested_payload_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP done_nested_payload_interrupted_quota 503 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE done_nested_payload_interrupted_quota 200 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE done_nested_payload_interrupted_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE done_nested_payload_interrupted_quota 200 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
```

### Diff conferido no patch

`server.py` (linhas 878–914 do patch)
```diff
+def _summary_structured_error(status, envelopes, *, stop_reason=None):
+    """Transport selects the HTTP status/type; a known cause selects the code."""
+    causes = []
+    # Keep scanning after a stop: a specific provider cause can still win.
+    explicit_stop = None
+    for key in ("code", "kind", "type", "status_code", "status"):
+        for obj in envelopes:
+            value = obj.get(key)
+            if key in ("code", "kind", "type") and not explicit_stop:
+                explicit_stop = _summary_stop_reason(value)
+            if key in ("status_code", "status") and _summary_http_status(value):
+                continue
+            resolved = _summary_status(value)
+            if resolved:
+                cause = _SUMMARY_ERRORS[resolved][1]
+                if isinstance(value, str) and value.strip().lower() == "pool_busy":
+                    cause = "pool_busy"
+                causes.append(cause)
+    if not causes:
+        # A stop has no intrinsic HTTP status.
+        stop_reason = explicit_stop or stop_reason
+        if stop_reason:
+            return _SummaryError(stop_reason, status or 502)
+        if status:
+            return _SummaryError(_SUMMARY_ERRORS.get(status, (None, "provider_error"))[1],
+                                 status)
+        return None
+
+    # A quota code refines generic throttling even across nested envelopes.
+    reason = causes[0]
+    if "insufficient_quota" in causes:
+        reason = "insufficient_quota"
+        if status is None and "rate_limit_exceeded" in causes:
+            status = 429
+    elif "pool_busy" in causes and (status == 429 or reason == "rate_limit_exceeded"):
+        reason = "pool_busy"
+    return _SummaryError(reason, status or _SUMMARY_STATUS[reason])
```

`server.py` (linhas 938–996 do patch)
```diff
+def _summary_stop_reason(status):
+    if isinstance(status, str):
+        status = status.strip().lower()
+    if status in ("canceled", "cancelled"):
+        return "cancelled"
+    if status == "interrupted":
+        return "interrupted"
+
+
+def _summary_event_error(ev):
+    """Only inspect structured envelopes, never JSON quoted in a text delta."""
+    payload = ev.get("payload")
+    if not isinstance(payload, dict):
+        payload = {}
+    name = ev.get("event")
+    error = payload.get("error") or ev.get("error")
+    explicit_error = ev.get("type") == "error" or name in ("error", "delta.error")
+    # Status events may carry just a provider code. Let the structured
+    # classifier distinguish those from progress; ignore ordinary data deltas.
+    if name and name not in ("task.status", "delta.message_done") and not (explicit_error or error):
+        return None
+    stop_reason = None
+    if name == "task.status":
+        stop_reason = (_summary_stop_reason(payload.get("status"))
+                       or _summary_stop_reason(ev.get("status")))
+        explicit_error = explicit_error or any(
+            obj.get("status") in ("failed", "error") for obj in (payload, ev))
+    # Resolve transport and cause separately. An outer code can refine an
+    # inner rate_limit_error (or vice versa); neither error envelope shadows
+    # the other. Numeric status is authoritative, including HTTP 429.
+    errors = [obj for obj in (payload.get("error"), ev.get("error"))
+              if isinstance(obj, dict)]
+    envelopes = [*errors, payload, ev]
+    status = next((s for obj in envelopes for key in ("status_code", "status")
+                   if (s := _summary_http_status(obj.get(key)))), None)
+    # _summary_reason sees only payload.status. Never defer a failure on
+    # the outer envelope to it, even if the payload claims completion.
+    if name == "delta.message_done":
+        outer = ev.get("status")
+        stop_reason = _summary_stop_reason(outer)
+        # Refine generic failures before falling back to their default
+        # reason. A plain payload-only stop still goes to _summary_reason.
+        if status or outer in ("failed", "error") or explicit_error or error:
+            stop_reason = _summary_stop_reason(payload.get("status")) or stop_reason
+        if not stop_reason and outer in ("failed", "error"):
+            stop_reason = "failed" if outer == "failed" else "provider_error"
+    # Nested errors carry their own status, independent of message completion.
+    # Use the same payload.error-first order as for the HTTP transport.
+    for obj in errors:
+        nested_stop = _summary_stop_reason(obj.get("status"))
+        if nested_stop:
+            stop_reason = nested_stop
+            break
+    failure = _summary_structured_error(status, envelopes, stop_reason=stop_reason)
+    if failure:
+        return failure
+    if not explicit_error and not error:
+        return None  # Ordinary metadata or a terminal handled by _summary_reason.
+    return MuseError(kind=payload.get("kind"))
```

`tests/test_compaction_http.py` (linhas 2364–2373 do patch)
```diff
+    *[(f"done_nested_{where}_{value}_{transport}", http, category, reason)
+      for where in ("root", "payload")
+      for value, reason in (("interrupted", "interrupted"), ("cancelled", "cancelled"),
+                            ("canceled", "cancelled"))
+      for transport, http, category in (("plain", 502, "api_error"),
+                                        ("503", 503, "overloaded_error"))],
+    ("done_nested_payload_interrupted_quota", 503, "overloaded_error", "insufficient_quota"),
+    ("task_root_error", 402, "billing_error", "insufficient_quota"),
+    ("task_failed", 402, "billing_error", "insufficient_quota"),
+    ("task_failed_only", 502, "api_error", "provider_error"),
```

`tests/test_compaction_http.py` (linhas 2452–2452 do patch)
```diff
+        yield _events(["PRIVATE_PARTIAL"])[0]
```

`tests/test_compaction_http.py` (linhas 2505–2516 do patch)
```diff
+        elif source.startswith("done_nested_"):
+            where, value, transport = source.removeprefix("done_nested_").split("_")
+            event = {"type": "event", "event": "delta.message_done",
+                     "payload": {"status": "completed"}}
+            nested = {"status": value}
+            if transport != "plain":
+                nested["status_code"] = 503
+            if transport == "quota":
+                event["code"] = "insufficient_quota"
+            envelope = event if where == "root" else event["payload"]
+            envelope["error"] = nested
+            yield event
```

`tests/test_compaction_http.py` (linhas 2636–2636 do patch)
```diff
+        yield _events([])[-1]
```

`tests/test_compaction_http.py` (linhas 2647–2684 do patch)
```diff
+    assert sends == [True] and not stored and not gateway_env.recorded_continues
+    assert "PRIVATE" not in response.text + json.dumps([hist, journal])
+    if stream:
+        _assert_invalid(protocol, True, response, stored, "PRIVATE")
+        assert response.status_code == 200 and "[DONE]" not in response.text
+        event, payload = _sse_frames(response.text)[-1]
+        if protocol == "responses":
+            assert event == "response.failed"
+            assert payload["response"]["status"] == "failed"
+            assert payload["response"]["output"] == [] and not payload["response"].get("output_text")
+            error = payload["response"]["error"]
+        else:
+            error = payload["error"]
+    else:
+        assert response.status_code == status
+        assert not {"choices", "output", "output_text", "content", "stop_reason"} & response.json().keys()
+        error = response.json()["error"]
+    if protocol != "responses" or not stream:
+        assert error["type"] == category
+    if protocol != "anthropic":
+        assert error["code"] == code
+    else:
+        assert error["message"] == f"Falha de compactacao: {code}"
+    assert hist[-1]["ok"] is journal[-1]["ok"] is False
+    assert hist[-1]["reason"] == journal[-1]["reason"] == code
+    if code in ("cancelled", "interrupted") or source.startswith(("done_", "task_")):
+        outcome = "cancelled" if code == "cancelled" else "failure"
+        assert hist[-1]["outcome"] == journal[-1]["outcome"] == outcome
+        assert hist[-1]["terminal"] == journal[-1]["terminal"] == "incomplete"
+    rid = response.headers["x-request-id"]
+    assert journal[0]["request_id"] == journal[-1]["request_id"] == rid
+    assert hist[-1]["request_id"] == rid
+    assert journal[0]["id"] == journal[-1]["id"] == hist[-1]["turn_id"]
+    captured = capsys.readouterr()
+    assert "PRIVATE" not in captured.out + captured.err
+    print(protocol, "SSE" if stream else "HTTP", source, response.status_code,
+          error.get("type", "-"), error.get("code", "-"), hist[-1]["reason"],
+          journal[-1]["reason"], hist[-1]["outcome"], hist[-1]["terminal"], len(stored))
```

### Demais critérios do patch

Linhas literais sem recuo: P = patch; S = server.py aplicado. [Migração e reversão](../../COMPACTION.md#opencode-v2).

```text

C01 V2 e migração
P489 provider["models"]["muse-compaction"] = {
P490 "name": "Muse • somente resumo", "limit": dict(limit)}
P492 "agents": {"compaction": {"model": "muse/muse-compaction"}}}
P553 with snippet.open("x", encoding="utf-8", newline="\n") as fh:
P1736 self.assertEqual(original.read_bytes(), raw)
P1780 self.assertNotIn("muse-compaction", dest.read_text(encoding="utf-8"))

C02 Sinais explícitos
S6019 if body.get("request_kind") == "compaction":
S6022 if model and model in _compaction_models():
P3058 assert not server._compaction_signal(_summary_body(signal=None))

C03 Formato do cliente vs. guia legado
P1103 prompt += "\n\n" + (_SUMMARY_FIDELITY if spec or alias in _compaction_models()
P1104 else COMPACTAO_GUIA)
P1612 assert f"## {marker} then ## Next" in prompt
P1615 assert "Estruture o resumo" not in prompt

Sessão e ferramenta pendente
S6325 pool_key = f"compact:{conv_key}"
S6362 async with lock:
S6363 async with pool.acquire(
S6364 pool_key, drop_on_session_error=True) as entry:
P1123 session_id = await entry.client.open_session()
S6421 entry.client.forget_session(session_id)
P1586 assert len(gateway_env.recorded_continues) == 1
P1588 assert delivery["session_id"] == gateway_env.recorded_chats[0]["session_id"]
P1590 assert INVOKE not in _pending() and not expired_errors
P2809 assert len(forgotten) == 1

C04 Geração única e terminal
P439 return self.chat(session_id, message, items=items, _retries=0)
P1130 task_tracking=False, single_generation=True,
P1171 parts.append(text)
P1186 full = result["text"] = "".join(parts)
P1191 result["summary_reason"] = _summary_reason(status, truncated, full, spec)
P1192 if result["summary_reason"] == "ok":
P1194 yield ("text", full)
P2764 assert len(harness.sends) == 1

C05 Igualdade integral
P817 _PROVIDER_FAILURE = "Encontrei um problema ao responder. Tente novamente."
P822 unicodedata.normalize("NFC", text.strip()) == _PROVIDER_FAILURE)
P2064 pytest.param(["Citação: ", MSG], "Citação: " + MSG, id="citacao"),
P2065 pytest.param(["A" * 52], "A" * 52, id="52-legitimos"),
P3112 assert response.json()["choices"][0]["message"]["content"] == text

Erros HTTP/SSE
P874 self.error_type = _SUMMARY_ERRORS.get(status, ("api_error", reason))[0]
P875 self.responses_code = reason
P908 if "insufficient_quota" in causes:
P909 reason = "insufficient_quota"
P914 return _SummaryError(reason, status or _SUMMARY_STATUS[reason])
P463 error = {"code": getattr(exc, "responses_code", "server_error"),
P2608 yield {"type": "error", "status_code": 503, "code": "insufficient_quota"}
P2647 assert sends == [True] and not stored and not gateway_env.recorded_continues
P2654 assert event == "response.failed"
P2297 assert response.status_code == status
P2667 assert error["code"] == code
P2671 assert hist[-1]["reason"] == journal[-1]["reason"] == code

Correlação e privacidade
P605 scope["muse.request_id"] = rid
P1282 diagnostics["request_id"] = scope["muse.request_id"]
P2676 rid = response.headers["x-request-id"]
P2843 assert "PRIVATE_CLIENT" not in journal + history
P2849 assert start["request_id"] == end["request_id"] == turns[i]["request_id"] == rid
P2877 assert "PRIVATE" not in raw and MSG not in raw
```

## Evidência direta: execução isolada, sem Desktop

Mesma base e [patch](COMPACTACAO-P0.patch) da revisão curta. As 17 entradas da suíte foram conferidas por SHA-256 com os bytes aplicados. Abaixo, o final da saída da suíte e o stdout da sonda dos três workers descartáveis (adaptador falso, porta 0, PyInstaller 6.22.3). O 502 é o resultado esperado para a frase de falha.

```text
2026-12-27T02:58:35.731455+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests -rs --tb=short
.............                                                            [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
2887 passed, 4 skipped, 2 subtests passed in 240.92s (0:04:00)
exit = 0
$ python -B tests/probe_compaction_startup.py
MuseGateway.exe SHA256 0b5b7e73b3805eb6f9a7c45191d0207cdb7de859903acd51549b3a4d5ff61030
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340293.1442962, "turn_id": "a97854956dcb4268", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340296.1057193, "turn_id": "78ef10be0bab4c59", "dur_ms": 0, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340297.6766102, "turn_id": "321e441d7d6b4cfb", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
```

### Captura do perfil V2 e das falhas

Sete casos adicionais executados **na cópia com o patch aplicado**, após os 87 + 868 testes. A sonda lê o JSON recebido pelo handler ASGI, não o catálogo. Colunas: método, caminho, `model`, `request_kind`, HTTP, rota, sinal. `None` indica ausência. O simulador escolhe o modelo do agente V2 e envia também controles sem converter o alias inválido para `muse`. Gateway real em processo, cliente e provedor simulados. A seleção pelo Desktop não foi testada.

SSE: todos os eventos de dados, na ordem, após ping e texto parcial sem terminal. 200 é o transporte aberto; `saved` conta respostas armazenadas. LIMIT mede caracteres do resumo, não bytes do processo. CANCEL interrompe a tarefa durante a espera pelo próximo fragmento. Saída selecionada de `pytest -rP` (sem logs internos):

```text
$ python -B -m pytest -q -p no:cacheprovider tests/test_p0_receipt.py -rP --tb=short
ASGI POST /v1/chat/completions muse-compaction None 200 compaction model=muse-compaction
ASGI POST /v1/chat/completions invalid-alias None 200 normal None
ASGI POST /v1/chat/completions None None 200 normal None
ASGI POST /v1/chat/completions muse None 200 normal None
SSE chat 200 ['error'] missing_terminal saved 0
SSE responses 200 ['response.created', 'response.in_progress', 'response.failed'] missing_terminal saved 0
SSE anthropic 200 ['error'] missing_terminal saved 0
LIMIT 524288 200
LIMIT 524289 502
CANCEL closed forgotten locked outcome 1 1 0 cancelled
7 passed in 1.64s
exit = 0
```

### Implementação conferida na cópia aplicada

Blocos contínuos, sem omissões internas. A validação ocorre após a saída da trava e do pool. Os três tratadores SSE encerram o gerador no erro antes dos eventos de sucesso.

`server.py:6059–6065`

```python
_SUMMARY_MAX_CHARS = 512 * 1024
_PROVIDER_FAILURE = "Encontrei um problema ao responder. Tente novamente."


def _failure_text(text: str) -> bool:
    return isinstance(text, str) and (
        unicodedata.normalize("NFC", text.strip()) == _PROVIDER_FAILURE)
```

`server.py:6121–6298`

```python
def _summary_structured_error(status, envelopes, *, stop_reason=None):
    """Transport selects the HTTP status/type; a known cause selects the code."""
    causes = []
    # Keep scanning after a stop: a specific provider cause can still win.
    explicit_stop = None
    for key in ("code", "kind", "type", "status_code", "status"):
        for obj in envelopes:
            value = obj.get(key)
            if key in ("code", "kind", "type") and not explicit_stop:
                explicit_stop = _summary_stop_reason(value)
            if key in ("status_code", "status") and _summary_http_status(value):
                continue
            resolved = _summary_status(value)
            if resolved:
                cause = _SUMMARY_ERRORS[resolved][1]
                if isinstance(value, str) and value.strip().lower() == "pool_busy":
                    cause = "pool_busy"
                causes.append(cause)
    if not causes:
        # A stop has no intrinsic HTTP status.
        stop_reason = explicit_stop or stop_reason
        if stop_reason:
            return _SummaryError(stop_reason, status or 502)
        if status:
            return _SummaryError(_SUMMARY_ERRORS.get(status, (None, "provider_error"))[1],
                                 status)
        return None

    # A quota code refines generic throttling even across nested envelopes.
    reason = causes[0]
    if "insufficient_quota" in causes:
        reason = "insufficient_quota"
        if status is None and "rate_limit_exceeded" in causes:
            status = 429
    elif "pool_busy" in causes and (status == 429 or reason == "rate_limit_exceeded"):
        reason = "pool_busy"
    return _SummaryError(reason, status or _SUMMARY_STATUS[reason])


def _summary_exception(exc):
    if isinstance(exc, _SummaryError):
        return exc
    fields = {key: getattr(exc, key, None)
              for key in ("status_code", "status", "code", "kind", "type")}
    status = (_summary_http_status(fields["status_code"]) or
              _summary_http_status(fields["status"]))
    failure = _summary_structured_error(status, [fields])
    if failure:
        return failure
    kind = fields["kind"]
    if isinstance(kind, str):
        kind = kind.strip().lower()
    if kind in ("disconnected", "outcome_unknown", "chat_stream",
                "open_session", "subscribe", "api"):
        return _SummaryError(kind)
    if isinstance(exc, TimeoutError):
        return _SummaryError("timeout", 504)
    return _SummaryError("provider_error")


def _summary_stop_reason(status):
    if isinstance(status, str):
        status = status.strip().lower()
    if status in ("canceled", "cancelled"):
        return "cancelled"
    if status == "interrupted":
        return "interrupted"


def _summary_event_error(ev):
    """Only inspect structured envelopes, never JSON quoted in a text delta."""
    payload = ev.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    name = ev.get("event")
    error = payload.get("error") or ev.get("error")
    explicit_error = ev.get("type") == "error" or name in ("error", "delta.error")
    # Status events may carry just a provider code. Let the structured
    # classifier distinguish those from progress; ignore ordinary data deltas.
    if name and name not in ("task.status", "delta.message_done") and not (explicit_error or error):
        return None
    stop_reason = None
    if name == "task.status":
        stop_reason = (_summary_stop_reason(payload.get("status"))
                       or _summary_stop_reason(ev.get("status")))
        explicit_error = explicit_error or any(
            obj.get("status") in ("failed", "error") for obj in (payload, ev))
    # Resolve transport and cause separately. An outer code can refine an
    # inner rate_limit_error (or vice versa); neither error envelope shadows
    # the other. Numeric status is authoritative, including HTTP 429.
    errors = [obj for obj in (payload.get("error"), ev.get("error"))
              if isinstance(obj, dict)]
    envelopes = [*errors, payload, ev]
    status = next((s for obj in envelopes for key in ("status_code", "status")
                   if (s := _summary_http_status(obj.get(key)))), None)
    # _summary_reason sees only payload.status. Never defer a failure on
    # the outer envelope to it, even if the payload claims completion.
    if name == "delta.message_done":
        outer = ev.get("status")
        stop_reason = _summary_stop_reason(outer)
        # Refine generic failures before falling back to their default
        # reason. A plain payload-only stop still goes to _summary_reason.
        if status or outer in ("failed", "error") or explicit_error or error:
            stop_reason = _summary_stop_reason(payload.get("status")) or stop_reason
        if not stop_reason and outer in ("failed", "error"):
            stop_reason = "failed" if outer == "failed" else "provider_error"
    # Nested errors carry their own status, independent of message completion.
    # Use the same payload.error-first order as for the HTTP transport.
    for obj in errors:
        nested_stop = _summary_stop_reason(obj.get("status"))
        if nested_stop:
            stop_reason = nested_stop
            break
    failure = _summary_structured_error(status, envelopes, stop_reason=stop_reason)
    if failure:
        return failure
    if not explicit_error and not error:
        return None  # Ordinary metadata or a terminal handled by _summary_reason.
    return MuseError(kind=payload.get("kind"))


async def _capture_summary_schema(request, spec, *path):
    """Read only the format from the cached body with exact numeric parsing.

    Keep Decimals out of the public Responses metadata and ordinary turns.
    """
    if not spec or spec["type"] != "json_schema" or not isinstance(request, Request):
        return None
    try:
        fmt = json.loads(await request.body(), parse_float=Decimal,
                         parse_constant=_review_rejeita_constante)
        for key in path:
            fmt = fmt[key]
        schema = fmt.get("json_schema", fmt)["schema"]
        if len(_summary_schema_json(schema).encode("utf-8")) > _JSON_SCHEMA_MAX_BYTES:
            return "json_schema.schema exceeds size limit"
        request.scope["muse.summary_schema"] = schema
    except (ValueError, InvalidOperation, RecursionError, OverflowError):
        return "invalid summary schema"


def _summary_json_valid(text, spec):
    """Validate exactly what will be delivered, without extraction or repair."""
    def unique_object(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate JSON key")
        return obj

    try:
        value = json.loads(text, object_pairs_hook=unique_object, parse_float=Decimal,
                           parse_constant=_review_rejeita_constante)
        if spec["type"] == "json_object":
            return isinstance(value, dict)
        return not _schema_min_errors(value, spec["schema"])
    except (ValueError, InvalidOperation, RecursionError, OverflowError):
        return False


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
    if not text.strip():
        return "empty_summary"
    if _failure_text(text):
        return "provider_failure_text"
    if spec and not _summary_json_valid(text, spec):
        return "invalid_summary_format"
    return "ok"
```

`server.py:6333–6436`

```python
    clean_body = dict(body)
    spec, format_error = _parse_response_format(body.get("response_format"))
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
    alias = _normalized_compaction_model(body.get("model"))
    prompt += "\n\n" + (_SUMMARY_FIDELITY if spec or alias in _compaction_models()
                        else COMPACTAO_GUIA)
    if spec:
        prompt += "\n\nRetorne somente JSON valido, sem Markdown nem texto adicional."
        prompt += (_json_schema_prompt_block(spec, exact=True) if spec["type"] == "json_schema"
                   else " O JSON deve ser um unico objeto.")
    result["input_tokens"] = _input_usage_estimate(prompt, [], items)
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
                    result["summary_started"] = True
                    events = chat_events(
                        request, entry.client, prompt,
                        session_id=session_id, items=items,
                        media_seen=set(), turn_id=turn_id,
                        task_tracking=False, single_generation=True,
                        render_media=False, ping_until_output=True)
                    try:
                        async for kind, ev in events:
                            if kind == "ping":
                                yield ("ping", None)
                                continue
                            if kind == "truncated":
                                truncated = True
                                continue
                            if kind == "disconnected":
                                raise _SummaryError("cancelled")
                            if not isinstance(ev, dict):
                                continue
                            failure = _summary_event_error(ev)
                            if failure:
                                raise failure
                            if ev.get("type") == "event":
                                # An adapter may already have rendered an attachment.
                                # Inspect its error first, but never buffer its Markdown.
                                if (ev.get("event") == "delta.text_append"
                                        and ev["payload"].get("media")):
                                    continue
                                if ev.get("event") == "media.commentary":
                                    result["saw_commentary"] = True
                                elif ev.get("event") == "delta.message_done":
                                    status = ((ev.get("payload") or {})
                                              .get("status") or "")
                                elif ev.get("event") == "client.invoke":
                                    # Sem tools registradas nesta rota: um
                                    # invoke residual nunca vira pendencia
                                    # nem chamada para o cliente.
                                    continue
                            text = extract_text(ev)
                            if text:
                                chars += len(text)
                                if chars > _SUMMARY_MAX_CHARS:
                                    raise _SummaryError("summary_too_large")
                                parts.append(text)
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
    except BaseException:
        # Parcial interno apenas: nenhum delta foi publicado.
        truncated = True
        raise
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

`server.py:8421–8457`

```python
    try:
        async for item in agen:
            yield item
        if compaction and result.get("summary_reason") != "ok":
            raise _SummaryError(result.get("summary_reason", "missing_terminal"))
        ok = True
    except (GeneratorExit, asyncio.CancelledError):
        result["turn_reason"] = "cancelled"
        raise
    except Exception as exc:
        if not compaction:
            raise
        failure = _summary_exception(exc)
        result["turn_reason"] = failure.kind
        raise failure from None
    finally:
        try:
            await agen.aclose()
        except Exception:
            pass
        finally:
            # finally interno: CancelledError herda de BaseException (nao
            # de Exception) e atravessaria o except acima, pulando o end
            # e virando falso orfao no boot seguinte.
            reason = result.get("turn_reason") or ("ok" if ok else "error")
            if not compaction and ok and _failure_text(result.get("text") or ""):
                reason = "suspect_failure_text"
            outcome = ("success" if ok else "cancelled" if reason == "cancelled"
                       else "failure")
            terminal = "finished" if ok else "aborted"
            if compaction:
                terminal = "completed" if result.get("summary_terminal") else "incomplete"
            diagnostics.update(reason=reason, outcome=outcome, terminal=terminal)
            _journal_append({"ev": "end", "id": turn_id, "ts": time.time(),
                             "ok": ok, **diagnostics})
            _metrics_turn(turn_id, _t_start, ok, protocol, session, pck,
                          diagnostics=diagnostics)
```

`server.py:8916–8923`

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

`muse/responses_bridge.py:834–841`

```python
    except Exception as e:
        yield failed_sse(meta, e)
        return
    finally:
        try:
            await agen.aclose()
        except Exception:
            pass
```

`server.py:9809–9816`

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

### Sonda reproduzível

Na cópia isolada com o patch aplicado, salve o bloco como `tests/test_p0_receipt.py` e rode o comando da captura. O arquivo temporário não integra o patch. `_run` usa o transporte ASGI em processo e exige uma geração sem continuação.

```python
import asyncio, pytest, server
import test_compaction_http as t
from test_turn_policy_repro import gateway_env
from scripts import muse_facil

def test_v2(gateway_env, tmp_path, monkeypatch):
    monkeypatch.setenv("MUSE_API_KEY", "synthetic")
    cfg = muse_facil.config_for(2, tmp_path, 18091)
    ref = cfg["agents"]["compaction"]["model"]
    assert ref == "muse/muse-compaction"
    hist = server.state["metrics_history"] = []
    seen, read = [], server.Request.json
    async def capture(req):
        body = await read(req)
        seen.append((req.method, req.url.path, body.get("model"), body.get("request_kind")))
        return body
    monkeypatch.setattr(server.Request, "json", capture)
    async def run():
        async with t._http_client() as http:
            for model in (ref.split("/")[1], "invalid-alias", None, "muse"):
                body = {"messages": [{"role": "user", "content": "Generate summary."}]}
                if model is not None:
                    body["model"] = model
                gateway_env.chat_script.append(t._events(["OK"]))
                r = await http.post("/v1/chat/completions", json=body)
                assert r.status_code == 200 and len(seen) == 1
                method, path, received, kind = seen.pop()
                assert received == model and kind is None
                row = hist[-1]
                expected = ("compaction", "model=muse-compaction") if model == "muse-compaction" else ("normal", None)
                assert (row["route"], row["signal"]) == expected
                if model == "muse-compaction":
                    assert row["request_id"] == r.headers["x-request-id"]
                print("ASGI", method, path, received, kind, r.status_code, row["route"], row["signal"])
    asyncio.run(run())
    assert len(hist) == 4

@pytest.mark.parametrize("api", ["chat", "responses", "anthropic"])
def test_failure(api, gateway_env, monkeypatch):
    original = server.chat_events
    async def ping(*a, **kw):
        yield "ping", None
        async for item in original(*a, **kw):
            yield item
    monkeypatch.setattr(server, "chat_events", ping)
    hist = server.state["metrics_history"] = []
    events = t._events(["PARTIAL"], done=False)
    r, saved = t._run(gateway_env, monkeypatch, api, True, events)
    assert r.status_code == 200 and "[DONE]" not in r.text
    t._assert_invalid(api, True, r, saved, "PARTIAL")
    frames = [p.get("type") or e or ("error" if "error" in p else "?")
              for e, p in t._sse_frames(r.text)]
    assert frames[-1] == ("response.failed" if api == "responses" else "error")
    assert hist[-1]["reason"] == "missing_terminal"
    print("SSE", api, r.status_code, frames, hist[-1]["reason"], "saved", len(saved))

@pytest.mark.parametrize("size", [524288, 524289])
def test_bound(size, gateway_env, monkeypatch):
    events = t._events(["z" * 524287, "x" * (size - 524287)])
    r, saved = t._run(gateway_env, monkeypatch, "chat", False, events)
    if size == 524288:
        assert r.status_code == 200 and len(r.json()["choices"][0]["message"]["content"]) == size
    else:
        t._assert_invalid("chat", False, r, saved, "zzzz")
        assert r.json()["error"]["code"] == "summary_too_large"
    print("LIMIT", size, r.status_code)

def test_cancel(gateway_env, monkeypatch):
    hist = server.state["metrics_history"] = []
    closed, forgotten = [], []
    async def run():
        waiting = asyncio.Event()
        async def paused(*a, **kw):
            try:
                yield "event", t._events(["PARTIAL"])[0]
                waiting.set()
                await asyncio.Event().wait()
            finally:
                closed.append(True)
        monkeypatch.setattr(server, "chat_events", paused)
        monkeypatch.setattr(gateway_env, "forget_session", lambda *a: forgotten.append(True), raising=False)
        gen = server._oa_stream(t._FakeRequest(), t._request("chat", True)[1], t.ALIAS, False)
        task = asyncio.create_task(anext(gen))
        await asyncio.wait_for(waiting.wait(), 3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run())
    locks = sum(lock.locked() for lock in server.state["conv_locks"].values())
    assert closed == forgotten == [True] and locks == 0
    assert hist[-1]["outcome"] == "cancelled"
    print("CANCEL closed forgotten locked outcome", len(closed), len(forgotten), locks, hist[-1]["outcome"])
```

Asserções de protocolo chamadas pela sonda:

`tests/test_compaction_http.py:152–196`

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

### Perfil V2 do patch: preparação e reaplicação sintéticas

Neste teste original o próprio cliente substitui modelos não cadastrados por `muse` e reaplica o resumo. A captura ASGI adicional acima envia `invalid-alias` e omite `model` diretamente para testar também o roteamento do servidor.

`tests/test_compaction_http.py:901–937`

```python
def test_perfil_v2_sintetico_preparo_aplicacao_e_fallback(gateway_env, tmp_path,
                                                          monkeypatch):
    """Emula a escolha documentada do modelo; não executa o Desktop."""
    from scripts import muse_facil
    monkeypatch.setenv("MUSE_API_KEY", "synthetic")
    cfg = muse_facil.config_for(2, tmp_path, 18091)
    provider, alias = cfg["agents"]["compaction"]["model"].split("/")
    models = cfg["providers"][provider]["models"]
    hist = server.state["metrics_history"] = []
    facts = "OBJ-41 DEC-53 changed-77.py NEXT-89"
    history = [{"role": "user", "content": "objetivo da tarefa"},
               {"role": "assistant", "content": "x" * 501000},
               {"role": "user", "content": facts}]

    async def scenario():
        async with _http_client() as http:
            async def ask(model, messages, reply):
                gateway_env.chat_script.append(_events([reply]))
                return await http.post("/v1/chat/completions", json={
                    "model": model if model in models else "muse",
                    "messages": messages})

            request = history + [{"role": "user", "content": "Generate summary."}]
            prepared = await ask(alias, request, facts)
            assert hist[-1]["signal"] == "model=muse-compaction"
            assert facts in gateway_env.recorded_chats[-1]["prompt"]
            summary = prepared.json()["choices"][0]["message"]
            for model in (None, "missing"):
                assert (await ask(model, history, "normal")).status_code == 200
                assert hist[-1]["route"] == "normal"
            applied = [summary, {"role": "user", "content": "Continuar"}]
            assert (await ask(alias, applied, MSG)).status_code == 502
            assert (await ask("muse", applied, "normal")).status_code == 200
            assert facts in gateway_env.recorded_chats[-1]["prompt"]
            assert MSG not in gateway_env.recorded_chats[-1]["prompt"]

    asyncio.run(scenario())
```

2026-12-27T03:04:43.467558+00:00

Captura do workspace após a regeneração do [patch cumulativo](COMPACTACAO-P0.patch). Os dois artefatos externos ao patch são ele próprio e esta captura. A imagem PNG é anterior à missão e ficou fora da entrega. O relatório de testes e a sonda estão dentro do patch.

## Verificação no workspace

`git diff --check` verifica os rastreados. Os avisos LF/CRLF são da conversão de finais de linha. A aplicação com `--whitespace=error` na cópia isolada abaixo inclui os arquivos novos.

```text
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
$ git status --short
 M README.md
 M README.pt-BR.md
 M docs/COMPACTION.md
 M docs/muse-facil.md
 M iniciar_gateway.bat
 M muse/bridge.py
 M muse/client.py
 M muse/responses_bridge.py
 M scripts/bench_latency.py
 M scripts/muse_facil.py
 M server.py
 M tests/test_compaction_isolation.py
 M tests/test_muse_facil.py
 M tests/test_recuperacao_estabilidade.py
 M tests/test_response_store.py
 M tests/test_sessao_longa_ensaio.py
?? "Captura de tela 2026-12-16 002439.png"
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
$ git diff --check
warning: in the working copy of 'README.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'README.pt-BR.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/COMPACTION.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/muse-facil.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/client.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/responses_bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_compaction_isolation.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_recuperacao_estabilidade.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_response_store.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_sessao_longa_ensaio.py', LF will be replaced by CRLF the next time Git touches it
exit = 0
$ git diff --cached --check
(sem saída)
exit = 0
$ git apply --stat docs/COMPACTACAO-P0.patch
 README.md                              |    7
 README.pt-BR.md                        |    8
 docs/COMPACTION.md                     |  254 ++++-
 docs/muse-facil.md                     |    4
 muse/bridge.py                         |   17
 muse/client.py                         |    7
 muse/responses_bridge.py               |    3
 scripts/muse_facil.py                  |   71 +
 server.py                              |  566 +++++++++-
 tests/test_compaction_isolation.py     |   68 +
 tests/test_muse_facil.py               |  139 ++-
 tests/test_recuperacao_estabilidade.py |    6
 tests/test_response_store.py           |    3
 tests/test_sessao_longa_ensaio.py      |   11
 opencode-v2.example.jsonc              |   57 +
 tests/test_compaction_http.py          | 1033 +++++++++++++++++++
 tests/test_compaction_urgente.py       |   83 ++
 tests/probe_compaction_startup.py      |  172 +++
 docs/VALIDACAO-COMPACTACAO-P0.md       | 1751 ++++++++++++++++++++++++++++++++
 19 files changed, 4120 insertions(+), 140 deletions(-)
exit = 0
$ git apply --reverse --check docs/COMPACTACAO-P0.patch
(sem saída)
exit = 0
```

## Aplicação em cópia limpa da base

Base: `git -c core.autocrlf=false archive --format=zip 9be6e35cb6d830ea5475b9c4d58105113eb34324`. Comparação com a árvore isolada da compactação. As mudanças locais de instância externa, inclusive em `server.py` e `scripts/muse_facil.py`, ficaram fora do patch. O trecho de classificação foi conferido contra o workspace normalizando CRLF.

```text
c9f51d61f5b33eb6d61efd76ebdce2539babf5e620a1d4ad4f99805b3c6f25af  docs/COMPACTACAO-P0.patch
$ git -c core.autocrlf=false apply --no-index --whitespace=error --check COMPACTACAO-P0.patch
(sem saída)
exit = 0
$ git -c core.autocrlf=false apply --no-index --whitespace=error COMPACTACAO-P0.patch
(sem saída)
exit = 0
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
c25564852c20f27d908a3c5f5fbc44a00f19964e9a2e2cd200902f33750fdbf8  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
a3c4cbc7b4dd1201b24170176a3cb1e61a512d2f597d1b72f58871079908ca40  muse/responses_bridge.py
9fa2b5bd4b0ae2effda68b9b8c816553245bf79c87a0f00987d80845c5144f33  scripts/muse_facil.py
470706d36d9b963eecbe6f6fc5c1f65450cbc3f163d4acd4f05633854595a748  server.py
efa373a51137403b885c66ca02e87310eecdabef772bacb6da11b8c9a5aedb12  tests/test_compaction_isolation.py
b22a874a74e2d98382c3e635d133414ff35df1669cf576f7e6dc6b2e64ab6c13  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
719169b315e0057bc4de0e83f767bb99bcd1b3bcf1480f7a571f7a24a0d15df2  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
29240bed3becb9b8cc90419b54294e3c1d7b26130cca5305d4b69b402f073aed  docs/VALIDACAO-COMPACTACAO-P0.md
19/19 arquivos idênticos byte a byte.
```

## Testes diretamente na cópia com o patch aplicado

```text
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
........................................................................ [ 82%]
...............                                                        [100%]
87 passed, 2 subtests passed in 5.31s
exit = 0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  8%]
........................................................................ [ 16%]
........................................................................ [ 24%]
........................................................................ [ 33%]
........................................................................ [ 41%]
........................................................................ [ 49%]
........................................................................ [ 58%]
........................................................................ [ 66%]
........................................................................ [ 74%]
........................................................................ [ 82%]
........................................................................ [ 91%]
........................................................................ [ 99%]
....                                                                     [100%]
868 passed in 9.75s
exit = 0
```
