# Revisão de compatibilidade — legado e conflitos V2

Pedido de revisão `6dab342d62b169e03677bda5a27aa985c45dfc70bd9b9ae0d59ae111810e3db2` (identificador externo). Base Git `9be6e35cb6d830ea5475b9c4d58105113eb34324`.
Para reproduzir em cópia limpa da base, aplique em ordem:

1. [Patch cumulativo anterior](COMPACTACAO-P0-f2afc797.patch) SHA-256 LF `6e50a5fccdfe1bf9838022dc1e6c34764f19866aa662ba22ab567496271e316f`.
2. [Delta desta revisão](COMPACTACAO-P0-6dab342d.patch) SHA-256 LF `7aebde69f5cc12a6e934f43ea4fcde1b014b1f82a58cc4afc9654a1ca35f73b7`.

O segundo arquivo contém o diff dos seis arquivos corrigidos, inclusive os testes.
Os comandos abaixo usaram uma cópia idêntica desse delta, `.git/p0-6dab.delta`.
Não reaplique sobre o workspace atualizado. Para comparar sem editar, use
`git apply --reverse --check docs/COMPACTACAO-P0-6dab342d.patch`.
O manifesto foi comparado antes e depois das execuções. Colunas: SHA-256
normalizado LF (igual na cópia aplicada e no workspace), SHA-256 bruto
do workspace, arquivo. A matriz, o recorte detalhado e os workers foram
executados na cópia aplicada. Núcleo e suíte completa rodaram no workspace.
Ambientes Windows com estado temporário, Python 3.11.18 e dados simulados.
`PYTEST_ADDOPTS=--tb=line --show-capture=no -rs`; PyInstaller 6.22.3 no
`PYTHONPATH` temporário da sonda. Saídas combinadas com UTC, caminhos locais
abreviados e espaços finais removidos. O Desktop 2.6.6 não foi localizado.

## 1. Contrato legado

Sem alias, `request_kind=compaction` mantém o guia de quatro itens, mesmo com
opções JSON herdadas. Com alias e o mesmo sinal, o formato do cliente prevalece.
O teste entrega a mesma prosa nos dois caminhos: sucesso no legado e erro sem
armazenamento no alias JSON. São 3 APIs × 2 transportes × 2 formatos × 2 sinais.
Antes da correção, no recorte inicial com `json_object` e o caso de isolamento,
`pytest -k "request_kind_format_policy or json_sem_tools"` terminou com código 1:

```text
FAILED tests/test_compaction_isolation.py::test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-http-chat]
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-http-responses]
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-http-anthropic]
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-sse-chat]
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-sse-responses]
FAILED tests/test_compaction_http.py::test_request_kind_format_policy[legacy-sse-anthropic]
7 failed, 6 passed, 919 deselected in 1.75s
```

## 2. Aviso do assistente

Saída de quatro configurações JSONC temporárias: outro provedor, modelo Muse,
configuração vazia e JSON inválido. Para cada uma, `_save_config` gerou o
fragmento e o estado usado em `config_notice`. Abaixo: estado, linha do fragmento e
texto da janela (sem abrir interface). Os testes conferem a preservação dos bytes.

```text
other: status=conflict original=identical private_marker=absent
// CONFLITO DETECTADO: agents.compaction.model já usa outro provedor
CONFLITO DETECTADO: sua configuração foi preservada, sem alteração, e agents.compaction.model já usa outro provedor (ou um modelo fora do provedor muse). Não sobrescreva essa escolha ao incorporar o fragmento; só troque o modelo de resumo se você decidir isso. O aviso específico está no topo do arquivo.
muse: status=none original=identical private_marker=absent
// Sem conflito detectado: nos arquivos examinados, agents.compaction.model
Sua configuração foi preservada, sem alteração. Sem conflito detectado em agents.compaction.model. Incorpore providers.muse e agents.compaction deste fragmento à configuração ativa, seguindo as instruções de merge e reversão no topo do arquivo.
none: status=none original=identical private_marker=absent
// Sem conflito detectado: nos arquivos examinados, agents.compaction.model
Sua configuração foi preservada, sem alteração. Sem conflito detectado em agents.compaction.model. Incorpore providers.muse e agents.compaction deste fragmento à configuração ativa, seguindo as instruções de merge e reversão no topo do arquivo.
invalid: status=unknown original=identical private_marker=absent
// AVISO de conflito: não consegui confirmar se agents.compaction.model
Sua configuração foi preservada, sem alteração. Não consegui confirmar se agents.compaction.model já usa outro provedor: confira manualmente antes do merge e não sobrescreva outra escolha. As instruções de merge, conflito e reversão estão no topo do arquivo.
```

