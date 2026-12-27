# Validação de entrada antes de compactar

Revisão de origem: `be790dbe1aec223e876faa14424dd1eebee44e223c0c051b2cca79856c406588`.
Na base Git `9be6e35cb6d830ea5475b9c4d58105113eb34324`, aplicar em ordem (SHA-256 com LF):

1. [Cumulativo](COMPACTACAO-P0-f2afc797.patch) `6e50a5fccdfe1bf9838022dc1e6c34764f19866aa662ba22ab567496271e316f`
2. [Contrato legado e configuração](COMPACTACAO-P0-6dab342d.patch) `7aebde69f5cc12a6e934f43ea4fcde1b014b1f82a58cc4afc9654a1ca35f73b7`
3. [Correção desta revisão](COMPACTACAO-P0-be790dbe.patch) `ecfe20d611e696fd891a2f31537471c35f67cef427e3004fd6588f2d7cf2b980`

O terceiro patch corresponde a `.git/be790.diff` usado na cópia isolada.
O manifesto compara 22 arquivos antes e depois: SHA-256 normalizado LF na cópia
aplicada e no workspace, SHA-256 bruto do workspace e caminho. Os testes HTTP
e workers rodaram na cópia aplicada; núcleo e suíte completa no workspace.
Python 3.11.18, Windows, estado temporário por execução, provedor simulado,
`PYTEST_ADDOPTS=--tb=line --show-capture=no -rs` na validação final,
PyInstaller 6.22.3 no `PYTHONPATH` temporário da sonda. Saídas combinadas
com UTC, caminhos abreviados e finais de linha normalizados.
O Desktop 2.6.6 não foi localizado. A aplicação pelo cliente segue pendente.

## Reprodução anterior à correção

`python -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -k compaction_format_rejected_before_generation --tb=no`
com a nova matriz de rejeições e o servidor anterior (código 1).

```text
FF..FF..FF..FF..FF..FF..FF..                                             [100%]
=========================== short test summary info ===========================
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-legacy-sse]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-legacy-http]
FAILED tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-legacy-sse]
14 failed, 14 passed, 918 deselected in 1.72s
```

## Depois da correção

`test_compaction_format_rejected_before_generation` verifica 7 entradas
inválidas × legado/alias × HTTP/SSE. Os 28 casos exigem HTTP 400 JSON,
`invalid_request_error`, causa específica e zero sessões abertas, gerações,
continuações ou chamadas a `remember_response`. Inclui campos duplicados
mesmo com o mesmo formato. Os 24 casos de `test_request_kind_format_policy`
e os 6 de `test_legacy_single_format_keeps_guide` cobrem formatos válidos:
o legado mantém um único guia e aceita prosa, enquanto o alias aplica o JSON
solicitado. O núcleo segue com 93 itens e a matriz passa de 918 para 952.

## Casos específicos

```text
2026-12-27T08:17:54.676661+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -k "compaction_format_rejected_before_generation or request_kind_format_policy or legacy_single_format_keeps_guide"
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 952 items / 894 deselected / 58 selected

tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-chat] PASSED [  1%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-responses] PASSED [  3%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-anthropic] PASSED [ 10%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[responses-response_format-http] PASSED [ 43%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[responses-response_format-sse] PASSED [ 44%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[anthropic-output_format-http] PASSED [ 46%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[anthropic-output_format-sse] PASSED [ 48%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[anthropic-response_format-http] PASSED [ 50%]
tests/test_compaction_http.py::test_legacy_single_format_keeps_guide[anthropic-response_format-sse] PASSED [ 51%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-legacy-http] PASSED [ 53%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-legacy-sse] PASSED [ 55%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-alias-http] PASSED [ 56%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-config-alias-sse] PASSED [ 58%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-legacy-http] PASSED [ 60%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-legacy-sse] PASSED [ 62%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-alias-http] PASSED [ 63%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-invalid-format-alias-sse] PASSED [ 65%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-legacy-http] PASSED [ 67%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-legacy-sse] PASSED [ 68%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-alias-http] PASSED [ 70%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-output-alias-sse] PASSED [ 72%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-legacy-http] PASSED [ 74%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-legacy-sse] PASSED [ 75%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-alias-http] PASSED [ 77%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-output-and-response-alias-sse] PASSED [ 79%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-legacy-http] PASSED [ 81%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-legacy-sse] PASSED [ 82%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-alias-http] PASSED [ 84%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[messages-config-and-response-alias-sse] PASSED [ 86%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-legacy-http] PASSED [ 87%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-legacy-sse] PASSED [ 89%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-alias-http] PASSED [ 91%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-text-and-response-alias-sse] PASSED [ 93%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-legacy-http] PASSED [ 94%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-legacy-sse] PASSED [ 96%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-alias-http] PASSED [ 98%]
tests/test_compaction_http.py::test_compaction_format_rejected_before_generation[responses-invalid-schema-alias-sse] PASSED [100%]

===================== 58 passed, 894 deselected in 2.26s ======================
exit = 0
2026-12-27T08:17:57.937894+00:00
```

## Núcleo

```text
2026-12-27T08:17:54.676661+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 5.14s
exit = 0
2026-12-27T08:18:00.828120+00:00
```

## Matriz HTTP e SSE

