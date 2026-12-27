# Compactação P0 — prova cumulativa de produto e execução

Revisão externa avaliada: `f2afc797d2427da3190b9adca9ce5d9392ed42fc55c62bbb9f677b7ff6ab7fd4`.
Base Git: `9be6e35cb6d830ea5475b9c4d58105113eb34324`.
**[Diff cumulativo de 18 arquivos](COMPACTACAO-P0-f2afc797.patch)**, SHA-256 LF `6e50a5fccdfe1bf9838022dc1e6c34764f19866aa662ba22ab567496271e316f`.
O identificador externo não é um commit nem o hash deste pacote. A revisão indicada
acrescentou somente `docs/VALIDACAO-P0-e9acb506.md` (SHA-256 local `9e2d0d08aab6ff745f1b87806dc42e73fa741336e61309bf8880d0a2794ae66e`).
Os 10 hashes brutos registrados naquele documento ainda coincidem. A prova abaixo
usa novas execuções e compara diretamente os arquivos, sem depender do ID do relatório anterior.
Nesta entrega os únicos acréscimos à árvore de trabalho são o diff cumulativo e esta prova.

O patch é a diferença completa dos arquivos indicados para a base, incluindo quatro
trechos preexistentes de `MUSE_EXTERNAL_INSTANCE` em `server.py` e `scripts/muse_facil.py`
para não mascarar diferenças. Não inclui outros projetos, dados de execução, a captura
de tela ou mudanças separadas de estado externo. Os relatórios antigos citados na
documentação são históricos e não fazem parte do código que precisa ser aplicado.

## Onde revisar no patch

Linhas 420–441: preservação do formato e da última solicitação no corte do histórico.
522–525: alias V2 e seleção do agente. 1035–1156: falhas estruturadas, integridade
e validação. 1157–1350: fila, cancelamento, sessão isolada e publicação após validação.
1699 e 1733: retorno da ferramenta na sessão original e dois históricos longos.
1885–1932: migração e conflitos. 2243 em diante: controle de armazenamento e SSE.
O índice a seguir indica a primeira linha de cada diff.

```text
   1  README.md
  26  README.pt-BR.md
  52  docs/COMPACTION.md
 364  docs/muse-facil.md
 384  muse/bridge.py
 446  muse/client.py
 471  muse/responses_bridge.py
 501  scripts/muse_facil.py
 627  server.py
1691  tests/test_compaction_isolation.py
1798  tests/test_muse_facil.py
1994  tests/test_recuperacao_estabilidade.py
2018  tests/test_response_store.py
2032  tests/test_sessao_longa_ensaio.py
2061  opencode-v2.example.jsonc
2124  tests/test_compaction_http.py
3231  tests/test_compaction_urgente.py
3320  tests/probe_compaction_startup.py
```

## Reprodução e vínculo por conteúdo

Em duas cópias isoladas de `git -c core.autocrlf=false archive --format=zip 9be6e35cb6d830ea5475b9c4d58105113eb34324`,
na primeira copie apenas `tests/test_compaction_urgente.py` (mesmos bytes do workspace).
Na segunda, use `git apply --no-index --check <patch>` e `git apply --no-index <patch>`.
Não reaplique no workspace corrigido. `git apply --reverse --check <patch>` verifica
o sentido inverso sem editar. O manifesto foi comparado antes e depois dos testes.
Colunas: SHA-256 com CRLF convertido em LF (idêntico entre cópia aplicada e workspace),
SHA-256 dos bytes brutos do workspace, caminho. Os últimos 4 são controles sem diff.

<!-- manifesto-inicio -->

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
7f0b26470f81eae7616d2567c948e78737ded769644bccc7a8ed54af2241a23e  7f0b26470f81eae7616d2567c948e78737ded769644bccc7a8ed54af2241a23e  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
63fb62ed16d13aba0098167badf031e61197a5ec0e309c8f5f3d19e762dad21a  53d71abe2110fcad5435877478515967bd5678056553037366cd81a5cb3e9408  scripts/muse_facil.py
00dac56a2ac2111d7e439fdf9117275582dd1cae5d2da8980f5935abdaef9cc7  0476ecdf3f0037d5263bad9912c72b95b388404f15c67e8c7f363d59922aa3f4  server.py
efa373a51137403b885c66ca02e87310eecdabef772bacb6da11b8c9a5aedb12  efa373a51137403b885c66ca02e87310eecdabef772bacb6da11b8c9a5aedb12  tests/test_compaction_isolation.py
b22a874a74e2d98382c3e635d133414ff35df1669cf576f7e6dc6b2e64ab6c13  b22a874a74e2d98382c3e635d133414ff35df1669cf576f7e6dc6b2e64ab6c13  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
6a43321282bc61678f0688db080518bfccae0440229db302f0c8e83c9757dc49  6a43321282bc61678f0688db080518bfccae0440229db302f0c8e83c9757dc49  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
```

<!-- manifesto-fim -->

Execute este verificador com Python a partir da raiz do workspace. Além da conferência
dos arquivos, ele pode verificar a cópia limpa já corrigida passando a pasta como argumento.

```python
from pathlib import Path
from hashlib import sha256
import sys
def lf(p):
    return p.read_bytes().replace(b"\r\n", b"\n")