## Recorte detalhado após a correção

```text
2026-12-27T08:03:56.914444+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py tests/test_compaction_isolation.py tests/test_muse_facil.py -vv -k "request_kind_format_policy or json_sem_tools or fragment or conflict or jsonc or compaction_agent"
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 975 items / 936 deselected / 39 selected

tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-chat] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-http-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-legacy-sse-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-http-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_object-alias-and-kind-sse-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-legacy-sse-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-http-anthropic] PASSED [ 69%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-chat] PASSED [ 71%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_request_kind_format_policy[json_schema-alias-and-kind-sse-anthropic] PASSED [ 76%]
tests/test_compaction_isolation.py::test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge PASSED [ 79%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives PASSED [ 82%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives PASSED [ 84%]
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none PASSED [ 87%]
tests/test_muse_facil.py::SetupTests::test_conflict_fragment_and_gui_preserve_choice_without_values PASSED [ 89%]
tests/test_muse_facil.py::SetupTests::test_normal_and_unknown_notices_differ_from_conflict PASSED [ 92%]
tests/test_muse_facil.py::SetupTests::test_v1_fragment_is_preserved_plain_json PASSED [ 94%]
tests/test_muse_facil.py::SetupTests::test_v1_ignores_compaction_conflict PASSED [ 97%]
tests/test_muse_facil.py::SetupTests::test_v2_fragment_warns_about_agent_and_provider_conflict PASSED [100%]

=========== 39 passed, 936 deselected, 25 subtests passed in 2.23s ============
exit = 0
2026-12-27T08:04:00.147996+00:00
```

## Núcleo

A [reprodução de referência](PROVA-P0-f2afc797.md) documenta 75 aprovações e
4 falhas no conjunto inicial de 79. Dois casos de isolamento e seis do assistente
levaram a 87. A diferença entre as coletas de 87 e 93 contém somente estes seis
novos casos do assistente. Os subtestes não são novos IDs coletados.

```text
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_json_and_jsonc_positives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_negatives
tests/test_muse_facil.py::SetupTests::test_compaction_conflict_unknown_never_claims_none
tests/test_muse_facil.py::SetupTests::test_conflict_fragment_and_gui_preserve_choice_without_values
tests/test_muse_facil.py::SetupTests::test_normal_and_unknown_notices_differ_from_conflict
tests/test_muse_facil.py::SetupTests::test_v1_ignores_compaction_conflict
```


```text
2026-12-27T08:03:52.900941+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 5.05s
exit = 0
2026-12-27T08:03:59.019656+00:00
```

## Matriz das três APIs (894 anteriores + 24 desta revisão)

```text
2026-12-27T08:03:56.938027+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  7%]
........................................................................ [ 15%]
........................................................................ [ 23%]
........................................................................ [ 31%]
........................................................................ [ 39%]
........................................................................ [ 47%]
........................................................................ [ 54%]
........................................................................ [ 62%]
........................................................................ [ 70%]
........................................................................ [ 78%]
........................................................................ [ 86%]
........................................................................ [ 94%]
......................................................                   [100%]
918 passed in 10.88s
exit = 0
2026-12-27T08:04:08.823586+00:00
```

## Inicializadores Python, EXE de teste e Agendador

```text
2026-12-27T08:03:56.927738+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
419 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
419 INFO: Python: 3.11.18
439 INFO: Platform: Windows-10-10.0.26200-SP0
439 INFO: Python environment: <workspace>\.venv
449 INFO: wrote <applied>\.venv\p0-probe-jfvumih0\MuseGateway.spec
MuseGateway.exe SHA256 3de96c25b953aaeab19c2f0eec32bd8d4386ba4452aa80bdef32cb2378364b57
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798358680.8079343, "turn_id": "e52e302bab2f4aa4", "dur_ms": 31, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798358683.81403, "turn_id": "d9822b2d92b74b92", "dur_ms": 16, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798358685.4340594, "turn_id": "48efa0d795424f89", "dur_ms": 31, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T08:04:45.863549+00:00
```

