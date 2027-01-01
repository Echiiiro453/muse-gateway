# Compactação — validação de esquemas e gerador V1/V2

Revisão de origem `3ff880edfae860743a54a47bcea8fac65b4711923b09816d05c3bf14e619f65b`.
Dois diffs cumulativos independentes para aplicar juntos a uma cópia limpa de
`9be6e35cb6d830ea5475b9c4d58105113eb34324`. Não requerem patches anteriores.

* [Assistente, testes, configuração V2 e migração](COMPACTACAO-P0-3ff880ed-assistente.patch) — SHA-256 LF `13f5eaa60aaa3a9d0e180774ae0126dced2f74c6a5a46300a928bbbc5047022b`.
* [Servidor, bridges, testes HTTP, isolamento e documentação](COMPACTACAO-P0-3ff880ed-gateway.patch) — SHA-256 LF `fd49a3766edcbf1ac37eb0d65f1608f5d10a7081378caabc30bb74b63678b4a6`.

`git apply --no-index --check` e aplicação em cópia temporária, mais verificação
inversa no workspace, estão registradas abaixo. O manifesto compara os arquivos antes
e depois de cada execução: SHA-256 LF (igual na cópia aplicada e no workspace),
SHA-256 bruto do workspace e caminho. Os diffs integrais preservam trechos já
existentes de `MUSE_EXTERNAL_INSTANCE` nos arquivos compartilhados.

## Gerador do assistente

`test_client_versions_and_references` verifica os arquivos gravados: V1 mantém
`provider`, `options`, `tool_call` e apenas `muse`; V2 usa `providers`, `settings`,
`muse` e `muse-compaction` com os mesmos limites e seleciona `muse/muse-compaction`.
`test_never_overwrite` compara os bytes após duas chamadas para `opencode.json`,
`opencode.jsonc`, `config.json` e `config.jsonc`, com JSON estrito e JSONC comentado.
As opções existentes permanecem nos arquivos ativos; a integração vai para um
fragmento separado. Os testes de conflito verificam o aviso e a preservação da escolha.

O perfil sintético lê a configuração gravada por `save_config`, resolve o agente
contra o catálogo e envia o ID ao Gateway via ASGI. Exercita também agente ausente,
modelo inexistente e chat normal. A resolução é simulada. O Desktop 2.6.6 não foi
localizado; aplicação do resumo pelo cliente e incidente das 14h28 não confirmados.

## Esquemas

Antes da correção, com os novos testes, `python -B -m pytest -q -p no:cacheprovider
tests/test_compaction_http.py -k null_schema --tb=no` terminou com código 1:

```text
120 failed, 3 passed, 952 deselected in 3.29s
```

Agora a presença de cada restrição é validada no esquema raiz e nos subesquemas.
São 9 palavras-chave nulas e 1 caso aninhado × 3 APIs × HTTP/SSE × alias sozinho
ou `request_kind` sozinho = 120 rejeições esperadas. Cada caso exige HTTP 400 JSON,
`invalid_request_error`, nome da restrição e nenhuma abertura de sessão, geração,
continuação ou armazenamento. Três controles aceitam `const: null`, `enum: [null]`,
`type: "null"` e dados literais com chaves iguais às do esquema. A matriz passa de
952 a 1.075 testes. O recorte detalhado inclui ainda o perfil sintético.

## Ambiente

Windows, Python 3.11.18 da `.venv`, adaptador simulado, estado temporário por execução,
`PYTEST_ADDOPTS=--tb=line --show-capture=no -rs`, PyInstaller 6.22.3 em alvo temporário
na sonda. Captura de stdout e stderr, UTC, caminhos abreviados, espaços finais e CRLF
normalizados. Núcleo e suíte no workspace; demais verificações na cópia aplicada.

## Assistente