patch = Path("docs/COMPACTACAO-P0-f2afc797.patch")
assert sha256(lf(patch)).hexdigest() == "6e50a5fccdfe1bf9838022dc1e6c34764f19866aa662ba22ab567496271e316f"
doc = Path("docs/PROVA-P0-f2afc797.md").read_text(encoding="utf-8")
rows = doc.split("<!-- manifesto-inicio -->", 1)[1].split("```text\n", 1)[1].split("```", 1)[0].splitlines()
assert len(rows) == 22
for row in rows:
    expected, raw, name = row.split("  ")
    assert sha256(lf(Path(name))).hexdigest() == expected, name
    if len(sys.argv) > 1:
        assert sha256(lf(Path(sys.argv[1]) / name)).hexdigest() == expected, name
print("patch e 22 arquivos conferidos (LF)")
```

## Como os testes foram executados

Windows, Python 3.11.18 da `.venv` do workspace, adaptador simulado, `MUSE_STATE_DIR`
temporário diferente por comando. Núcleo, HTTP/SSE e sonda executados **na cópia
obtida aplicando este patch**. Núcleo repetido e suíte completa executados no workspace,
que contém também testes preexistentes fora do P0. A sonda requer pasta `.venv` vazia
na cópia e PyInstaller 6.22.3 no `PYTHONPATH` temporário; exercita os workers sem socket.
Captura de stdout e stderr combinados, horários UTC, caminhos abreviados, espaços
finais e CRLF normalizados. `PYTEST_ADDOPTS=--tb=line --show-capture=no -rs`;
na reprodução inicial `--tb=short --show-capture=no`.

Desktop 2.6.6 não localizado: seleção real, aplicação do resumo e consumo SSE no cliente
continuam pendentes. O caso das 14h28 não foi reproduzido.

## Base + somente apêndice A — reprodução inicial (falhas esperadas)

```text
2026-12-27T07:46:38.712523+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
F.FFF................................................................... [ 91%]
.......                                                                  [100%]
================================== FAILURES ===================================
________________ test_c01_config_v2_publica_e_seleciona_alias _________________
tests\test_compaction_urgente.py:20: in test_c01_config_v2_publica_e_seleciona_alias
    assert "muse-compaction" in models
E   AssertionError: assert 'muse-compaction' in {'muse': {'name': 'Muse', 'limit': {'context': 200000, 'output': 32768}}}
____________________ test_c03_sem_segundo_formato_no_alias ____________________
tests\test_compaction_urgente.py:50: in test_c03_sem_segundo_formato_no_alias
    assert "Estruture o resumo com, nesta ordem" not in prompt
E   AssertionError: assert 'Estruture o... nesta ordem' not in '[system ins...so pendente.'
E
E     'Estruture o resumo com, nesta ordem' is contained here:
E       o resumo]
E       Estruture o resumo com, nesta ordem:
E       1) Objetivo da tarefa.
E       2) Restricoes e formato combinados (nomes de arquivos, campos, protocolo de conferencia).
E       3) Estado REAL verificado ate agora, com contagens exatas: so conste como pronto o que foi escrito e conferido de fato....
E
E     ...Full output truncated, use '-vv' to show
_________________ test_c04_erro_nao_vira_resumo[False-False] __________________
tests\test_compaction_urgente.py:66: in test_c04_erro_nao_vira_resumo
    assert response.status_code == 502
E   assert 200 == 502
E    +  where 200 = <Response [200 OK]>.status_code
__________________ test_c04_erro_nao_vira_resumo[True-True] ___________________
tests\test_compaction_urgente.py:61: in test_c04_erro_nao_vira_resumo
    assert any(f.get("error") for f in frames)