## Suíte completa

```text
2026-12-27T08:03:56.951670+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  7%]
........................................................................ [  9%]
........................................................................ [ 12%]
........................................................................ [ 14%]
........................................................................ [ 17%]
........................................................................ [ 19%]
........................................................................ [ 21%]
........................................................................ [ 24%]
........................................................................ [ 26%]
........................................................................ [ 29%]
........................................................................ [ 31%]
........................................................................ [ 34%]
........................................................................ [ 36%]
........................................................................ [ 38%]
........................................................................ [ 41%]
........................................................................ [ 43%]
........................................................................ [ 46%]
........................................................................ [ 48%]
........................................................................ [ 51%]
...............................s........................................ [ 53%]
........................................................................ [ 55%]
..................................................................................................................... [ 59%]
........................................................................ [ 62%]
s...................................................s................... [ 64%]
........................................................................ [ 67%]
........................................................................ [ 69%]
........................................................................ [ 72%]
........................................................................ [ 74%]
........................................................................ [ 76%]
........................................................................ [ 79%]
........................................................................ [ 81%]
........................................................................ [ 84%]
........................................................................ [ 86%]
........................................................................ [ 89%]
........................................................................ [ 91%]
........................................................................ [ 93%]
........................................................................ [ 96%]
........................................................................ [ 98%]
...................................                                      [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
2956 passed, 4 skipped, 27 subtests passed in 510.21s (0:08:30)
exit = 0
2026-12-27T08:12:29.129912+00:00
```

## Manifesto

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
6a738e13513888993456d0a1072a7f313b7a8f8b50a814edc27095dba94db508  6a738e13513888993456d0a1072a7f313b7a8f8b50a814edc27095dba94db508  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
4e95bcab4752e3d94b3dd463e3d94526c0344bb4ae5f92c0ea1881e393d97417  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
a1a4a57be7e27a84a5dfec673eaec5296ef933b986a6f03864d4ce893ac21c4c  95913a317d9ec122a58fa0d58bf0b05a738e14892dd12c8425add574dc50f0cf  server.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
6e6ed78b211e2d995c525fe56630a5f57be9492dfc76dd207003fd7723b0e9ad  6e6ed78b211e2d995c525fe56630a5f57be9492dfc76dd207003fd7723b0e9ad  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
8d5dda891df35c62ea884150468c31508b50ac8546717c45f56c50934d06787b  8d5dda891df35c62ea884150468c31508b50ac8546717c45f56c50934d06787b  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
```

## Aplicação e verificações Git

```text
2026-12-27T08:03:24.862183+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
exit = 0
2026-12-27T08:03:25.242518+00:00
2026-12-27T08:03:25.242518+00:00
$ git apply --stat "<workspace>\.git\p0-6dab.delta"
 docs/COMPACTION.md                 |   18 ++-
 scripts/muse_facil.py              |  211 +++++++++++++++++++++++++++++++-----
 server.py                          |   47 +++++---
 tests/test_compaction_isolation.py |    3 -
 tests/test_muse_facil.py           |  135 +++++++++++++++++++++++
 tests/test_compaction_http.py      |   30 +++++
 6 files changed, 393 insertions(+), 51 deletions(-)
exit = 0
2026-12-27T08:03:25.337129+00:00
2026-12-27T08:03:25.337129+00:00
$ git apply --no-index --check "<workspace>\.git\p0-6dab.delta"
exit = 0
2026-12-27T08:03:25.503613+00:00
2026-12-27T08:03:25.503613+00:00
$ git apply --no-index "<workspace>\.git\p0-6dab.delta"
exit = 0
2026-12-27T08:03:25.589839+00:00
2026-12-27T08:03:25.589839+00:00
$ git apply --reverse --check "<workspace>\.git\p0-6dab.delta"
exit = 0
2026-12-27T08:03:25.668265+00:00
```

```text
2026-12-27T08:13:47.930397+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T08:13:48.002081+00:00
2026-12-27T08:13:48.002081+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-6dab342d.patch"
exit = 0
2026-12-27T08:13:48.104486+00:00
2026-12-27T08:13:48.104486+00:00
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
2026-12-27T08:13:48.267670+00:00
2026-12-27T08:13:48.267670+00:00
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
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
2026-12-27T08:13:48.359849+00:00
```