```text
2026-12-27T08:32:20.396415+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_muse_facil.py -vv
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 31 items

tests/test_muse_facil.py::SetupTests::test_another_project_must_select_its_own_file PASSED [  3%]
tests/test_muse_facil.py::SetupTests::test_client_versions_and_references PASSED [  6%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives PASSED [  9%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives PASSED [ 12%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none PASSED [ 16%]
tests/test_muse_facil.py::SetupTests::test_conflict_fragment_and_gui_preserve_choice_without_values PASSED [ 19%]
tests/test_muse_facil.py::SetupTests::test_env_secret_never_in_config PASSED [ 22%]
tests/test_muse_facil.py::SetupTests::test_existing_server_is_untouched PASSED [ 25%]
tests/test_muse_facil.py::SetupTests::test_first_start_repeat_and_requirements_change PASSED [ 29%]
tests/test_muse_facil.py::SetupTests::test_http_checks PASSED            [ 32%]
tests/test_muse_facil.py::SetupTests::test_install_failure_does_not_mark_ready PASSED [ 35%]
tests/test_muse_facil.py::SetupTests::test_missing_or_empty PASSED       [ 38%]
tests/test_muse_facil.py::SetupTests::test_never_overwrite PASSED        [ 41%]
tests/test_muse_facil.py::SetupTests::test_normal_and_unknown_notices_differ_from_conflict PASSED [ 45%]
tests/test_muse_facil.py::SetupTests::test_override_never_installs_packages PASSED [ 48%]
tests/test_muse_facil.py::SetupTests::test_paths_and_port PASSED         [ 51%]
tests/test_muse_facil.py::SetupTests::test_portable_needs_no_venv PASSED [ 54%]
tests/test_muse_facil.py::SetupTests::test_preferences_store_path_only PASSED [ 58%]
tests/test_muse_facil.py::SetupTests::test_preflight PASSED              [ 61%]
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_missing_or_expired_session PASSED [ 64%]
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_wrong_format_or_domain PASSED [ 67%]
tests/test_muse_facil.py::SetupTests::test_ready_message_ignores_ansi_colors PASSED [ 70%]
tests/test_muse_facil.py::SetupTests::test_scheduled_launcher_preserves_state PASSED [ 74%]
tests/test_muse_facil.py::SetupTests::test_v1_fragment_is_preserved_plain_json PASSED [ 77%]
tests/test_muse_facil.py::SetupTests::test_v1_ignores_compaction_conflict PASSED [ 80%]
tests/test_muse_facil.py::SetupTests::test_v2_compaction_limits_are_independent_copies PASSED [ 83%]
tests/test_muse_facil.py::SetupTests::test_v2_example_file_is_synthetic_and_complete PASSED [ 87%]
tests/test_muse_facil.py::SetupTests::test_v2_fragment_warns_about_agent_and_provider_conflict PASSED [ 90%]
tests/test_muse_facil.py::SetupTests::test_venv_not_overwritten PASSED   [ 93%]
tests/test_muse_facil.py::SetupTests::test_worker_lifecycle PASSED       [ 96%]
tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout
tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout PASSED [100%]

=================== 31 passed, 27 subtests passed in 2.21s ====================
exit = 0
2026-12-27T08:32:23.436265+00:00
```

## Núcleo obrigatório

```text
2026-12-27T08:32:18.408858+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 4.88s
exit = 0
2026-12-27T08:32:24.330407+00:00
```

## Matriz HTTP e SSE

```text
2026-12-27T08:32:18.390029+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  6%]
........................................................................ [ 13%]
........................................................................ [ 20%]
........................................................................ [ 26%]
........................................................................ [ 33%]
........................................................................ [ 40%]
........................................................................ [ 46%]
........................................................................ [ 53%]
........................................................................ [ 60%]
........................................................................ [ 66%]
........................................................................ [ 73%]
........................................................................ [ 80%]
........................................................................ [ 87%]
........................................................................ [ 93%]
...................................................................      [100%]
1075 passed in 11.72s
exit = 0
2026-12-27T08:32:31.176517+00:00
```

