# Compactação P0 — saídas de validação no Windows

Captura de `stdout` e `stderr` combinados, com código de saída e início em UTC. Caminhos locais substituídos por marcadores. Cada comando usou uma cópia nova de `git archive` da base abaixo, estado temporário próprio, Python da `.venv` do workspace e Node 24 local no PATH.

## Escopo

A reprodução usa **apenas** a base e `tests/test_compaction_urgente.py` do apêndice A (`PYTEST_ADDOPTS=--tb=short --show-capture=no` para omitir dados locais). As outras execuções sobrepõem os 17 arquivos relacionados abaixo. Os hashes SHA-256 são dos bytes efetivamente copiados da árvore isolada da compactação, sem as alterações locais de instância externa. Os oito casos a mais no núcleo são dois de isolamento e seis do assistente.

Os testes HTTP exercitam o Gateway por ASGI com provedor simulado. O teste de perfil escolhe o alias e reinsere o resumo no próprio teste. Ele não executa o Desktop 2.6.6 nem comprova seleção, consumo SSE, preparação em segundo plano ou aplicação pelo cliente. A verificação no Desktop, não localizado, segue [este roteiro](../../COMPACTION.md#conferência-em-perfil-descartável). O incidente das 14h28 não foi reproduzido.

O [patch cumulativo](COMPACTACAO-P0.patch) reúne os 17 arquivos da revisão, este relatório e a sonda de inicialização. Para inspecionar sem editar a árvore atual, use `git apply --stat docs/COMPACTACAO-P0.patch`. Para validar a aplicação use `git apply --check` com o caminho absoluto do patch em uma cópia limpa de `9be6e35cb6d830ea5475b9c4d58105113eb34324`, não sobre a correção já aplicada.

## Prova adicional dos três inicializadores

A suíte abaixo simulou o ramo portátil. Na revisão seguinte, [a sonda separada](../../../tests/probe_compaction_startup.py) compilou e executou um **EXE de teste** no Windows. Ela usa `scripts/muse_facil.py` e `scripts/start_gateway.cmd` originais, `server.py` copiado sem edição como `gateway_under_test.py` e um adaptador só na cópia temporária. O adaptador substitui o pool e `uvicorn.run`, executando o `lifespan` e o handler `oa_chat` reais sem servir requisições de rede. São testados os workers, não a janela gráfica, a instalação de uma tarefa ou o binário distribuído.

Cada processo recebe `MUSE_STATE_DIR` próprio e porta 0. O worker Python e o portátil rodam com stdout descartado; o Agendador usa o redirecionamento do próprio `.cmd`. A sonda confere o HTTP 502, o `turn_id` nos eventos de início e fim do journal, a rotação do arquivo de métricas acima de 5 MiB, a ausência dos marcadores privados e o motivo da falha. A saída mostra os campos selecionados do JSONL de cada processo. O hash do EXE identifica esta compilação descartável.

Comandos exercitados pela sonda:

```text
python -I -X utf8 scripts/muse_facil.py --muse-worker --host 127.0.0.1 --port 0
dist\MuseGateway\MuseGateway.exe --muse-worker --host 127.0.0.1 --port 0
cmd.exe /d /c scripts\start_gateway.cmd
```

Reprodução na raiz com dependências de desenvolvimento e PyInstaller 6.22.3 disponíveis no Python da `.venv` (nesta execução, PyInstaller foi instalado em alvo temporário via `--target` e disponibilizado por `PYTHONPATH`):

```text
$ .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
MuseGateway.exe SHA256 0b5b7e73b3805eb6f9a7c45191d0207cdb7de859903acd51549b3a4d5ff61030
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340293.1442962, "turn_id": "a97854956dcb4268", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340296.1057193, "turn_id": "78ef10be0bab4c59", "dur_ms": 0, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798340297.6766102, "turn_id": "321e441d7d6b4cfb", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
```

## Identificação

```text
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
$ python --version
Python 3.11.18
$ node --version
v24.24.0

b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
c25564852c20f27d908a3c5f5fbc44a00f19964e9a2e2cd200902f33750fdbf8  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
a3c4cbc7b4dd1201b24170176a3cb1e61a512d2f597d1b72f58871079908ca40  muse/responses_bridge.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
9fa2b5bd4b0ae2effda68b9b8c816553245bf79c87a0f00987d80845c5144f33  scripts/muse_facil.py
470706d36d9b963eecbe6f6fc5c1f65450cbc3f163d4acd4f05633854595a748  server.py
719169b315e0057bc4de0e83f767bb99bcd1b3bcf1480f7a571f7a24a0d15df2  tests/test_compaction_http.py
efa373a51137403b885c66ca02e87310eecdabef772bacb6da11b8c9a5aedb12  tests/test_compaction_isolation.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
b22a874a74e2d98382c3e635d133414ff35df1669cf576f7e6dc6b2e64ab6c13  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
```

## Reprodução na base

```text
2026-12-26T16:51:38.463920+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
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
E    +  where False = any(<generator object test_c04_erro_nao_vira_resumo.<locals>.<genexpr> at 0x0000027C0B77A6C0>)
=========================== short test summary info ===========================
FAILED tests/test_compaction_urgente.py::test_c01_config_v2_publica_e_seleciona_alias
FAILED tests/test_compaction_urgente.py::test_c03_sem_segundo_formato_no_alias
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[False-False]
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[True-True]
4 failed, 75 passed in 5.26s
exit = 1
```

## Núcleo corrigido

```text
2026-12-27T02:57:32.119553+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
........................................................................ [ 82%]
...............                                                        [100%]
87 passed, 2 subtests passed in 5.19s
exit = 0
```

## Categorias de erros estruturados

São 636 observações de `pytest -rP`: 106 cenários × três protocolos × dois modos, incluídos nos 868 testes HTTP e nos 2.887 da suíte completa.

Na base limpa com o patch anterior (SHA-256 `e08a7b03e46ca3cc52921ba7c897cf502d65abdc8cf62dd1e57678b02a338e5c`), substituímos apenas `tests/test_compaction_http.py`. Resultado de `python -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py --tb=line --maxfail=0`: `72 failed, 796 passed in 10.81s`. Falharam os 72 casos de parada em `error.status` ou `payload.error.status` sem código explícito. Os seis controles de cota passaram antes e depois.

Em `done_nested_*`, após texto parcial, `delta.message_done` indica `payload.status="completed"` junto de um objeto `error` na raiz ou no payload. São 2 locais × 3 estados (`interrupted`, `cancelled`, `canceled`) × 2 transportes (sem status HTTP ou com `status_code=503`) × 3 APIs × 2 modos. O teste confere o motivo na resposta, nas métricas e no journal, HTTP 502 ou 503 antes de ping, erro SSE depois de ping, uma geração, nenhuma publicação parcial, nenhum sucesso e nenhuma chamada de armazenamento. O controle `done_nested_payload_interrupted_quota` adiciona `code="insufficient_quota"` na raiz: a causa explícita prevalece com HTTP 503.

Em `task_stop_payload_*` e `task_stop_root_*`, o adaptador envia um parcial, um `task.status` com apenas `code` ou `kind` na raiz ou no payload, sem estado, HTTP ou objeto de erro, e prevê `completed` depois. São 2 locais × 2 campos × 3 valores × 3 APIs × 2 modos. O teste exige 502 ou erro SSE após ping, uma única tentativa, nenhum conteúdo parcial, terminal de sucesso ou armazenamento, e comparação da causa na resposta, nas métricas e no journal. `interrupted` produz `outcome=failure`; `cancelled` e `canceled` produzem `reason=cancelled` e `outcome=cancelled`. Todos têm `ok=false` e `terminal=incomplete`.

Após um parcial, `task_payload_code` envia `{"type":"event","event":"task.status","payload":{"code":"insufficient_quota"}}` antes do `completed` previsto pelo adaptador. O teste exige 402 ou erro SSE após ping, `insufficient_quota` no protocolo, métricas e journal, uma única geração e nenhum parcial, terminal de sucesso ou armazenamento. Os controles de `test_summary_schema` usam um código de progresso isolado, uma menção a cota apenas em `message` e `error=None`; o resumo válido deve chegar intacto.

Em `done_failed_*` e `done_error_*` o adaptador envia texto parcial seguido do terminal com falha genérica na raiz, sem status HTTP. A parada específica determina o motivo na resposta, no journal e nas métricas. Interrupção resulta em `reason=interrupted`, `outcome=failure`; as duas grafias de cancelamento resultam em `reason=cancelled`, `outcome=cancelled`. O controle `done_failed_quota` adiciona `code=insufficient_quota`, que prevalece. Todos exigem `ok=false`, `terminal=incomplete`, uma única geração, sem publicação do parcial, conclusão bem-sucedida ou armazenamento.

Nos casos `done_outer_*`, depois do parcial, o mesmo `delta.message_done` informa a parada na raiz e `payload.status="completed"`, sem status HTTP. A resposta é 502 ou erro SSE depois de ping, com `terminal=incomplete`, `ok=false`, nenhum conteúdo parcial, sucesso ou armazenamento. Tanto o journal como as métricas distinguem `cancelled` de `interrupted`. O controle `done_outer_quota` adiciona `payload.code="insufficient_quota"` e mantém essa causa.

O adaptador envia texto parcial e `delta.message_done` ou `task.status` com estado no payload, status HTTP inteiro no payload ou textual na raiz e prevê `completed` depois. O tipo de erro segue o HTTP, mas sua causa padrão não substitui `cancelled` ou `interrupted`. `done_interrupted_503` envia `{"status":"interrupted","status_code":503}`; `done_interrupted_quota` acrescenta `code="insufficient_quota"`, que prevalece. Após ping, Responses exige `response.failed`, `status="failed"`, lista de saída vazia e nenhum texto. As duas varreduras exercitam os 200 status de 400 a 599 em dois campos, como número e texto, com os três estados e os dois eventos (4.800 combinações).

O adaptador envia um parcial, depois `task.status` com o único campo `status` no payload, e prevê `completed` na sequência. A causa sem código adicional era perdida como `provider_error`. Nos 18 casos corrigidos, o teste exige falha HTTP 502 ou erro SSE após ping, nenhum conteúdo parcial nem sucesso, nenhuma chamada a `remember_response` e apenas uma geração. Nas métricas e no journal, ambas as grafias de cancelamento têm `reason=cancelled` e `outcome=cancelled`; interrupção tem `reason=interrupted` e `outcome=failure`. Todos têm `terminal=incomplete`.

O provedor falso emite texto parcial antes de `task.status` com `status="failed"` sem `error` e prevê `completed` depois. `task_failed` inclui `status_code=402` e `code="insufficient_quota"`; `task_failed_only` não inclui categoria. Nenhum dos dois pode publicar ou armazenar o parcial. Com ping, o HTTP 200 já enviado é seguido de erro SSE, sem sucesso.

`test_summary_numbers` injeta o literal numérico no corpo HTTP bruto, para não arredondar no próprio cliente de teste. Verifica `const` nos dois sentidos entre 1 e 1.0000000000000001, `enum` com 0.1 e 0.10000000000000001, e 0 contra 1e-400. As diferenças produzem `invalid_summary_format`. Os controles equivalentes usam 10000000000000001e-16, 1e-1 e 1.0. Também se verifica o número sem aspas no prompt e a entrega literal quando válida.

`task_payload_error`, `task_root_error` e `presentation_error` colocam o erro entre o marcador parcial e o `completed` previsto no adaptador. Os 18 casos exigem cota, tentativa única, nenhum armazenamento nem parcial. `test_summary_schema` injeta dois eventos comuns de progresso, sem erro e com `error=None`. Testa saída exata, chave extra, tipo incorreto, campo ausente, prosa, dois documentos, chave duplicada e texto simples em Chat, Responses e Messages, com HTTP e SSE depois de ping. O texto válido é idêntico; violações devem produzir `invalid_summary_format`, sem resgate JSON. A matriz de esquema está na saída `-vv` da seção seguinte.

O núcleo mantém seus 87 itens. O teste de isolamento com formato JSON e ferramentas foi renomeado para `test_json_sem_tools_nem_resgate_e_vazio_nao_gera_nudge`; o caso Responses que exige `json_object` agora fornece e compara um objeto JSON válido em vez de aceitar prosa.

`quota_explicit_503` envia `{"type":"error","status_code":503,"code":"insufficient_quota"}`. `quota_exception_503` usa o alias `quota_exceeded` na exceção com `kind=rate_limit_error`. Ambos mantêm o HTTP 503, o tipo `overloaded_error` e a causa `insufficient_quota`. O controle `unknown_explicit_503` usa um código privado e cita cota apenas na mensagem: a causa padrão `service_unavailable` prevalece.

`test_explicit_http_error_range` percorre cada valor de 400 a 599 como inteiro e texto em `status` e `status_code`, tanto para eventos como para exceções (1.600 verificações conjuntas de status, causa e código de Responses). Na matriz de 636 casos, o teste compara ainda `x-request-id` da resposta ao `request_id` de início, fim e métrica, inclusive quando o erro ocorre depois do ping SSE. O teste de cancelamento durante o buffer usa um ID sintético no escopo e verifica a mesma associação ao fechar o gerador.

`quota_explicit_502` reproduz o 429 indevido: agora mantém 502 com `api_error` e motivo `insufficient_quota`. `nested_422` usa `status_code` textual aninhado e `exception_599` exercita a exceção direta sem categoria conhecida. Em `invalid_status`, o 200 do evento de erro não pode transformar falha em sucesso.

Os seis testes `test_request_id_correlates_compaction` abaixo fazem dois pedidos cada (sucesso e falha), com o mesmo `x-request-id` falso. Conferem valores gerados distintos nas respostas, igualdade com `request_id` no início e no fim do journal e na métrica JSONL, vínculo pelo `turn_id` e ausência do valor enviado pelo cliente. A sonda de inicialização chama o handler diretamente, sem o middleware HTTP; a prova de correlação é feita via ASGI.

Sem status numérico, `quota_same_object` envia `{"type":"rate_limit_error","code":"insufficient_quota"}` e `quota_without_status` separa esses campos em níveis distintos. Ambos exigem HTTP 429 com causa `insufficient_quota`. `quota_alone` e `quota_explicit_402` exigem 402. Antes desta correção, a matriz de 114 casos retornou `10 failed, 104 passed` (HTTP 402 em vez de 429 nas três APIs e `billing_error` em vez de `rate_limit_error` em Chat e Anthropic após ping, nas duas variantes).

Antes do ajuste de precedência, a primeira matriz de 84 casos retornou `18 failed, 66 passed`: `quota_payload`, `quota_root` e `quota_siblings` perderam a cota em todas as combinações. Esses casos colocam a categoria genérica e o código específico em níveis distintos, inclusive em dois objetos `error` no mesmo evento. `quota_nested` inverte a posição. `limit_only` menciona `insufficient_quota` somente em texto e deve continuar `rate_limit_exceeded`. A matriz final também cobre código numérico 402 sob HTTP 429 e a classificação sem status explícito. Em Anthropic, o teste confere a causa sanitizada em `error.message` além de `error.type`.

Colunas: protocolo, modo, origem simulada, status HTTP observado, `error.type`, `error.code`, motivo nas métricas, motivo no journal, desfecho, terminal e chamadas de armazenamento. `-` significa que o protocolo não usa o campo. O HTTP 200 em SSE é o stream aberto pelo ping; o teste exige terminal de erro, sem conteúdo parcial, final de sucesso ou resposta armazenada. Verifica ainda uma única geração, ausência dos marcadores privados e `ok=false` nos dois registros. O 429 distingue limite do provedor, cota explícita e saturação local do pool.

```text
2026-12-27T02:57:31.185494+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py::test_structured_error_category -rP --tb=short
chat HTTP exception 401 authentication_error authentication_error authentication_error authentication_error failure incomplete 0
responses HTTP exception 401 authentication_error authentication_error authentication_error authentication_error failure incomplete 0
anthropic HTTP exception 401 authentication_error - authentication_error authentication_error failure incomplete 0
chat SSE exception 200 authentication_error authentication_error authentication_error authentication_error failure incomplete 0
responses SSE exception 200 - authentication_error authentication_error authentication_error failure incomplete 0
anthropic SSE exception 200 authentication_error - authentication_error authentication_error failure incomplete 0
chat HTTP error 403 permission_error permission_error permission_error permission_error failure incomplete 0
responses HTTP error 403 permission_error permission_error permission_error permission_error failure incomplete 0
anthropic HTTP error 403 permission_error - permission_error permission_error failure incomplete 0
chat SSE error 200 permission_error permission_error permission_error permission_error failure incomplete 0
responses SSE error 200 - permission_error permission_error permission_error failure incomplete 0
anthropic SSE error 200 permission_error - permission_error permission_error failure incomplete 0
chat HTTP delta.error 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses HTTP delta.error 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic HTTP delta.error 429 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat SSE delta.error 200 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses SSE delta.error 200 - rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic SSE delta.error 200 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat HTTP quota 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_payload 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_payload 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_payload 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_payload 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_payload 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_payload 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_root 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_root 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_root 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_root 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_root 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_root 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_nested 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_nested 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_nested 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_nested 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_nested 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_nested 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_siblings 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_siblings 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_siblings 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_siblings 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_siblings 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_siblings 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_numeric 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_numeric 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_numeric 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_numeric 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_numeric 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_numeric 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP numeric_without_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP numeric_without_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP numeric_without_status 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE numeric_without_status 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE numeric_without_status 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE numeric_without_status 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_without_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_without_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_without_status 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_without_status 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_without_status 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_without_status 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_same_object 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_same_object 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_same_object 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_same_object 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_same_object 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_same_object 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_alone 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_alone 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_alone 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_alone 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_alone 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_alone 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP bare_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP bare_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP bare_code 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE bare_code 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE bare_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE bare_code 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_payload_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_payload_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_payload_error 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_payload_error 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_payload_error 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_payload_error 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_payload_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_payload_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_payload_code 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_payload_code 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_payload_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_payload_code 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_root_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_root_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_root_code 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_root_code 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_root_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_root_code 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_payload_kind 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses HTTP task_payload_kind 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic HTTP task_payload_kind 429 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat SSE task_payload_kind 200 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses SSE task_payload_kind 200 - rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic SSE task_payload_kind 200 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat HTTP task_running_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_running_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_running_code 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_running_code 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_running_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_running_code 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_stop_payload_code_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_stop_payload_code_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_stop_payload_code_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE task_stop_payload_code_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_stop_payload_code_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_stop_payload_code_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_stop_payload_code_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_payload_code_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_payload_code_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_payload_code_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_payload_code_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_payload_code_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_payload_code_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_payload_code_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_payload_code_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_payload_code_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_payload_code_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_payload_code_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_payload_kind_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_stop_payload_kind_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_stop_payload_kind_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE task_stop_payload_kind_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_stop_payload_kind_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_stop_payload_kind_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_stop_payload_kind_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_payload_kind_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_payload_kind_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_payload_kind_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_payload_kind_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_payload_kind_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_payload_kind_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_payload_kind_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_payload_kind_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_payload_kind_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_payload_kind_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_payload_kind_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_root_code_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_stop_root_code_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_stop_root_code_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE task_stop_root_code_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_stop_root_code_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_stop_root_code_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_stop_root_code_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_root_code_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_root_code_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_root_code_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_root_code_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_root_code_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_root_code_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_root_code_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_root_code_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_root_code_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_root_code_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_root_code_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_root_kind_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_stop_root_kind_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_stop_root_kind_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE task_stop_root_kind_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_stop_root_kind_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_stop_root_kind_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_stop_root_kind_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_root_kind_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_root_kind_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_root_kind_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_root_kind_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_root_kind_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_root_kind_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_root_kind_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_root_kind_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_root_kind_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_root_kind_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_root_kind_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_stop_http 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_stop_http 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_stop_http 503 overloaded_error - interrupted interrupted failure incomplete 0
chat SSE task_stop_http 200 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_stop_http 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_stop_http 200 overloaded_error - interrupted interrupted failure incomplete 0
chat HTTP task_stop_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_stop_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_stop_quota 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_stop_quota 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_stop_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_stop_quota 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_stop_nested 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_stop_nested 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_stop_nested 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_stop_nested 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_stop_nested 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_stop_nested 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_stop_code 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_stop_code 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_stop_code 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_stop_code 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_stop_code 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_stop_code 200 api_error - interrupted interrupted failure incomplete 0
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
chat HTTP task_root_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_root_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_root_error 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_root_error 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_root_error 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_root_error 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_failed 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_failed 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_failed 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_failed 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_failed 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_failed 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP task_failed_only 502 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP task_failed_only 502 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP task_failed_only 502 api_error - provider_error provider_error failure incomplete 0
chat SSE task_failed_only 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE task_failed_only 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE task_failed_only 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP task_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE task_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_cancelled_499 499 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_cancelled_499 499 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_cancelled_499 499 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_cancelled_499 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_cancelled_499 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_cancelled_499 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_canceled_502 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_canceled_502 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_canceled_502 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_canceled_502 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_canceled_502 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_canceled_502 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_interrupted_409 409 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_interrupted_409 409 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_interrupted_409 409 api_error - interrupted interrupted failure incomplete 0
chat SSE task_interrupted_409 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_interrupted_409 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_interrupted_409 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP task_cancelled_500 500 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_cancelled_500 500 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_cancelled_500 500 api_error - cancelled cancelled cancelled incomplete 0
chat SSE task_cancelled_500 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_cancelled_500 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_cancelled_500 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP task_canceled_503 503 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP task_canceled_503 503 overloaded_error - cancelled cancelled cancelled incomplete 0
chat SSE task_canceled_503 200 overloaded_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE task_canceled_503 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE task_canceled_503 200 overloaded_error - cancelled cancelled cancelled incomplete 0
chat HTTP task_interrupted_429 429 rate_limit_error interrupted interrupted interrupted failure incomplete 0
responses HTTP task_interrupted_429 429 rate_limit_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP task_interrupted_429 429 rate_limit_error - interrupted interrupted failure incomplete 0
chat SSE task_interrupted_429 200 rate_limit_error interrupted interrupted interrupted failure incomplete 0
responses SSE task_interrupted_429 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE task_interrupted_429 200 rate_limit_error - interrupted interrupted failure incomplete 0
chat HTTP task_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP task_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP task_interrupted_quota 503 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE task_interrupted_quota 200 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE task_interrupted_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE task_interrupted_quota 200 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP done_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_interrupted_503 503 overloaded_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_interrupted_503 503 overloaded_error - interrupted interrupted failure incomplete 0
chat SSE done_interrupted_503 200 overloaded_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_interrupted_503 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_interrupted_503 200 overloaded_error - interrupted interrupted failure incomplete 0
chat HTTP done_cancelled_499 499 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_cancelled_499 499 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_cancelled_499 499 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_cancelled_499 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_cancelled_499 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_cancelled_499 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_canceled_500 500 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_canceled_500 500 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_canceled_500 500 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_canceled_500 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_canceled_500 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_canceled_500 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_interrupted_409 409 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_interrupted_409 409 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_interrupted_409 409 api_error - interrupted interrupted failure incomplete 0
chat SSE done_interrupted_409 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_interrupted_409 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_interrupted_409 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_cancelled_429 429 rate_limit_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_cancelled_429 429 rate_limit_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_cancelled_429 429 rate_limit_error - cancelled cancelled cancelled incomplete 0
chat SSE done_cancelled_429 200 rate_limit_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_cancelled_429 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_cancelled_429 200 rate_limit_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP done_interrupted_quota 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP done_interrupted_quota 503 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE done_interrupted_quota 200 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE done_interrupted_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE done_interrupted_quota 200 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP done_outer_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_outer_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_outer_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_outer_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_outer_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_outer_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_outer_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_outer_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_outer_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_outer_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_outer_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_outer_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_outer_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_outer_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_outer_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_outer_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_outer_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_outer_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_outer_failed 502 api_error failed failed failed failure incomplete 0
responses HTTP done_outer_failed 502 api_error failed failed failed failure incomplete 0
anthropic HTTP done_outer_failed 502 api_error - failed failed failure incomplete 0
chat SSE done_outer_failed 200 api_error failed failed failed failure incomplete 0
responses SSE done_outer_failed 200 - failed failed failed failure incomplete 0
anthropic SSE done_outer_failed 200 api_error - failed failed failure incomplete 0
chat HTTP done_outer_error 502 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP done_outer_error 502 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP done_outer_error 502 api_error - provider_error provider_error failure incomplete 0
chat SSE done_outer_error 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE done_outer_error 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE done_outer_error 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP done_outer_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP done_outer_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP done_outer_quota 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE done_outer_quota 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE done_outer_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE done_outer_quota 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP done_failed_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_failed_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_failed_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_failed_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_failed_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_failed_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_failed_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_failed_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_failed_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_failed_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_failed_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_failed_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_failed_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_failed_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_failed_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_failed_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_failed_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_failed_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_error_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
responses HTTP done_error_interrupted 502 api_error interrupted interrupted interrupted failure incomplete 0
anthropic HTTP done_error_interrupted 502 api_error - interrupted interrupted failure incomplete 0
chat SSE done_error_interrupted 200 api_error interrupted interrupted interrupted failure incomplete 0
responses SSE done_error_interrupted 200 - interrupted interrupted interrupted failure incomplete 0
anthropic SSE done_error_interrupted 200 api_error - interrupted interrupted failure incomplete 0
chat HTTP done_error_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_error_cancelled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_error_cancelled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_error_cancelled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_error_cancelled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_error_cancelled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_error_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
responses HTTP done_error_canceled 502 api_error cancelled cancelled cancelled cancelled incomplete 0
anthropic HTTP done_error_canceled 502 api_error - cancelled cancelled cancelled incomplete 0
chat SSE done_error_canceled 200 api_error cancelled cancelled cancelled cancelled incomplete 0
responses SSE done_error_canceled 200 - cancelled cancelled cancelled cancelled incomplete 0
anthropic SSE done_error_canceled 200 api_error - cancelled cancelled cancelled incomplete 0
chat HTTP done_failed_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP done_failed_quota 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP done_failed_quota 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE done_failed_quota 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE done_failed_quota 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE done_failed_quota 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP presentation_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP presentation_error 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP presentation_error 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE presentation_error 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE presentation_error 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE presentation_error 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP bare_kind 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP bare_kind 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP bare_kind 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE bare_kind 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE bare_kind 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE bare_kind 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP bare_payload 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses HTTP bare_payload 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic HTTP bare_payload 429 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat SSE bare_payload 200 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses SSE bare_payload 200 - rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic SSE bare_payload 200 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat HTTP terminal_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP terminal_code 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP terminal_code 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE terminal_code 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE terminal_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE terminal_code 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_explicit_402 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_explicit_402 402 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_explicit_402 402 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_explicit_402 200 billing_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_explicit_402 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_explicit_402 200 billing_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_explicit_502 502 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_explicit_502 502 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_explicit_502 502 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_explicit_502 200 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_explicit_502 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_explicit_502 200 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_explicit_503 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_explicit_503 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_explicit_503 503 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_explicit_503 200 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_explicit_503 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_explicit_503 200 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP quota_exception_503 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP quota_exception_503 503 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP quota_exception_503 503 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE quota_exception_503 200 overloaded_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE quota_exception_503 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE quota_exception_503 200 overloaded_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP limit_explicit_500 500 api_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses HTTP limit_explicit_500 500 api_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic HTTP limit_explicit_500 500 api_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat SSE limit_explicit_500 200 api_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses SSE limit_explicit_500 200 - rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic SSE limit_explicit_500 200 api_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat HTTP timeout_explicit_503 503 overloaded_error timeout timeout timeout failure incomplete 0
responses HTTP timeout_explicit_503 503 overloaded_error timeout timeout timeout failure incomplete 0
anthropic HTTP timeout_explicit_503 503 overloaded_error - timeout timeout failure incomplete 0
chat SSE timeout_explicit_503 200 overloaded_error timeout timeout timeout failure incomplete 0
responses SSE timeout_explicit_503 200 - timeout timeout timeout failure incomplete 0
anthropic SSE timeout_explicit_503 200 overloaded_error - timeout timeout failure incomplete 0
chat HTTP unknown_explicit_503 503 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
responses HTTP unknown_explicit_503 503 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
anthropic HTTP unknown_explicit_503 503 overloaded_error - service_unavailable service_unavailable failure incomplete 0
chat SSE unknown_explicit_503 200 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
responses SSE unknown_explicit_503 200 - service_unavailable service_unavailable service_unavailable failure incomplete 0
anthropic SSE unknown_explicit_503 200 overloaded_error - service_unavailable service_unavailable failure incomplete 0
chat HTTP bare_502 502 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP bare_502 502 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP bare_502 502 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE bare_502 200 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE bare_502 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE bare_502 200 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP terminal_409 409 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP terminal_409 409 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP terminal_409 409 api_error - provider_error provider_error failure incomplete 0
chat SSE terminal_409 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE terminal_409 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE terminal_409 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP exception_status_code 507 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP exception_status_code 507 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP exception_status_code 507 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE exception_status_code 200 api_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE exception_status_code 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE exception_status_code 200 api_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP nested_422 422 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP nested_422 422 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP nested_422 422 api_error - provider_error provider_error failure incomplete 0
chat SSE nested_422 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE nested_422 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE nested_422 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP exception_599 599 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP exception_599 599 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP exception_599 599 api_error - provider_error provider_error failure incomplete 0
chat SSE exception_599 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE exception_599 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE exception_599 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP invalid_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses HTTP invalid_status 429 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic HTTP invalid_status 429 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat SSE invalid_status 200 rate_limit_error insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
responses SSE invalid_status 200 - insufficient_quota insufficient_quota insufficient_quota failure incomplete 0
anthropic SSE invalid_status 200 rate_limit_error - insufficient_quota insufficient_quota failure incomplete 0
chat HTTP limit_only 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses HTTP limit_only 429 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic HTTP limit_only 429 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat SSE limit_only 200 rate_limit_error rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
responses SSE limit_only 200 - rate_limit_exceeded rate_limit_exceeded rate_limit_exceeded failure incomplete 0
anthropic SSE limit_only 200 rate_limit_error - rate_limit_exceeded rate_limit_exceeded failure incomplete 0
chat HTTP pool 429 rate_limit_error pool_busy pool_busy pool_busy failure incomplete 0
responses HTTP pool 429 rate_limit_error pool_busy pool_busy pool_busy failure incomplete 0
anthropic HTTP pool 429 rate_limit_error - pool_busy pool_busy failure incomplete 0
chat SSE pool 200 rate_limit_error pool_busy pool_busy pool_busy failure incomplete 0
responses SSE pool 200 - pool_busy pool_busy pool_busy failure incomplete 0
anthropic SSE pool 200 rate_limit_error - pool_busy pool_busy failure incomplete 0
chat HTTP unknown 502 api_error provider_error provider_error provider_error failure incomplete 0
responses HTTP unknown 502 api_error provider_error provider_error provider_error failure incomplete 0
anthropic HTTP unknown 502 api_error - provider_error provider_error failure incomplete 0
chat SSE unknown 200 api_error provider_error provider_error provider_error failure incomplete 0
responses SSE unknown 200 - provider_error provider_error provider_error failure incomplete 0
anthropic SSE unknown 200 api_error - provider_error provider_error failure incomplete 0
chat HTTP delta.message_done 503 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
responses HTTP delta.message_done 503 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
anthropic HTTP delta.message_done 503 overloaded_error - service_unavailable service_unavailable failure incomplete 0
chat SSE delta.message_done 200 overloaded_error service_unavailable service_unavailable service_unavailable failure incomplete 0
responses SSE delta.message_done 200 - service_unavailable service_unavailable service_unavailable failure incomplete 0
anthropic SSE delta.message_done 200 overloaded_error - service_unavailable service_unavailable failure incomplete 0
chat HTTP kind 504 timeout_error timeout timeout timeout failure incomplete 0
responses HTTP kind 504 timeout_error timeout timeout timeout failure incomplete 0
anthropic HTTP kind 504 timeout_error - timeout timeout failure incomplete 0
chat SSE kind 200 timeout_error timeout timeout timeout failure incomplete 0
responses SSE kind 200 - timeout timeout timeout failure incomplete 0
anthropic SSE kind 200 timeout_error - timeout timeout failure incomplete 0
chat HTTP type 529 overloaded_error overloaded_error overloaded_error overloaded_error failure incomplete 0
responses HTTP type 529 overloaded_error overloaded_error overloaded_error overloaded_error failure incomplete 0
anthropic HTTP type 529 overloaded_error - overloaded_error overloaded_error failure incomplete 0
chat SSE type 200 overloaded_error overloaded_error overloaded_error overloaded_error failure incomplete 0
responses SSE type 200 - overloaded_error overloaded_error overloaded_error failure incomplete 0
anthropic SSE type 200 overloaded_error - overloaded_error overloaded_error failure incomplete 0
636 passed in 7.66s
exit = 0
```

## Três APIs, streaming e cancelamento

```text
2026-12-27T02:57:25.191256+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -rs
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <lab>
plugins: anyio-4.16.0
collecting ... collected 868 items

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
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-chat] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-sem-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-responses] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[status-ausente-com-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-responses] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-sem-sse-anthropic] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-chat] PASSED [  3%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[cancelado-com-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-sem-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-stream-truncated-com-sse-anthropic] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-sem-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[truncado-message-done-interrupted-com-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-responses] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-sem-sse-anthropic] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-chat] PASSED [  5%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_invalido_e_erro_terminal[sem-message-done-com-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-sem-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-responses] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[espaco-interno-nao-e-frase-exata-com-sse-anthropic] PASSED [  6%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-sem-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[citacao-com-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-sem-sse-anthropic] PASSED [  7%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[52-legitimos-com-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-sem-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-chat] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-responses] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[valido-curto-com-sse-anthropic] PASSED [  8%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-sem-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_alias_resumo_valido_e_entregue_exato[unicode-dividido-com-sse-anthropic] PASSED [  9%]
tests/test_compaction_http.py::test_falha_depois_do_ping[chat] PASSED    [  9%]
tests/test_compaction_http.py::test_falha_depois_do_ping[responses] PASSED [  9%]
tests/test_compaction_http.py::test_falha_depois_do_ping[anthropic] PASSED [ 10%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[401] PASSED [ 10%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[429] PASSED [ 10%]
tests/test_compaction_http.py::test_erro_estruturado_antes_de_conteudo[503] PASSED [ 10%]
tests/test_compaction_http.py::test_summary_ignores_non_error_metadata_and_quoted_codes PASSED [ 10%]
tests/test_compaction_http.py::test_explicit_http_error_range[status] PASSED [ 10%]
tests/test_compaction_http.py::test_explicit_http_error_range[status_code] PASSED [ 10%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-responses] PASSED [ 10%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-http-anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-chat] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[exception-401-authentication_error-authentication_error-sse-after-ping-anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-chat] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-http-anthropic] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-chat] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_structured_error_category[error-403-permission_error-permission_error-sse-after-ping-anthropic] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[delta.error-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 13%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_payload-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_root-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_nested-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 15%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_siblings-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[quota_numeric-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 16%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[numeric_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 17%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_without_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_structured_error_category[quota_same_object-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[quota_alone-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[bare_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_error-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_root_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_payload_kind-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_running_code-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-chat] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 24%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_code_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 25%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-responses] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_payload_kind_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 27%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-responses] PASSED [ 28%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_code_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 31%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_root_kind_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-http-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_http-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_quota-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-http-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 33%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[task_stop_nested-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-http-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_stop_code-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 34%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-http-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_plain-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 36%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-responses] PASSED [ 37%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_root_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-http-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_plain-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 39%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 40%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_cancelled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-http-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_plain-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[done_nested_payload_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 43%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_root_error-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-chat] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-http-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_failed_only-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 45%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-chat] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-http-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_499-499-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-chat] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-responses] PASSED [ 48%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-http-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_502-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-http-anthropic] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_409-409-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-http-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_cancelled_500-500-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-http-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_canceled_503-503-overloaded_error-cancelled-sse-after-ping-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-http-anthropic] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-chat] PASSED [ 51%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_429-429-rate_limit_error-interrupted-sse-after-ping-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[task_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-chat] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 54%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_503-503-overloaded_error-interrupted-sse-after-ping-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-chat] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_499-499-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-http-anthropic] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-responses] PASSED [ 56%]
tests/test_compaction_http.py::test_structured_error_category[done_canceled_500-500-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-http-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_409-409-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-http-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_cancelled_429-429-rate_limit_error-cancelled-sse-after-ping-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_structured_error_category[done_interrupted_quota-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-chat] PASSED [ 59%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-http-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-responses] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_failed-502-api_error-failed-sse-after-ping-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-http-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_error-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 62%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_outer_quota-402-billing_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-http-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-responses] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_interrupted-502-api_error-interrupted-sse-after-ping-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-http-anthropic] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_cancelled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-chat] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 64%]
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
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-http-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-http-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-responses] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_error_canceled-502-api_error-cancelled-sse-after-ping-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-responses] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-http-anthropic] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-sse-after-ping-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_structured_error_category[done_failed_quota-402-billing_error-insufficient_quota-sse-after-ping-responses] PASSED [ 67%]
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
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_502-502-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_explicit_503-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-http-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[quota_exception_503-503-overloaded_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-http-anthropic] PASSED [ 73%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[limit_explicit_500-500-api_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-http-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-responses] PASSED [ 74%]
tests/test_compaction_http.py::test_structured_error_category[timeout_explicit_503-503-overloaded_error-timeout-sse-after-ping-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[unknown_explicit_503-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-chat] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-http-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[bare_502-502-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-http-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-responses] PASSED [ 76%]
tests/test_compaction_http.py::test_structured_error_category[terminal_409-409-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-http-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[exception_status_code-507-api_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-http-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-responses] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[nested_422-422-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-responses] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-http-anthropic] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[exception_599-599-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-http-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[invalid_status-429-rate_limit_error-insufficient_quota-sse-after-ping-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-chat] PASSED [ 79%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-http-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[limit_only-429-rate_limit_error-rate_limit_exceeded-sse-after-ping-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-http-anthropic] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[pool-429-rate_limit_error-pool_busy-sse-after-ping-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-chat] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-http-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-chat] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-responses] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[unknown-502-api_error-provider_error-sse-after-ping-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-http-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[delta.message_done-503-overloaded_error-service_unavailable-sse-after-ping-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-http-anthropic] PASSED [ 82%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[kind-504-timeout_error-timeout-sse-after-ping-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-http-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-chat] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-responses] PASSED [ 83%]
tests/test_compaction_http.py::test_structured_error_category[type-529-overloaded_error-overloaded_error-sse-after-ping-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_summary_schema[exact-http-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-http-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-http-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[exact-sse-after-ping-anthropic] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[extra-http-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[extra-http-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_summary_schema[extra-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[extra-sse-after-ping-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_summary_schema[wrong-type-sse-after-ping-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-http-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[missing-sse-after-ping-anthropic] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[prose-http-chat] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[prose-http-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_summary_schema[prose-http-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-responses] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[prose-sse-after-ping-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-responses] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-http-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[two-sse-after-ping-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-http-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[duplicate-sse-after-ping-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[text-http-chat] PASSED [ 88%]
tests/test_compaction_http.py::test_summary_schema[text-http-responses] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-http-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-chat] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-responses] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_schema[text-sse-after-ping-anthropic] PASSED [ 89%]
tests/test_compaction_http.py::test_summary_json_object_rejects_array PASSED [ 89%]
tests/test_compaction_http.py::test_limite_de_memoria PASSED             [ 89%]
tests/test_compaction_http.py::test_reset_antes_do_primeiro_delta_sem_reenvio PASSED [ 89%]
tests/test_compaction_http.py::test_cancelamento_durante_envio PASSED    [ 89%]
tests/test_compaction_http.py::test_cancelamento_durante_buffer_libera_sessao PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-chat] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[http-anthropic] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-chat] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_request_id_correlates_compaction[sse-anthropic] PASSED [ 90%]
tests/test_compaction_http.py::test_diagnostico_sem_stdout_e_sem_conteudo PASSED [ 90%]
tests/test_compaction_http.py::test_perfil_v2_sintetico_preparo_aplicacao_e_fallback PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-http-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-presentation-sse-after-ping-anthropic] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-responses] PASSED [ 91%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-http-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-resources-sse-after-ping-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-http-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_summary_media[media-only-marked-sse-after-ping-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-http-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-presentation-sse-after-ping-anthropic] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-resources-sse-after-ping-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-responses] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-http-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-chat] PASSED [ 94%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_media[mixed-marked-sse-after-ping-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-http-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-reply-sse-after-ping-anthropic] PASSED [ 95%]
tests/test_compaction_http.py::test_summary_numbers[rounded-schema-http-chat] PASSED [ 95%]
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

============================ 868 passed in 10.11s =============================
exit = 0
```

## Suíte completa

```text
2026-12-27T02:58:35.731455+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests -rs --tb=short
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
........................................................................ [ 32%]
........................................................................ [ 34%]
........................................................................ [ 37%]
........................................................................ [ 39%]
........................................................................ [ 42%]
........................................................................ [ 44%]
........................................................................ [ 47%]
........................................................................ [ 49%]
........................................s............................... [ 52%]
........................................................................ [ 54%]
........................................................................ [ 57%]
...................................................................... [ 59%]
..................................................s..................... [ 62%]
..............................s......................................... [ 64%]
........................................................................ [ 67%]
........................................................................ [ 69%]
........................................................................ [ 72%]
........................................................................ [ 74%]
........................................................................ [ 77%]
........................................................................ [ 79%]
........................................................................ [ 82%]
........................................................................ [ 84%]
........................................................................ [ 87%]
........................................................................ [ 89%]
........................................................................ [ 92%]
........................................................................ [ 94%]
........................................................................ [ 97%]
........................................................................ [ 99%]
.............                                                            [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
2887 passed, 4 skipped, 2 subtests passed in 240.92s (0:04:00)
exit = 0
```

## Estado Git final

Consulte a [captura após regenerar e conferir o patch](ESTADO-GIT-COMPACTACAO-P0.md).