E   assert False
E    +  where False = any(<generator object test_c04_erro_nao_vira_resumo.<locals>.<genexpr> at 0x000001247D2E50E0>)
=========================== short test summary info ===========================
FAILED tests/test_compaction_urgente.py::test_c01_config_v2_publica_e_seleciona_alias
FAILED tests/test_compaction_urgente.py::test_c03_sem_segundo_formato_no_alias
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[False-False]
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[True-True]
4 failed, 75 passed in 6.58s
exit = 1
2026-12-27T07:46:46.330739+00:00
```

## De 79 para 87: diferença dos IDs do pytest

Base: 72 existentes + 7 do apêndice (C04 e C05 parametrizados) = 79.
No isolamento, dois acréscimos (ferramenta concorrente, histórico longo) e uma
renomeação do teste de JSON/vazio. No assistente, seis novos casos. Assim, 9 IDs
entraram e 1 saiu: 79 + 9 − 1 = 87. Os dois subtestes de workers não são itens
extras de coleta. As duas listas completas estão no final, antes da matriz.

```text
79 -> 87
- tests/test_compaction_isolation.py::test_tools_instrucoes_e_json_nao_vao_e_vazio_nao_gera_nudge
+ tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool
+ tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes
+ tests/test_compaction_isolation.py::test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge
+ tests/test_muse_facil.py::SetupTests::test_scheduled_launcher_preserves_state
+ tests/test_muse_facil.py::SetupTests::test_v1_fragment_is_preserved_plain_json
+ tests/test_muse_facil.py::SetupTests::test_v2_compaction_limits_are_independent_copies
+ tests/test_muse_facil.py::SetupTests::test_v2_example_file_is_synthetic_and_complete
+ tests/test_muse_facil.py::SetupTests::test_v2_fragment_warns_about_agent_and_provider_conflict
+ tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout
```

## Aplicação na segunda cópia e comparação com o manifesto anterior

```text
2026-12-27T07:46:03.782605+00:00
$ git apply --stat "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
 README.md                              |    7
 README.pt-BR.md                        |    8
 docs/COMPACTION.md                     |  271 +++++++-
 docs/muse-facil.md                     |    4
 muse/bridge.py                         |   17
 muse/client.py                         |    7
 muse/responses_bridge.py               |   12
 scripts/muse_facil.py                  |   75 ++
 server.py                              |  626 ++++++++++++++++--
 tests/test_compaction_isolation.py     |   68 ++
 tests/test_muse_facil.py               |  139 ++++
 tests/test_recuperacao_estabilidade.py |    6
 tests/test_response_store.py           |    3
 tests/test_sessao_longa_ensaio.py      |   11
 opencode-v2.example.jsonc              |   57 ++
 tests/test_compaction_http.py          | 1101 ++++++++++++++++++++++++++++++++
 tests/test_compaction_urgente.py       |   83 ++
 tests/probe_compaction_startup.py      |  172 +++++
 18 files changed, 2518 insertions(+), 149 deletions(-)