## Suíte completa

```text
2026-12-27T08:32:18.401689+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  6%]
........................................................................ [  9%]
........................................................................ [ 11%]
........................................................................ [ 13%]
........................................................................ [ 16%]
........................................................................ [ 18%]
........................................................................ [ 20%]
........................................................................ [ 23%]
........................................................................ [ 25%]
........................................................................ [ 27%]
........................................................................ [ 30%]
........................................................................ [ 32%]
........................................................................ [ 34%]
........................................................................ [ 36%]
........................................................................ [ 39%]
........................................................................ [ 41%]
........................................................................ [ 43%]
........................................................................ [ 46%]
........................................................................ [ 48%]
........................................................................ [ 50%]
........................................................................ [ 53%]
............................................s........................... [ 55%]
........................................................................ [ 57%]
..................................................................................................................... [ 61%]
........................................................................ [ 63%]
.............s...................................................s...... [ 66%]
........................................................................ [ 68%]
........................................................................ [ 70%]
........................................................................ [ 73%]
........................................................................ [ 75%]
........................................................................ [ 77%]
........................................................................ [ 79%]
........................................................................ [ 82%]
........................................................................ [ 84%]
........................................................................ [ 86%]
........................................................................ [ 89%]
........................................................................ [ 91%]
........................................................................ [ 93%]
........................................................................ [ 96%]
........................................................................ [ 98%]
................................................                         [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
3113 passed, 4 skipped, 27 subtests passed in 496.20s (0:08:16)
exit = 0
2026-12-27T08:40:36.647101+00:00
```

## Inicializadores

```text
2026-12-27T08:32:08.347127+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
426 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
427 INFO: Python: 3.11.18
448 INFO: Platform: Windows-10-10.0.26200-SP0
448 INFO: Python environment: <workspace>\.venv
460 INFO: wrote <applied>\.venv\p0-probe-1ynjtejs\MuseGateway.spec
MuseGateway.exe SHA256 6d7fb1d8092a2ef20da75a1243983f11cbf26e7e5c248ce7f0c0307a1e28d0c4
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798360371.9904885, "turn_id": "0e23471ed7734d6d", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798360374.894438, "turn_id": "f85096a77e0f4ace", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798360376.6030574, "turn_id": "446ede6323b0418f", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T08:32:57.084507+00:00
```

## Casos de esquema e perfil

```text
2026-12-27T08:32:23.400625+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -k "null_schema or perfil_v2"
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 1075 items / 951 deselected / 124 selected

tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-chat] PASSED [  0%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-responses] PASSED [  1%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-anthropic] PASSED [  2%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-chat] PASSED [  5%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-responses] PASSED [  6%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-anthropic] PASSED [ 12%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-anthropic] PASSED [ 65%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-chat] PASSED [ 66%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-chat] PASSED [ 68%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-responses] PASSED [ 69%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-anthropic] PASSED [ 70%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-chat] PASSED [ 70%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-responses] PASSED [ 71%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-chat] PASSED [ 90%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-anthropic] PASSED [ 96%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[chat] PASSED [ 97%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[responses] PASSED [ 98%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[anthropic] PASSED [ 99%]
tests/test_compaction_http.py::test_perfil_v2_sintetico_preparo_aplicacao_e_fallback PASSED [100%]

===================== 124 passed, 951 deselected in 2.78s =====================
exit = 0
2026-12-27T08:32:27.175415+00:00
```