```text
2026-12-27T08:17:58.666283+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  7%]
........................................................................ [ 15%]
........................................................................ [ 22%]
........................................................................ [ 30%]
........................................................................ [ 37%]
........................................................................ [ 45%]
........................................................................ [ 52%]
........................................................................ [ 60%]
........................................................................ [ 68%]
........................................................................ [ 75%]
........................................................................ [ 83%]
........................................................................ [ 90%]
........................................................................ [ 98%]
................                                                         [100%]
952 passed in 11.13s
exit = 0
2026-12-27T08:18:10.886902+00:00
```

## Suíte completa

```text
2026-12-27T08:17:54.666204+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  7%]
........................................................................ [  9%]
........................................................................ [ 12%]
........................................................................ [ 14%]
........................................................................ [ 16%]
........................................................................ [ 19%]
........................................................................ [ 21%]
........................................................................ [ 24%]
........................................................................ [ 26%]
........................................................................ [ 28%]
........................................................................ [ 31%]
........................................................................ [ 33%]
........................................................................ [ 36%]
........................................................................ [ 38%]
........................................................................ [ 40%]
........................................................................ [ 43%]
........................................................................ [ 45%]
........................................................................ [ 48%]
........................................................................ [ 50%]
.................................................................s...... [ 52%]
........................................................................ [ 55%]
........................................................................ [ 57%]
............................................. [ 59%]
........................................................................ [ 61%]
..................................s..................................... [ 64%]
..............s......................................................... [ 66%]
........................................................................ [ 68%]
........................................................................ [ 71%]
........................................................................ [ 73%]
........................................................................ [ 76%]
........................................................................ [ 78%]
........................................................................ [ 80%]
........................................................................ [ 83%]
........................................................................ [ 85%]
........................................................................ [ 88%]
........................................................................ [ 90%]
........................................................................ [ 92%]
........................................................................ [ 95%]
........................................................................ [ 97%]
.....................................................................    [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
2990 passed, 4 skipped, 27 subtests passed in 492.98s (0:08:12)
exit = 0
2026-12-27T08:26:09.678883+00:00
```

## Inicializadores

```text
2026-12-27T08:17:58.701075+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
468 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
468 INFO: Python: 3.11.18
485 INFO: Platform: Windows-10-10.0.26200-SP0
485 INFO: Python environment: <workspace>\.venv
485 INFO: wrote <applied>\.venv\p0-probe-5xh_ygqu\MuseGateway.spec
MuseGateway.exe SHA256 b26d1beda7968176c2c8f06f2fdb33c2dc85c45a144cf59b7225a0b2be9c7223
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798359523.3872359, "turn_id": "91b2fb04bb4b4294", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798359526.344345, "turn_id": "a059dfbb6977447b", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798359528.0478773, "turn_id": "2cf92cc5b9df4e7c", "dur_ms": 62, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T08:18:48.500828+00:00
```

## Manifesto

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
e63a34fdd4650d3dc58971e0256f03d3bd2f7ff1df2f6ab16fbacbf555202d32  e63a34fdd4650d3dc58971e0256f03d3bd2f7ff1df2f6ab16fbacbf555202d32  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
4e95bcab4752e3d94b3dd463e3d94526c0344bb4ae5f92c0ea1881e393d97417  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
6ad4eea0af5d9f1119d7957770dfe1b1938035e5372177974f1ff9528ce36999  4952d21a36b23696c52e44c79fe5b5ca38a1e664bc5b4517d8ee8fd76bab8c9c  server.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
6e6ed78b211e2d995c525fe56630a5f57be9492dfc76dd207003fd7723b0e9ad  6e6ed78b211e2d995c525fe56630a5f57be9492dfc76dd207003fd7723b0e9ad  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
a97fa70e19b1b12cabcbffd060392c35baa63e2ab4ccb454387a2c51b3fbea86  a97fa70e19b1b12cabcbffd060392c35baa63e2ab4ccb454387a2c51b3fbea86  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
```

## Aplicação dos patches

```text
2026-12-27T08:17:22.772313+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
exit = 0
2026-12-27T08:17:23.188496+00:00
2026-12-27T08:17:23.188496+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-6dab342d.patch"
exit = 0
2026-12-27T08:17:23.365168+00:00
2026-12-27T08:17:23.365168+00:00
$ git apply --no-index "<workspace>\.git\be790.diff"
exit = 0
2026-12-27T08:17:23.518753+00:00
2026-12-27T08:17:23.518753+00:00
$ git apply --stat "<workspace>\.git\be790.diff"
 docs/COMPACTION.md            |    5 +++
 server.py                     |   33 +++++++++-----------
 tests/test_compaction_http.py |   68 +++++++++++++++++++++++++++++++++++++++++
 3 files changed, 88 insertions(+), 18 deletions(-)
exit = 0
2026-12-27T08:17:23.604466+00:00
2026-12-27T08:17:23.604466+00:00
$ git apply --reverse --check "<workspace>\.git\be790.diff"
exit = 0
2026-12-27T08:17:23.698663+00:00
```

## Git final

```text
2026-12-27T08:26:57.885358+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T08:26:57.966106+00:00
2026-12-27T08:26:57.966106+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-be790dbe.patch"
exit = 0
2026-12-27T08:26:58.040783+00:00
2026-12-27T08:26:58.040783+00:00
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
2026-12-27T08:26:58.203480+00:00
2026-12-27T08:26:58.203480+00:00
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
?? docs/COMPACTACAO-P0-6dab342d.patch
?? docs/COMPACTACAO-P0-be790dbe.patch
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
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
2026-12-27T08:26:58.314050+00:00
```