exit = 0
2026-12-27T07:46:03.869469+00:00
2026-12-27T07:46:03.869469+00:00
$ git apply --no-index --check "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
exit = 0
2026-12-27T07:46:04.240934+00:00
2026-12-27T07:46:04.240934+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
exit = 0
2026-12-27T07:46:04.357062+00:00
SHA-256 (workspace) matches previous manifest: 10/10
docs/COMPACTION.md
muse/bridge.py
muse/client.py
muse/responses_bridge.py
scripts/muse_facil.py
server.py
tests/test_compaction_http.py
tests/test_compaction_urgente.py
tests/probe_compaction_startup.py
scripts/start_gateway.cmd
```

## Núcleo na cópia aplicada

```text
2026-12-27T07:47:20.812594+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
........................................................................ [ 82%]
...............                                                        [100%]
87 passed, 2 subtests passed in 6.21s
exit = 0
2026-12-27T07:47:28.093809+00:00
```

## Núcleo no workspace

```text
2026-12-27T07:47:25.780722+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
........................................................................ [ 82%]
...............                                                        [100%]
87 passed, 2 subtests passed in 4.95s
exit = 0
2026-12-27T07:47:31.689985+00:00
```

## HTTP e SSE na cópia aplicada — recorte dos 894 IDs distintos

```text
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv
tests/test_compaction_http.py::test_falha_depois_do_ping[chat] PASSED    [ 11%]
tests/test_compaction_http.py::test_falha_depois_do_ping[responses] PASSED [ 11%]
tests/test_compaction_http.py::test_falha_depois_do_ping[anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_cancelamento_na_fila_sem_geracao PASSED [ 90%]
tests/test_compaction_http.py::test_cancelamento_real_antes_do_primeiro_delta PASSED [ 90%]
tests/test_compaction_http.py::test_cancelamento_durante_envio PASSED    [ 90%]
tests/test_compaction_http.py::test_cancelamento_durante_buffer_libera_sessao PASSED [ 90%]
============================ 894 passed in 10.42s =============================
exit = 0
```

## Sonda Python, EXE e Agendador na cópia aplicada

```text
2026-12-27T07:47:20.782854+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
439 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
439 INFO: Python: 3.11.18
466 INFO: Platform: Windows-10-10.0.26200-SP0
466 INFO: Python environment: <workspace>\.venv
476 INFO: wrote <applied>\.venv\p0-probe-8m9z5zxp\MuseGateway.spec
MuseGateway.exe SHA256 c463c94b8f8bc310bf54d85561681391df67e1beccab0d9f74cabc569e5b73ef
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798357684.2724574, "turn_id": "1d71d1d30794429f", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798357687.2788367, "turn_id": "6b3c5849cf824414", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798357688.9183419, "turn_id": "327009c4efc948d1", "dur_ms": 31, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T07:48:09.386274+00:00
```

## Suíte completa do workspace

```text
2026-12-27T07:47:20.774339+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  7%]
........................................................................ [  9%]
........................................................................ [ 12%]
........................................................................ [ 14%]
........................................................................ [ 17%]
........................................................................ [ 19%]
........................................................................ [ 22%]
........................................................................ [ 24%]
........................................................................ [ 27%]
........................................................................ [ 29%]
........................................................................ [ 31%]
........................................................................ [ 34%]
........................................................................ [ 36%]
........................................................................ [ 39%]
........................................................................ [ 41%]
........................................................................ [ 44%]
........................................................................ [ 46%]
........................................................................ [ 49%]
........................................................................ [ 51%]
.......s................................................................ [ 54%]
........................................................................ [ 56%]
...................................................................... [ 58%]
........................................................................ [ 61%]
.................s...................................................s.. [ 63%]
........................................................................ [ 66%]
........................................................................ [ 68%]
........................................................................ [ 71%]
........................................................................ [ 73%]
........................................................................ [ 76%]
........................................................................ [ 78%]
........................................................................ [ 81%]
........................................................................ [ 83%]
........................................................................ [ 85%]
........................................................................ [ 88%]
........................................................................ [ 90%]
........................................................................ [ 93%]
........................................................................ [ 95%]
........................................................................ [ 98%]
....................................................                     [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
2926 passed, 4 skipped, 2 subtests passed in 489.64s (0:08:09)
exit = 0
2026-12-27T07:55:32.446723+00:00
```

## Estado Git final, incluindo novos arquivos

```text
2026-12-27T07:56:46.765820+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T07:56:46.837256+00:00
2026-12-27T07:56:46.837256+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-f2afc797.patch"
exit = 0
2026-12-27T07:56:46.930227+00:00
2026-12-27T07:56:46.930227+00:00
$ git diff --check
warning: in the working copy of 'README.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'README.pt-BR.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/COMPACTION.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/muse-facil.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/client.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/responses_bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'server.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_compaction_isolation.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_recuperacao_estabilidade.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_response_store.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_sessao_longa_ensaio.py', LF will be replaced by CRLF the next time Git touches it
exit = 0
2026-12-27T07:56:47.071822+00:00
2026-12-27T07:56:47.071822+00:00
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
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
2026-12-27T07:56:47.162868+00:00
2026-12-27T07:56:47.162868+00:00
$ git ls-files --others --exclude-standard
Captura de tela 2026-12-16 002439.png
docs/COMPACTACAO-P0-f2afc797.patch
docs/COMPACTACAO-P0.patch
docs/ESTADO-GIT-COMPACTACAO-P0.md
docs/PROVA-P0-f2afc797.md
docs/VALIDACAO-COMPACTACAO-P0.md
docs/VALIDACAO-P0-e9acb506.md
docs/estado-externo.md
opencode-v2.example.jsonc
scripts/estado_externo.py
tests/probe_compaction_startup.py
tests/test_compaction_http.py
tests/test_compaction_urgente.py
tests/test_estado_externo.py
exit = 0
2026-12-27T07:56:47.235500+00:00
```

## Coleta inicial

```text
2026-12-27T07:46:34.621838+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py --collect-only
tests/test_compaction_urgente.py::test_c01_config_v2_publica_e_seleciona_alias
tests/test_compaction_urgente.py::test_c02_sinal_explicito_sem_adivinhar_pela_conversa
tests/test_compaction_urgente.py::test_c03_sem_segundo_formato_no_alias
tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[False-False]
tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[True-True]
tests/test_compaction_urgente.py::test_c05_sem_falso_positivo_por_tamanho_ou_citacao[Resumo de teste. AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA]
tests/test_compaction_urgente.py::test_c05_sem_falso_positivo_por_tamanho_ou_citacao[Exemplo de mensagem de erro: Encontrei um problema ao responder. Tente novamente.]
tests/test_compaction_isolation.py::test_resumo_mesma_chave_sem_gateway_task_nao_orfana_invoke_pendente
tests/test_compaction_isolation.py::test_compactacao_com_tool_result_no_fim_nao_faz_pop_da_pendencia
tests/test_compaction_isolation.py::test_resumo_com_tarefa_ativa_nao_toca_ledger_nem_contadores
tests/test_compaction_isolation.py::test_resumo_prefixo_alterado_outra_chave_nao_toca_pendencia
tests/test_compaction_isolation.py::test_deteccao_somente_por_sinal_explicito
tests/test_compaction_isolation.py::test_alias_de_modelo_usa_rota_isolada_e_loga_sem_conteudo
tests/test_compaction_isolation.py::test_guia_do_resumo_so_na_rota_compaction
tests/test_compaction_isolation.py::test_prosa_sem_sinal_nao_e_compactacao
tests/test_compaction_isolation.py::test_compactacao_com_gateway_task_retorna_400_sem_tocar_ledger
tests/test_compaction_isolation.py::test_pool_sessao_e_trava_de_compactacao_sao_separados
tests/test_compaction_isolation.py::test_tools_instrucoes_e_json_nao_vao_e_vazio_nao_gera_nudge
tests/test_compaction_isolation.py::test_compactacao_nao_chama_nudge_nem_continuation
tests/test_compaction_isolation.py::test_invoke_residual_na_compactacao_nao_vira_pendencia
tests/test_compaction_isolation.py::test_responses_alias_e_request_kind_usam_rota_isolada
tests/test_compaction_isolation.py::test_anthropic_alias_usa_rota_isolada
tests/test_compaction_isolation.py::test_modo_sessao_fixa_nao_reusa_sessao_principal_na_compactacao
tests/test_compaction_isolation.py::test_sweeper_preserva_trava_compact_com_entry_viva
tests/test_compaction_isolation.py::test_forget_session_ao_fim_da_compactacao_e_em_erro
tests/test_compaction_isolation.py::test_journal_metricas_e_consumo_usam_sessao_compact
tests/test_compaction_isolation.py::test_metricas_preservam_prefixo_compact_e_hash_curto
tests/test_compaction_isolation.py::test_gateway_task_null_permitido_e_request_kind_estranho_nao_classifica
tests/test_compaction_isolation.py::test_duas_compactacoes_mesma_conversa_serializadas_pela_trava
tests/test_compaction_isolation.py::test_pool_cheio_durante_resumo_erro_sem_tocar_pendencia
tests/test_compaction_isolation.py::test_resumo_truncado_entregue_como_veio_sem_retry
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-True-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-True-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-True-True]
tests/test_compaction_scenarios.py::test_compactacao_completa_muda_chave_e_isola_ledger[False]
tests/test_compaction_scenarios.py::test_compactacao_completa_muda_chave_e_isola_ledger[True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[ttl-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[ttl-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[sid-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[sid-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[unbound-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[unbound-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[restart-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[restart-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[lru-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[lru-True]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/chat/completions]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/responses]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/messages]
tests/test_compaction_scenarios.py::test_flag_review_desativada_preserva_texto_comum
tests/test_sessao_longa_ensaio.py::test_ensaio_90_turnos_tres_conversas_isoladas
tests/test_muse_facil.py::SetupTests::test_another_project_must_select_its_own_file
tests/test_muse_facil.py::SetupTests::test_client_versions_and_references
tests/test_muse_facil.py::SetupTests::test_env_secret_never_in_config
tests/test_muse_facil.py::SetupTests::test_existing_server_is_untouched
tests/test_muse_facil.py::SetupTests::test_first_start_repeat_and_requirements_change
tests/test_muse_facil.py::SetupTests::test_http_checks
tests/test_muse_facil.py::SetupTests::test_install_failure_does_not_mark_ready
tests/test_muse_facil.py::SetupTests::test_missing_or_empty
tests/test_muse_facil.py::SetupTests::test_never_overwrite
tests/test_muse_facil.py::SetupTests::test_override_never_installs_packages
tests/test_muse_facil.py::SetupTests::test_paths_and_port
tests/test_muse_facil.py::SetupTests::test_portable_needs_no_venv
tests/test_muse_facil.py::SetupTests::test_preferences_store_path_only
tests/test_muse_facil.py::SetupTests::test_preflight
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_missing_or_expired_session
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_wrong_format_or_domain
tests/test_muse_facil.py::SetupTests::test_ready_message_ignores_ansi_colors
tests/test_muse_facil.py::SetupTests::test_venv_not_overwritten
tests/test_muse_facil.py::SetupTests::test_worker_lifecycle

79 tests collected in 2.13s
exit = 0
2026-12-27T07:46:37.806742+00:00
```

## Coleta após aplicação

```text
2026-12-27T07:46:37.809914+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py --collect-only
tests/test_compaction_urgente.py::test_c01_config_v2_publica_e_seleciona_alias
tests/test_compaction_urgente.py::test_c02_sinal_explicito_sem_adivinhar_pela_conversa
tests/test_compaction_urgente.py::test_c03_sem_segundo_formato_no_alias
tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[False-False]
tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[True-True]
tests/test_compaction_urgente.py::test_c05_sem_falso_positivo_por_tamanho_ou_citacao[Resumo de teste. AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA]
tests/test_compaction_urgente.py::test_c05_sem_falso_positivo_por_tamanho_ou_citacao[Exemplo de mensagem de erro: Encontrei um problema ao responder. Tente novamente.]
tests/test_compaction_isolation.py::test_resumo_mesma_chave_sem_gateway_task_nao_orfana_invoke_pendente
tests/test_compaction_isolation.py::test_compactacao_com_tool_result_no_fim_nao_faz_pop_da_pendencia
tests/test_compaction_isolation.py::test_resumo_com_tarefa_ativa_nao_toca_ledger_nem_contadores
tests/test_compaction_isolation.py::test_resumo_prefixo_alterado_outra_chave_nao_toca_pendencia
tests/test_compaction_isolation.py::test_deteccao_somente_por_sinal_explicito
tests/test_compaction_isolation.py::test_alias_de_modelo_usa_rota_isolada_e_loga_sem_conteudo
tests/test_compaction_isolation.py::test_alias_em_paralelo_com_retorno_de_tool
tests/test_compaction_isolation.py::test_alias_preserva_contrato_em_historicos_grandes
tests/test_compaction_isolation.py::test_guia_do_resumo_so_na_rota_compaction
tests/test_compaction_isolation.py::test_prosa_sem_sinal_nao_e_compactacao
tests/test_compaction_isolation.py::test_compactacao_com_gateway_task_retorna_400_sem_tocar_ledger
tests/test_compaction_isolation.py::test_pool_sessao_e_trava_de_compactacao_sao_separados
tests/test_compaction_isolation.py::test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge
tests/test_compaction_isolation.py::test_compactacao_nao_chama_nudge_nem_continuation
tests/test_compaction_isolation.py::test_invoke_residual_na_compactacao_nao_vira_pendencia
tests/test_compaction_isolation.py::test_responses_alias_e_request_kind_usam_rota_isolada
tests/test_compaction_isolation.py::test_anthropic_alias_usa_rota_isolada
tests/test_compaction_isolation.py::test_modo_sessao_fixa_nao_reusa_sessao_principal_na_compactacao
tests/test_compaction_isolation.py::test_sweeper_preserva_trava_compact_com_entry_viva
tests/test_compaction_isolation.py::test_forget_session_ao_fim_da_compactacao_e_em_erro
tests/test_compaction_isolation.py::test_journal_metricas_e_consumo_usam_sessao_compact
tests/test_compaction_isolation.py::test_metricas_preservam_prefixo_compact_e_hash_curto
tests/test_compaction_isolation.py::test_gateway_task_null_permitido_e_request_kind_estranho_nao_classifica
tests/test_compaction_isolation.py::test_duas_compactacoes_mesma_conversa_serializadas_pela_trava
tests/test_compaction_isolation.py::test_pool_cheio_durante_resumo_erro_sem_tocar_pendencia
tests/test_compaction_isolation.py::test_resumo_truncado_entregue_como_veio_sem_retry
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[system-True-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[first-True-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-False-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-False-True]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-True-False]
tests/test_compaction_scenarios.py::test_prefixo_estavel_retem_mas_mudanca_isola[user-True-True]
tests/test_compaction_scenarios.py::test_compactacao_completa_muda_chave_e_isola_ledger[False]
tests/test_compaction_scenarios.py::test_compactacao_completa_muda_chave_e_isola_ledger[True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[ttl-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[ttl-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[sid-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[sid-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[unbound-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[unbound-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[restart-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[restart-True]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[lru-False]
tests/test_compaction_scenarios.py::test_ciclo_de_vida_nao_transfere_prova[lru-True]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/chat/completions]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/responses]
tests/test_compaction_scenarios.py::test_adaptadores_controle_e_rejeicao[/v1/messages]
tests/test_compaction_scenarios.py::test_flag_review_desativada_preserva_texto_comum
tests/test_sessao_longa_ensaio.py::test_ensaio_90_turnos_tres_conversas_isoladas
tests/test_muse_facil.py::SetupTests::test_another_project_must_select_its_own_file
tests/test_muse_facil.py::SetupTests::test_client_versions_and_references
tests/test_muse_facil.py::SetupTests::test_env_secret_never_in_config
tests/test_muse_facil.py::SetupTests::test_existing_server_is_untouched
tests/test_muse_facil.py::SetupTests::test_first_start_repeat_and_requirements_change
tests/test_muse_facil.py::SetupTests::test_http_checks
tests/test_muse_facil.py::SetupTests::test_install_failure_does_not_mark_ready
tests/test_muse_facil.py::SetupTests::test_missing_or_empty
tests/test_muse_facil.py::SetupTests::test_never_overwrite
tests/test_muse_facil.py::SetupTests::test_override_never_installs_packages
tests/test_muse_facil.py::SetupTests::test_paths_and_port
tests/test_muse_facil.py::SetupTests::test_portable_needs_no_venv
tests/test_muse_facil.py::SetupTests::test_preferences_store_path_only
tests/test_muse_facil.py::SetupTests::test_preflight
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_missing_or_expired_session
tests/test_muse_facil.py::SetupTests::test_preflight_rejects_wrong_format_or_domain
tests/test_muse_facil.py::SetupTests::test_ready_message_ignores_ansi_colors
tests/test_muse_facil.py::SetupTests::test_scheduled_launcher_preserves_state
tests/test_muse_facil.py::SetupTests::test_v1_fragment_is_preserved_plain_json
tests/test_muse_facil.py::SetupTests::test_v2_compaction_limits_are_independent_copies
tests/test_muse_facil.py::SetupTests::test_v2_example_file_is_synthetic_and_complete
tests/test_muse_facil.py::SetupTests::test_v2_fragment_warns_about_agent_and_provider_conflict
tests/test_muse_facil.py::SetupTests::test_venv_not_overwritten
tests/test_muse_facil.py::SetupTests::test_worker_lifecycle
tests/test_muse_facil.py::SetupTests::test_workers_preserve_metrics_state_without_stdout

87 tests collected in 2.00s
exit = 0
2026-12-27T07:46:40.821121+00:00
```

## Matriz HTTP e SSE completa na cópia aplicada

```text
2026-12-27T07:47:25.775616+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 894 items

tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-chat] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-responses] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-sem-sse-anthropic] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-chat] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-responses] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-exata-fragmentada-com-sse-anthropic] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-sem-sse-chat] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-sem-sse-responses] PASSED [  0%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-sem-sse-anthropic] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-com-sse-chat] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-com-sse-responses] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[frase-com-espacos-ao-redor-com-sse-anthropic] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-sem-sse-chat] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-sem-sse-responses] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-sem-sse-anthropic] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-com-sse-chat] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-com-sse-responses] PASSED [  1%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[so-espacos-com-sse-anthropic] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-sem-sse-chat] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-sem-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-sem-sse-anthropic] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-com-sse-chat] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-com-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[vazio-com-sse-anthropic] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-sem-sse-chat] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-sem-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-sem-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-com-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-com-sse-responses] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[texto-nao-string-com-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-sem-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-sem-sse-responses] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-sem-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-com-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-com-sse-responses] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-apos-terminal-com-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-sem-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-sem-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-sem-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-com-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-com-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[terminal-contraditorio-com-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-anthropic] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-responses] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-anthropic] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-responses] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-anthropic] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-responses] PASSED [ 10%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-chat] PASSED [ 11%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_falha_depois_do_ping[chat] PASSED    [ 11%]
tests/test_compaction_http.py::test_falha_depois_do_ping[responses] PASSED [ 11%]
tests/test_compaction_http.py::test_falha_depois_do_ping[anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[401] PASSED [ 11%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[429] PASSED [ 11%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[503] PASSED [ 12%]
tests/test_compaction_http.py::test_summary_ignores_non_error_metadata_and_quoted_codes PASSED [ 12%]
tests/test_compaction_http.py::test_explicit_http_error_range[status] PASSED [ 12%]
tests/test_compaction_http.py::test_explicit_http_error_range[status_code] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-anthropic] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-chat] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-anthropic] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-http-chat] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-http-responses] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 65%]
tests/test_compaction_http.py::test_structured_error_category[done_error_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-http-chat] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-http-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-http-chat] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-http-responses] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-http-chat] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-http-responses] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[presentation_error-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-http-chat] PASSED [ 68%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-http-responses] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_kind-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 69%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[bare_payload-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[terminal_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-http-chat] PASSED [ 70%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-http-responses] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_402-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-http-chat] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-http-responses] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-http-anthropic] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 71%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[text_http_503-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-responses] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-responses] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-chat] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-chat] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-http-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-http-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-http-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[extra-http-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-http-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[prose-http-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-http-responses] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-http-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-responses] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-responses] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[text-http-chat] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-http-responses] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-http-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-chat] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-responses] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_json_object_rejects_array PASSED [ 89%]
tests/test_compaction_http.py::test_limite_de_memoria PASSED             [ 89%]
tests/test_compaction_http.py::test_reset_antes_do_primeiro_delta_sem_reenvio PASSED [ 89%]
tests/test_compaction_http.py::test_cancelamento_na_fila_sem_geracao PASSED [ 90%]
tests/test_compaction_http.py::test_cancelamento_real_antes_do_primeiro_delta PASSED [ 90%]
tests/test_compaction_http.py::test_cancelamento_durante_envio PASSED    [ 90%]
tests/test_compaction_http.py::test_cancelamento_durante_buffer_libera_sessao PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-chat] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-anthropic] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-chat] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_diagnostico_sem_stdout_e_sem_conteudo PASSED [ 91%]
tests/test_compaction_http.py::test_perfil_v2_sintetico_preparo_aplicacao_e_fallback PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-http-chat] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-http-responses] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-http-anthropic] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-sse-after-ping-chat] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-sse-after-ping-responses] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-sse-after-ping-anthropic] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[enum-http-chat] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[enum-http-responses] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[enum-http-anthropic] PASSED [ 96%]
tests/test_compaction_http.py::test_summary_numbers[enum-sse-after-ping-chat] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[enum-sse-after-ping-responses] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[enum-sse-after-ping-anthropic] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-http-chat] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-http-responses] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-http-anthropic] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-sse-after-ping-chat] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-sse-after-ping-responses] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[underflow-sse-after-ping-anthropic] PASSED [ 97%]
tests/test_compaction_http.py::test_summary_numbers[exact-http-chat] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exact-http-responses] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exact-http-anthropic] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exact-sse-after-ping-chat] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exact-sse-after-ping-responses] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exact-sse-after-ping-anthropic] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exponent-http-chat] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exponent-http-responses] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exponent-http-anthropic] PASSED [ 98%]
tests/test_compaction_http.py::test_summary_numbers[exponent-sse-after-ping-chat] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[exponent-sse-after-ping-responses] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[exponent-sse-after-ping-anthropic] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-http-chat] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-http-responses] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-http-anthropic] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-sse-after-ping-chat] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-sse-after-ping-responses] PASSED [ 99%]
tests/test_compaction_http.py::test_summary_numbers[integer-sse-after-ping-anthropic] PASSED [100%]

============================ 894 passed in 10.42s =============================
exit = 0
2026-12-27T07:47:37.168626+00:00
```