## Manifesto

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
1996be260539f0fc0f90cb81f7b7d4719804c91fedb1e509824e64c57040e2fa  1996be260539f0fc0f90cb81f7b7d4719804c91fedb1e509824e64c57040e2fa  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
4e95bcab4752e3d94b3dd463e3d94526c0344bb4ae5f92c0ea1881e393d97417  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
00bb8e2c409991515c0527cf771a3b5c020e27f5af3cd99135480b68e6718c64  5a9eb9e47803aeb38b53225a40d86a9e9ef8a6d4df815b8c0635a9aa2fcb6c03  server.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
c58755b1ff3eaa7fa08ef2ab14aac0fb9c3d624a3ebd0ebfe3ae26626f589be7  c58755b1ff3eaa7fa08ef2ab14aac0fb9c3d624a3ebd0ebfe3ae26626f589be7  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
13f5eaa60aaa3a9d0e180774ae0126dced2f74c6a5a46300a928bbbc5047022b  COMPACTACAO-P0-3ff880ed-assistente.patch
fd49a3766edcbf1ac37eb0d65f1608f5d10a7081378caabc30bb74b63678b4a6  COMPACTACAO-P0-3ff880ed-gateway.patch
```

## Aplicação dos patches

```text
2026-12-27T08:31:42.374374+00:00
$ git apply --stat "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
 docs/muse-facil.md        |    4 -
 scripts/muse_facil.py     |  254 ++++++++++++++++++++++++++++++++++++++----
 tests/test_muse_facil.py  |  274 ++++++++++++++++++++++++++++++++++++++++++++-
 opencode-v2.example.jsonc |   57 +++++++++
 4 files changed, 562 insertions(+), 27 deletions(-)
exit = 0
2026-12-27T08:31:42.474078+00:00
2026-12-27T08:31:42.474078+00:00
$ git apply --no-index --check "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
exit = 0
2026-12-27T08:31:42.600531+00:00
2026-12-27T08:31:42.600531+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
exit = 0
2026-12-27T08:31:42.691154+00:00
2026-12-27T08:31:42.691154+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
exit = 0
2026-12-27T08:31:42.773892+00:00
2026-12-27T08:31:43.197165+00:00
$ git apply --stat "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
 README.md                              |    7
 README.pt-BR.md                        |    8
 docs/COMPACTION.md                     |  289 +++++++
 muse/bridge.py                         |   17
 muse/client.py                         |    7
 muse/responses_bridge.py               |   12
 server.py                              |  683 +++++++++++++++--
 tests/test_compaction_isolation.py     |   69 ++
 tests/test_recuperacao_estabilidade.py |    6
 tests/test_response_store.py           |    3
 tests/test_sessao_longa_ensaio.py      |   11
 tests/test_compaction_http.py          | 1251 ++++++++++++++++++++++++++++++++
 tests/test_compaction_urgente.py       |   83 ++
 tests/probe_compaction_startup.py      |  172 ++++
 14 files changed, 2462 insertions(+), 156 deletions(-)
exit = 0
2026-12-27T08:31:43.297870+00:00
2026-12-27T08:31:43.297870+00:00
$ git apply --no-index --check "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
exit = 0
2026-12-27T08:31:43.666194+00:00
2026-12-27T08:31:43.666194+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
exit = 0
2026-12-27T08:31:43.778984+00:00
2026-12-27T08:31:43.778984+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
exit = 0
2026-12-27T08:31:43.872331+00:00
```

## Git final

```text
2026-12-27T08:41:21.920251+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T08:41:21.992222+00:00
2026-12-27T08:41:21.992222+00:00
$ git diff --check
warning: in the working copy of 'README.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'README.pt-BR.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/COMPACTION.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/muse-facil.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/client.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/responses_bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'scripts/muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'server.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_compaction_isolation.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_recuperacao_estabilidade.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_response_store.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_sessao_longa_ensaio.py', LF will be replaced by CRLF the next time Git touches it
exit = 0
2026-12-27T08:41:22.120528+00:00
2026-12-27T08:41:22.120528+00:00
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
?? docs/COMPACTACAO-P0-3ff880ed-assistente.patch
?? docs/COMPACTACAO-P0-3ff880ed-gateway.patch
?? docs/COMPACTACAO-P0-6dab342d.patch
?? docs/COMPACTACAO-P0-be790dbe.patch
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-3ff880ed.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-be790dbe.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
2026-12-27T08:41:22.218445+00:00
```
