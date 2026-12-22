# Plano geral de ajustes do proxy Muse Gateway — incluindo Goals

## 1. Objetivo, referência e uso

Este documento reúne as pendências conhecidas do proxy inteiro, com **o problema, o que fazer, como fazer, onde alterar e como testar**. Serve como roteiro para uma implementação posterior e como especificação para testar uma cópia do projeto.

**Base conferida no disco:** `f7c1043cd5579765a20807483d5d14b2e374d2ae`.

Esse commit acrescenta isolamento dos testes de revisão e Node 24 obrigatório no CI. As alterações de produção de goals continuam sendo as de `bdd3bac`.

**Escopo:** APIs OpenAI/Anthropic, streaming, revisão de goals, recuperação, tarefas, compactação, sessões/cookies, saúde/watchdog, persistência, pool, anexos/mídia, operação Windows, testes e documentação.

Este é um inventário das pendências conhecidas após leitura do código e do backlog. Não é uma garantia de inexistência de outros bugs. Os testes novos descritos abaixo ainda precisam ser executados; hipóteses e melhorias opcionais não são apresentadas como falhas reproduzidas em produção.

### Como interpretar os estados

- **Código confirmado:** comportamento observado diretamente na implementação; pode faltar reprodução integrada.
- **Validação pendente:** há implementação ou evidência histórica, mas falta o cenário descrito.
- **Parcial:** parte do requisito foi implementada.
- **Opcional:** mudança de produto ou ampliação de suporte, não bloqueador do uso atual.
- **Implementado:** código correspondente já existe; conferir evidência de teste/CI antes de fechar a entrega.

### Como usar sem misturar versões

1. Registrar `git rev-parse HEAD` e `git status --short`.
2. Comparar o SHA com a base acima.
3. Ler os commits posteriores antes de repetir qualquer ajuste.
4. Trabalhar em um item por vez e atualizar seu estado somente com evidência.
5. Usar os nomes das funções como referência principal. Números de linha do plano anterior pertencem a `bdd3bac`.

### Documentos complementares

- [Plano detalhado de Goals](PLANO-GOALS-PENDENCIAS.md): detalhamento de G01–G12.
- [Backlog histórico](PENDENCIAS.md): resultados anteriores e decisões por ciclo.
- [Estado de tarefas](TASK_STATE.md): contrato `gateway_task`.
- [Compactação](COMPACTION.md): rota isolada.
- [Operação Windows](muse-facil.md).
- [Modelo de segurança](SECURITY.md).

O backlog histórico contém descrições antigas de problemas seguidas de notas de correção. Não usar uma frase antiga isolada para concluir que o bug continua aberto.

## 2. Atualização importante: G11 já recebeu implementação

O commit `f7c1043`:

- remove `importlib.reload(server)` dos testes de revisão no processo compartilhado;
- testa a flag em subprocessos com diretório temporário;
- usa `monkeypatch` e restauração dos contadores;
- instala Node 24 explicitamente na matriz principal de CI;
- torna ausência de Node compatível uma falha, salvo skip local explícito;
- alinha o PATH do subprocesso ao Node validado.

Portanto, **não refazer G11 como se ainda estivesse intacto**.

Falta para fechar sua entrega:

1. Executar os testes afetados e a suíte completa desse SHA.
2. Conferir o CI associado ao SHA completo.
3. Exercitar Node ausente e `ALLOW_GOAL_BATTERY_SKIP`.
4. Avaliar preservação de relatórios sanitizados no CI.
5. Atualizar o plano anterior, que permanece uma fotografia de `bdd3bac`.

**Executado em 21/12 (rodada posterior a `6a919a6`):**

1. Feito — suíte completa do SHA com as extensões G01–G12: 1169 passed/3
   skipped em `6a919a6`; após a rodada P01–P03/P08/P13 deste documento,
   1192 passed/3 skipped; bateria 95 verificações/0 divergências a partir
   de diretório temporário (raiz limpa).
2. Pendente — exige push (proibido nesta tarefa); CI consulta do SHA sem
   execução não autoriza declarar validação remota.
3. Feito — Node ausente sem `ALLOW_GOAL_BATTERY_SKIP` = FALHA alta com
   mensagem orientando o skip; com `ALLOW_GOAL_BATTERY_SKIP=1` = skip
   explícito (rc 0). CI mantém `ALLOW_GOAL_BATTERY_SKIP=0`.
4. Feito — relatório de divergências da bateria era apagado junto com o
   temp dir do runner: agora copiado para `execucoes-falha-ci/` (conteúdo
   sintético do FakeClient, sem conversa real), `upload-artifact`
   `if: failure()` no CI e entrada no `.gitignore`.
5. Feito — tabela de estados deste plano reconciliada com evidência
   (linhas acima); histórico preservado nas seções detalhadas abaixo,
   que continuam descrevendo a fotografia `bdd3bac`/`f7c1043`.

**Executado em 21/12 (rodadas seguintes, sobre `6a919a6`):**

6. Feito — P04/P05 fechados na parte determinística (marcador de
   truncamento na continuação, fix de cancelamento do `_send` inicial,
   identidade trocada/juiz paralelo/deadline em lock) com 5+3 testes
   novos; P06 (espera acorda na liberação, waiter cancelado sem vazamento
   de slot) e P07 (serialização pela trava, pool cheio sem tocar
   pendência, resumo truncado entregue como veio) com 2+3 testes novos.
7. Feito — P08 ampliado: SDKs reais OpenAI/Anthropic reconhecem 429
   saturado como `RateLimitError` (2 testes novos; 61 passed no arquivo).
8. Feito — P09/P12: tripwire `novos_no_prefixo` em `muse/metrics.py`
   (rename dentro de prefixo conhecido fica visível), contadores de
   aceitação de anexo por fase (`bridge.attach_stats` exposto em
   `/healthz` e snapshot do watchdog), probe de anexos com
   `chat_stream_posts`/`transport_retries` no relatório.
9. Feito — P13: validação de args do probe testada (cenário inexistente =
   rc 2 sem tocar cookies/rede); P15: CI revisado por inteiro — jobs
   `test`/`sdk-contract`/`docker` coerentes com o split de dependências,
   sem mudança necessária (política: sem churn de versões junto com fix
   funcional).
10. Feito — validação final executada após as últimas edições: suíte
    completa 1228 passed/3 skipped; bateria 95 verificações/0 divergências
    de temp fora do repo (raiz limpa); py_compile OK. Fix de isolamento
    (fixture de metrics agora reseta também `AUTH_REJEITADA`/marker state)
    e fix do wrapper do probe de anexos (client sem `_send` não quebra o
    cenário) — ambos achados pela própria suite completa.
11. Feito — P10 ensaio REAL: `backup_state.py` fez backup do estado vivo
    (3 arquivos), `--verify` ok (checksums), `--restore --into` temp ok
    (quick_check sem-db correto); ZIP legado de garantia (4662cdb,
    pré-manifest) recusado fail-closed — comportamento documentado.
    CORRIGIDO na auditoria (A2): o ensaio apontava o diretório ERRADO
    (`%LOCALAPPDATA%` = só logs) — o default agora resolve como o
    serviço (`MUSE_STATE_DIR`, senão raiz do repo) e o ensaio real v3
    recuperou db (quick_check ok, backup API), ledger (104 tarefas),
    sessões, cookies, journal, api-key e nodes (detalhe na rodada 4 de
    `docs/PENDENCIAS.md`).
12. Feito — P13 Windows real, 2 bugs reais corrigidos: (a) boot em
    dir de estado NOVO/restaurado crashava no lifespan
    (`gateway-nodes.json` em dir inexistente) — nodes/key/sessões/
    presence agora persistem com mkdir; (b) porta ocupada no Windows
    NÃO dava erro (uvicorn com SO_REUSEADDR fazia segundo bind sobre
    o holder vivo) — pre-flight de bind exclusivo com mensagem clara
    e exit 1. 2 testes de subprocesso real (`tests/test_p13_windows.py`).
13. Feito — P14 determinístico: `scripts/measure_baseline.py` (hermético,
    JSON de números, comparável entre builds, 3 testes de exit/JSON) +
    teste de crescimento `tests/test_p14_growth.py` (120 rodadas + 30
    cancelamentos mid-stream sem crescimento) + baseline local registrado
    em `docs/performance-notes.md` (p50 1.39 ms/rodada, 100 amostras).
14. Feito — auditoria de `cc2b235` (achados A1–A7) corrigida nesta base;
    evidência completa na rodada 4 de `docs/PENDENCIAS.md`: A1 overflow
    entrega nota sem JSON (`overflow_after_complete` paused/2, antes
    completava o goal), A2 backup resolve estado como o serviço e o
    ensaio real v3 recuperou db/ledger/sessões/cookies, A3 snapshot de
    uma leitura + backup API SQLite + re-verificação antes de publicar
    ok, A4 `next_step: null` inválido como no decoder de referência,
    A5 ledger de evidências re-envia tool results ao juiz
    (`long_context_valid` EXIGE evidência; `evidence_after_compaction`),
    A6 detecção estrutural (`fp_citacao_literal`/`fp_eco_historico`), A7
    coleta de `execucoes.json` no CI com caminho de falha testado.
    Bateria: 50 cenários/100 verificações 0 divergências; suíte completa
    reexecutada após as últimas edições (números no fim de
    `docs/PENDENCIAS.md`).

Na conferência usada para este documento, `HEAD` estava um commit à frente da referência local `origin/main`; a consulta de CI desse SHA não retornou execução. Isso não autoriza declarar o commit validado remotamente.

## 3. O que já existe e deve ser preservado

| Área | Base existente | Cuidado na próxima alteração |
|---|---|---|
| APIs | Chat Completions, Responses e Anthropic Messages | Não corrigir só uma rota e deixar as outras divergentes |
| Tools | Registro, invokes, retorno e continuação | Preservar conexão proprietária e resultados tardios |
| Streaming | SSE, cancelamento, sinal de truncamento | Não voltar a tratar parcial como conclusão limpa |
| JSON | Buffer, extração, validação de schema suportado e resgate | Não duplicar finalizadores nem recuperação |
| Goals | Buffer de revisão e correção de `partial_changed` | Ainda há lacunas descritas adiante |
| Tarefas | Ledger opcional e orçamento para `gateway_task` | Não prometer garantia a clientes que não enviam o envelope |
| Compactação | Rota isolada e guia de resumo | Não consumir pendências do executor |
| Cookies | Netscape, validação, escrita atômica e hot-reload | Não reabrir COOKIE-01..04 indiscriminadamente |
| Anexos | Validação, inline, round trips e probes | Aceitação HTTP não prova leitura do arquivo |
| Persistência | Responses em SQLite, journal e estado de sessões | Backup precisa considerar WAL e operações incertas |
| Windows | Inicializadores e assistente portátil | Preservar seleção de Python, PORT e prontidão com ANSI |
| Testes | Suíte ampla e bateria do juiz | Verde só comprova os cenários executados |

Histórico disponível: suíte v2 com 1141 testes passando e 3 pulados; bateria v2 com 420 verificações em cinco rodadas; sonda geral 15/15. Esses números são anteriores a G11 e **não são uma nova execução desta revisão**.

## 4. Prioridades gerais e sequência recomendada

**P0:** corrigir antes de afirmar isolamento completo do revisor ou segurança da recuperação de estado.

**P1:** robustez funcional, diagnósticos e evidência de integração.

**P2:** manutenção, ergonomia e validações adicionais.

| ID | Prioridade | Área | Estado |
|---|---|---|---|
| G01 | P0 | Bloqueio integral de ferramentas do juiz | Implementado em `6a919a6` (rejeição `review_forbidden` nos 4 pontos; bateria regra 4) |
| G02 | P0 | Validação semântica/estrutural do veredito | Implementado em `6a919a6` e REFECHADO na auditoria (A4): `next_step` presente com `null` é `invalid_type` como no decoder de referência (`Schema.optionalKey` só aceita ausente/string) — antes o gateway aceitava e o veredito morria no juiz como paused |
| G03 | P0 | Resultado final canônico entre protocolos | Implementado em `6a919a6` (motor finaliza; endpoints não revalidam) |
| G04 | P1 | Heartbeat com backend continuamente ativo | Implementado em `6a919a6` (`ping_clock`; 3 unitários) |
| G05 | P1 | Orçamento conjunto de recuperação | Implementado em `6a919a6` (2 gerações por request; cenário `budget_nudge_cap`) |
| G06 | P1 | Overflow como entrega incompleta | Implementado em `6a919a6` e REFECHADO na auditoria (A1): overflow nunca vale veredito E a entrega passa a ser nota fixa sem JSON (o prefixo truncado podia conter objeto completo que o parser do revisor aceitava e concluía o goal; cenário novo `overflow_after_complete` prova o fail-closed); 2a auditoria (30abacc/R1): continuação com nudge que TAMBÉM estoura o teto ainda concluía (a guarda `not nudge_entregou` ignorava o overflow da própria recuperação) — fechado com overflow POR TENTATIVA (`Attempt.overflow`, taint segue o entregável selecionado: inicial, nudge ou resgate) e propagação operacional aos adaptadores (`finish_reason=length`, `stop_reason=max_tokens`, `/v1/responses` incomplete) |
| G07 | P1 | Evidência e isolamento do contexto do juiz | Implementado em `6a919a6` e REFECHADO na auditoria (A5): ledger de evidências por conversa (estrutura própria `state["evidencias"]`, teto 8×2000 chars e LRU de 32 conversas — fora do mapa de sessões para não crescer por rodada, cobrado pelo P14) re-envia tool results ao juiz em contexto longo/compactado; `long_context_valid` agora EXIGE a evidência no prompt (a asserção antiga codificava a perda) e `evidence_after_compaction` prova a retenção sem o tool result no request. Qualificação (3a rodada, PLANO-AUDITORIA-42f5bd8): retenção provada apenas para mesma `conv_key` + MESMO sid da instância da sessão; teto de 8 itens × 2.000 chars, com expulsão pelo teto DECLARADA no cabeçalho do bloco injetado ("items omitted by limit: N"); LRU de 32 conversas, cuja expulsão inteira continua silenciosa (limitação: sem estado extra não se distingue "nunca houve" de "expulsa"); restart recomeça vazio; `evidence_after_compaction` prova retenção no flatten/compactação do MESMO processo (request compactado sem tool results), NÃO através de restart; o teste `tests/goal_review/testar.py:238-242` só remove mensagens não-user/system, preservando o prefixo que define a chave |
| G08 | P1 | Identificação explícita de revisão e flags | Implementado em `6a919a6` e REFECHADO na auditoria (A6): detecção estrutural (última mensagem user/system ABRINDO com o marcador — judge.txt linha 1); citação literal e eco histórico deixam de ser revisão; casos `fp_citacao_literal`/`fp_eco_historico` na bateria; contrato documentado no docstring |
| G09 | P1 | Logs por avaliação/geração/validação | Implementado em `6a919a6` (contadores em todos os modos; `ev=detected\|verdict\|budget`) |
| G10 | P1 | Goals reais e carga prolongada | Parcial: bateria determinística 50 cenários/100 verificações 0 divergências (incl. A1/A5/A6 da auditoria); 12.3 (app real) e 12.4 (carga) pendentes |
| G11 | P1 | Isolamento de testes e Node no CI | Implementado (`f7c1043` + relatório sanitizado no CI nesta rodada); Node ausente/skip exercitados; run de CI pendente de push |
| P01 | P0 | Recuperação SQLite sem tratar todo erro como corrupção | Implementado nesta rodada: quarentena só p/ corrupção/schema; lock/IO degradam sem mover; unlink destrutivo removido; db/wal/shm em conjunto; 6 testes novos |
| P02 | P1 | Liveness, readiness e deploy honesto | Implementado nesta rodada: `/readyz`, `status` busy/unavailable, `build_sha` por env, versão real no ramo de erro; deploy script atualizado (exige ok=true/readyz) |
| P03 | P1 | Ciclo de alertas de autenticação | Implementado nesta rodada: categoria 401/403, `note_auth_ok`, promoção no episódio, limpeza pós-restart e marcador único |
| P04 | P1 | Transporte, repetição e estado incerto | Fechado na parte determinística: marcador `delta.stream_truncated` na continuação sem retomada + fix `outcome="reconnect"` no `_send` inicial; 5 testes por fase (`tests/test_p04_transport.py`); retomada real de rede a provar em ambiente |
| P05 | P1 | Integração do executor com `gateway_task` | Fechado na parte determinística: identidade trocada, juiz paralelo e deadline em lock com 3 testes novos; consumidor real a comprovar |
| P06 | P1 | Pool, identidade de conversa e concorrência | Fechado na parte determinística: espera acorda na liberação do bloqueio, waiter cancelado não vaza slot (2 testes novos); medição de capacidade real a executar |
| P07 | P1 | Compactação concorrente com goals/tarefas | Fechado na parte determinística: 2 compactações serializadas pela trava, pool cheio sem tocar pendência, resumo truncado entregue como veio (3 testes novos); integração combinada real a validar |
| P08 | P1 | Erros e parâmetros das APIs | Fechado: shape por protocolo em toda negação (guard + handlers), `x-request-id`, inventário de parâmetros nos READMEs; SDKs reais reconhecem 401/404/400 e agora 429 (`RateLimitError`) — 61 passed no contrato SDK |
| P09 | P1 | Observabilidade geral e identidade do build | Parcial: `build_sha`, `TIMING` pool/backend, tripwire `novos_no_prefixo`, contadores de anexo por fase, probe com `transport_retries`; separação completa de tempos e métricas por conversa a ampliar |
| P10 | P1 | Backup/restauração comprovados | Fechado (re-fechado na auditoria A2/A3 e na 2a auditoria R2): `scripts/backup_state.py` com resolução de estado IDÊNTICA ao serviço (`MUSE_STATE_DIR` senão raiz do repo — antes apontava `%LOCALAPPDATA%`, que só tem logs), overrides `MUSE_RESPONSES_DB`/`--extra-file`, lista de arquivos esperados na saída, snapshot de UMA leitura + db via backup API SQLite (ponto-no-tempo com WAL vivo) + re-verificação do zip antes de publicar ok, validação JSON do ledger/sessões no restore; 2a auditoria: db EXTERNO segue o MESMO pipeline backup-API (antes cópia bruta perdia linha commitada no WAL), manifest registra `externos` (origem/papel/modo) e `sqlite_linhas` (continuidade por registros, recusa divergência no restore), código do repo não entra no zip (`ENTRADAS_FORA_RAIZ`); ensaio REAL v3: backup do estado vivo (125 arquivos, 5/5 esperados) → verify → restore em temp → quick_check ok + ledger 104 tarefas + cookies/journal/api-key/nodes presentes; 11 testes em `tests/test_backup_restore.py`; 3a rodada (P5, bordas residuais do R2): avisos destacados para externo ausente (`MUSE_RESPONSES_DB` inexistente) e externo raw com papel de db; sidecars (`-wal`/`-shm`) de externo em modo raw incluídos; restore com staging temporário (recusa por divergência não suja o destino, retry limpo), lista `externos` + instrução de reapontamento na saída e flag opcional `--restaurar-externos-na-origem` (off por default); exclusão de código com `casefold()` (`Docs/`, `TESTS/`, `dockerfile` não escapam; trade-off documentado); `--verify` declarado `checksum_apenas`, com cegueiras documentadas (`sqlite_linhas`/`quick_check` validados no restore, não no verify); `ValueError`/`OSError`/`BadZipFile` em `main()` viram `{"ok": false, "erro": ...}` com exit ≠ 0 |
| P11 | P2 | Cookies, escopo e concorrência entre processos | Limitações aceitas; ampliar só com necessidade |
| P12 | P2 | Anexos e mídia: matriz de regressões | Fechado na parte determinística: aceitação contada por fase (`attach_stats` em `bridge`, exposta em `/healthz` e snapshot) + 1 teste; ingestão/leitura já em `_MEDIA_STATS`; carga real a ampliar |
| P13 | P2 | Scripts, Windows e pacote portátil | Fechado na parte determinística: watchdog/soak/bench/monitor/probe/baseline com exit codes testados (15 testes); boot em estado fresh CORRIGIDO (nodes/key/sessões persistem em dir novo) e porta ocupada no Windows CORRIGIDA (pre-flight de bind exclusivo — antes o uvicorn subia por cima silenciosamente); 2 testes de subprocesso real; ANSI e órfãos do launcher já cobertos por `test_muse_facil` |
| P14 | P2 | Desempenho e crescimento de estado | Fechado na parte determinística: `scripts/measure_baseline.py` (hermético, JSON, comparável entre builds) + teste de crescimento (120 rodadas + 30 cancelamentos sem crescimento); baseline local registrado em `docs/performance-notes.md` (p50 1.39 ms/rodada, overhead do proxy); TTFT/throughput com conta real permanece operacional |
| P15 | P2 | Documentação, configuração e dependências | Fechado: `requirements-dev.txt` (httpx/openai/anthropic/pytest) + CI atualizado; Dockerfile só com `requirements.txt`; defaults/conf flags conferidos × código × READMEs; ações de CI revisadas (sem mudança necessária) |
| O01–O04 | Opcional | Novas funcionalidades | Não necessárias para corrigir goals |

**Ordem de execução:** validar G11 → G01/G02/G03/P01 → G04/G05/G06/P02/P03 → G07/G08/G09/P04–P09 → testes reais G10 → P10–P15 → opcionais se escolhidos.

## 5. Goals: ajustes necessários

### G01 — Proibir ferramentas em todos os caminhos da revisão

**Problema confirmado**

O bloqueio atual cobre continuação principal, nudge da continuação e rodada nova principal. Não cobre integralmente:

- nudge da rodada nova em `_run_chat_round_impl`;
- resgate JSON em `_json_rescue_turn`.

Esses caminhos ainda podem criar `calls`, registrar `_remember_invokes` e adicionar IDs pendentes.

Além disso, os bloqueios com `continue` não devolvem, por si só, resultado de rejeição ao backend. A remoção do mapa de `bridge.flatten` não remove capabilities: `build_tool_map` só relaciona IDs e nomes de chamadas históricas.

**Onde:** `server.py::_run_chat_round_impl`, `_json_rescue_turn`, `build_prompt`, registro de capabilities; `muse/bridge.py::build_tool_map`.

**Como fazer**

1. Criar política única de revisão independente do modo stream.
2. Fornecer zero ferramentas ao registro da revisão.
3. Manter nomes e resultados históricos como evidência.
4. Aplicar a política em turno inicial, continuação, todos os nudges e JSON rescue.
5. Rejeitar invoke residual na conexão proprietária, com timeout.
6. Não inserir em pendências nem enviar tool call ao cliente.
7. Encerrar/cancelar de modo limitado; não entrar em loop de chamadas rejeitadas.
8. Definir tratamento de `tool_choice=required` incompatível com revisão sem ações.
9. Proteger executor concorrente de alterações nas capabilities compartilhadas.

**Testes:** invoke em cada caminho, paralelo, sem ID, envio de rejeição falhando, stream on/off, schema on/off e executor normal após revisão.

**Aceite:** zero ferramenta da revisão executada ou encaminhada; zero pendência órfã; backend não fica aguardando resposta indefinidamente.

### G02 — Validar o contrato do veredito

**Problema confirmado:** `_review_verdict_final` extrai `json_object`; isso aceita `{}` e não verifica campos/enum.

**Como fazer**

1. Validar raiz objeto, `verdict` reconhecido, `reason` string e `next_step` opcional string.
2. Reproduzir o decoder do juiz antes de impor restrições extras.
3. Distinguir JSON inválido, campo ausente, tipo inválido, enum inválido, ambiguidade e overflow.
4. Separar contrato estrutural de regras do plugin, como quando `wait` e `paused` são legítimos.
5. Definir política para dois objetos contraditórios; “último objeto” não prova correção.
6. Se houver resgate, fazê-lo sem tools e dentro de G05.
7. Não fabricar veredito quando o modelo não entregou um válido.

**Testes:** válido, vazio, tipos errados, campo ausente, prosa, cercas, fragmento, arrays, dois iguais, dois contraditórios, válido seguido de objeto irrelevante.

**Aceite:** `review_valido` significa contrato aceito, não simplesmente JSON parseável.

### G03 — Unificar entrega, uso e persistência

**Problema confirmado:** o stream emite `entregue` normalizado, enquanto o `finally` mantém `result["text"]` original em partes do motor. Endpoints também finalizam separadamente.

**Como fazer**

1. Finalizar no motor comum.
2. Preencher `result` com o conteúdo final efetivo.
3. Consumir o mesmo conteúdo no stream, no não-stream, no histórico Responses e no usage estimado.
4. Remover normalização duplicada nos adaptadores.
5. Testar Chat, Responses e Anthropic; detecção Anthropic não prova equivalência de toda a entrega.
6. Diferenciar revisão vazia por invoke rejeitado de backend vazio por erro.

**Aceite:** conteúdo idêntico e término correto nas três APIs; não armazenar texto bruto diferente do que o cliente recebeu.

### G04 — Keepalive realmente periódico durante bufferização

**Problema confirmado:** em `chat_events`, `last` é renovado por todo evento e ping só é avaliado quando não há evento pronto. Tokens/status frequentes podem manter o cliente sem tráfego.

**Como fazer**

1. Separar relógio da última saída ao cliente do relógio do backend.
2. Conferir heartbeat também quando eventos chegam continuamente.
3. Cobrir resgate JSON, que hoje não repassa a opção de ping do buffer.
4. Emitir comentário SSE, sem contar como token/conteúdo.
5. Manter cancelamento imediato e término único.

**Teste essencial:** backend emite um token a cada intervalo menor que o heartbeat por vários períodos; o cliente precisa receber comentários periódicos e só um delta de conteúdo no fim.

### G05 — Orçamento único por avaliação

**Problema:** retry vazio, dois nudges possíveis e resgate JSON podem se combinar. Não existe garantia geral de “duas gerações” para revisão comum.

**Como fazer**

1. Enumerar todos os inícios de geração.
2. Compartilhar contador/deadline entre retry vazio, nudge e JSON rescue.
3. Aproveitar conceitos do ledger existente sem impor `gateway_task` a clientes que não o usam.
4. Separar retry de transporte de nova geração.
5. Obter ID da avaliação no cliente para correlacionar as duas tentativas do juiz.
6. Registrar esgotamento e preservar efeitos já confirmados.

**Aceite:** teto demonstrado por cenário; nenhuma geração adicional escondida; nenhum replay de ação só porque o juiz falhou.

### G06 — Overflow explícito

**Problema:** a revisão loga overflow, mas ainda pode extrair um objeto do prefixo cortado e contá-lo como válido.

**Como fazer:** tratar overflow antes da validação; sinalizar entrega incompleta; não aceitar um `done` no começo se o restante foi perdido; recuperação limitada pelo orçamento.

**Testes:** abaixo/no/acima do teto, objeto no começo e no fim, Unicode, stream/no-stream, três protocolos.

### G07 — Isolar o juiz e preservar evidências

**Problema:** ainda entram disciplina de executor e lembrete de turno. O caso sintético de contexto longo permite que a prova não chegue ao juiz.

**Como fazer**

1. Montagem específica de prompt de revisão.
2. Sem instruções de execução e sem tools.
3. Preservar objetivo, estado real, chamada/resultado e restrições.
4. Sinalizar omissão de evidência.
5. Avaliar sessão isolada com provas transportadas explicitamente.
6. Recuperar interrupção mesmo sem tools registradas.

**Aceite:** o juiz recebe a prova necessária ou declara insuficiência; não concluir sucesso baseado apenas em texto do assistente dizendo que testou.

### G08 — Identificação e flags

**Problema:** marcador literal em quatro mensagens, falso positivo em citação do usuário e flag de buffer desligando também a detecção/proteções.

**Como fazer:** sinal explícito do cliente quando disponível; fallback documentado; roles permitidas explícitas; validação de tipos; separar opção de buffer de política sem ferramentas.

**Aceite:** conversa comum sobre o prompt do judge não muda de modo; versão instalada do plugin reconhecida; rollback com efeitos conhecidos.

### G09 — Diagnóstico por avaliação

**Problema:** contador de requests só cresce no ramo de buffer; contador de válido mede objeto, não contrato; faltam índices e correlação.

**Como fazer:** evento estruturado com request/turn/review ID, geração, motivo de recuperação, fase do backend, validação, orçamento, pings, conteúdo entregue e término.

**Aceite:** explicar “no usable verdict” sem ler conversas ou contar caracteres. Resultado do plugin só é confirmado quando o cliente o reporta.

### G10 — Teste real de goals

**Falta:** aplicativo completo, versão instalada, ciclo executor → juiz → continuação e sessão prolongada. Sonda com `judge.txt` não equivale a `/goal`.

**Como fazer**

1. Workspace temporário com artefato/teste verificável.
2. Registrar versão, parâmetros e rota sanitizados.
3. Manter registro de operações para detectar duplicação.
4. Exercitar sucesso, continuação, bloqueio legítimo e pausa do usuário.
5. Injetar interrupções somente no ambiente de teste.
6. Fazer carga de 30 min, depois concorrência e finalmente 150 min.

**Aceite:** artefatos corretos, zero ferramentas do juiz, zero duplicação, evidência preservada e diagnósticos de falhas.

### G12 — Reconciliar conclusões anteriores

Atualizar documentação após cada fechamento. As frases “v2 completo”, “validação garantida”, “tools removidas” e “heartbeat resolvido” precisam ser substituídas pelo estado comprovado.

Não apagar o histórico: registrar a correção e o commit que fecha cada lacuna.

## 6. P01 — Persistência SQLite e recuperação conservadora

**Estado:** código confirmado; reproduzir antes de modificar.

**Onde:** `muse/response_store.py::ResponseStore._open`, `_quarantine_and_reconnect`, `_is_schema_error`; `tests/test_response_store.py`.

### Problemas a tratar

- `_open` captura `sqlite3.DatabaseError` e vai para quarentena.
- `sqlite3.OperationalError` também deriva de `DatabaseError`; erro de lock, acesso ou I/O não comprova corrupção.
- O teste existente cobre `OSError`, mas não substitui teste de erro operacional emitido pelo SQLite.
- Se `os.replace` falhar na quarentena, o código tenta `unlink`; isso contraria a intenção de preservar o arquivo antigo como evidência.

### Como fazer

1. Classificar corrupção/schema incompatível separadamente de indisponibilidade operacional.
2. Para lock/permissão/disco indisponível, degradar sem mover/apagar banco saudável.
3. Remover fallback destrutivo quando a quarentena não puder ser criada.
4. Tratar banco/WAL/SHM como conjunto e fechar conexões antes de substituição.
5. Preservar atalho Responses como best-effort, com diagnóstico explícito quando histórico não puder ser mantido.
6. Não ampliar TTL/capacidade para “resolver” perda sem identificar a causa.

### Testes e aceite

Injetar `OperationalError` de lock e acesso; erro de corrupção real; falha de rename; falha de recriação; schema incompatível; concorrência. Tudo em `tmp_path`.

**Aceite:** erro transitório nunca apaga nem coloca em quarentena um banco válido; corrupção tem cópia preservada; falha é diagnosticável.

## 7. P02 — Saúde, prontidão e deploy

**Estado:** código confirmado.

`/healthz` pode retornar HTTP 200 com `ok=false`. O `deploy75.ps1` autorizado verifica apenas HTTP 200. Portanto `DEPLOY_OK` pode significar que o processo responde, não que a sessão Muse está utilizável.

O assistente `scripts/muse_facil.py::check_health` e o watchdog externo já conferem `ok`; não precisam ser reescritos como se tivessem a mesma lacuna.

### Como fazer

1. Distinguir liveness do processo e readiness do backend.
2. Manter compatibilidade de `/healthz` ou introduzir endpoint explícito de readiness, com contrato documentado.
3. Ajustar o procedimento autorizado de deploy para exigir resposta válida e `ok=true`.
4. Tornar saturação do pool um estado “ocupado”, não “auth inválida” nem prova de backend saudável.
5. Padronizar identidade do build; o ramo de erro de `healthz` usa versão literal `"0.5.0"`.
6. Registrar o SHA implantado quando houver fonte confiável para ele, sem inferir pelo repo atual se o processo é antigo.

**Testes:** 200/ok true; 200/ok false; JSON inválido; auth rejeitada; pool ocupado; timeout; porta ocupada por processo diferente.

**Aceite:** deploy não anuncia pronto com sessão rejeitada; saturação não provoca reinício indevido.

## 8. P03 — Alertas de sessão e recuperação do watchdog

**Estado:** parcial; lacunas observadas em código.

**Onde:** `muse/metrics.py::watchdog_loop`, `note_auth_rejected`, `_escrever_marker`; `server.py::_keepalive_once`, `_watchdog_probe`; `muse/client.py::_api`.

### O que falta

1. `_api` sinaliza 401/403, mas `_keepalive_once` apenas registra a rejeição recebida do fluxo de renovação.
2. Sinal de auth rejeitada não é limpo explicitamente após sucesso; um erro posterior dentro da janela pode herdar classificação antiga.
3. Marcador é criado quando `falhas_consecutivas == max_fails`; se auth só aparecer depois, o alerta genérico pode não ser promovido.
4. No primeiro probe OK após reinício, contador em memória começa zerado; limpeza condicionada a falha anterior pode deixar marcador antigo no disco.
5. Escrever marcador de outro tipo não remove automaticamente o anterior.
6. Texto “401 expirado” não representa todo 403, que também pode ser permissão/estado de conta.

### Como fazer

- Representar estado observado com origem, categoria, instante e confirmação de recuperação.
- Sinalizar rejeição definitiva de renovação no mesmo mecanismo.
- Atualizar classificação durante episódio de falha, com controle contra spam.
- Limpar marcador persistente em recuperação confirmada, inclusive após restart.
- Diferenciar indisponibilidade, saturação, auth e permissão.
- Não usar “pool ocupado” para apagar evidência de auth sem prova de recuperação.
- Usar relógio adequado para janelas de duração e não comparar IDs/textos como se fossem status HTTP.

**Testes:** timeout antes de 401; 401 depois do limiar; recuperação seguida de timeout; restart com marcador; 403 sem expiração; relógio alterado; diretório sem permissão.

**Aceite:** aviso correto, atualizado e removido somente por evidência adequada; sem marcadores contraditórios.

## 9. P04 — Transporte, repetição e efeito incerto

**Estado:** melhorias e validações; parte importante já corrigida.

Já há sinal `delta.stream_truncated` após queda com emissão, mapeado para término incompleto. O trecho histórico que dizia “parcial sempre termina como done” foi superado por VISTORIA-01 onda 2.

### O que fazer

1. Preservar a proteção contra reenvio depois de saída observável.
2. Testar queda antes do primeiro evento, depois do texto, após invoke e durante envio de resultado.
3. Não prometer exactly-once para geração possivelmente aceita antes da queda.
4. Distinguir retry de transporte, nova geração e repetição de operação do executor.
5. Propagar incerteza de efeito pelo contrato de tarefa quando ativo.
6. Manter cancelamento limitado à geração dona da conexão/sessão.

**Onde:** `muse/client.py::chat`, `continue_turn`, `request_full`; `server.py::chat_events`, motor e adaptadores.

**Aceite:** sem replay após efeitos observáveis; término incompleto visível nas três APIs; cancelamento não atinge outra conversa.

## 10. P05 — Executor integrado ao ledger de tarefas

**Estado:** implementação opt-in existe; falta comprovação do consumidor real escolhido.

O proxy não sabe se uma edição/comando foi executado apenas pela resposta do modelo. `gateway_task` depende de envelope e recibo explícitos do executor.

### Como fazer

1. Conferir se o cliente usado envia identidade estável e envelope em toda requisição da tarefa.
2. Consumir `gateway_turn` no evento correto de cada protocolo, não apenas no último evento SSE.
3. Verificar externamente o efeito antes de enviar `verification=executed/not_executed`.
4. Preservar ledger e IDs após restart.
5. Relacionar revisão de goals à tarefa sem permitir que o juiz altere recibos ou orçamento.
6. Não confundir proteção opt-in com garantia para todo cliente conectado.

**Testes:** invoke sem resultado; resultado tardio; escrita incerta; restart; envelope omitido; identidade trocada; repetição de passo; revisão paralela; deadline enquanto espera lock.

**Aceite:** cliente para e pede verificação quando o ledger manda; progresso confirmado não é apagado nem repetido.

## 11. P06 — Identidade de conversa, pool e concorrência

**Estado:** base implementada; limitações documentadas e cenários a ampliar.

Sem identidade fornecida pelo cliente, retomada por prefixo pode juntar conversas com mesmo início. O pool também é compartilhado entre executor, controle e compactação.

### Como fazer

1. Exigir identidade estável no integrador para tarefas e sessões concorrentes.
2. Avaliar modo estrito opt-in que rejeite ausência de identidade em fluxos que precisam de isolamento.
3. Medir capacidade com executor, juiz, compactação e health concorrentes.
4. Preservar entries com invokes pendentes; não evictar para melhorar latência aparente.
5. Testar lock e ordem de registro de capabilities.
6. Identificar esperas de pool nos logs separadamente do tempo de geração.

**Testes:** duas conversas com prefixo idêntico; duas com IDs diferentes; pool cheio; resposta tardia; desconexão de cliente em espera; prewarm concorrente; sweeper durante revisão.

**Aceite:** nenhum resultado cruzado entre conversas; ocupado tem resposta previsível e não altera progresso.

## 12. P07 — Compactação junto com goals e tarefas

**Estado:** rota isolada pronta; integração combinada a validar.

### Como fazer

- Preservar sinal explícito de compactação; não inferir por prosa.
- Manter resumo fora do ledger e das pendências de tools.
- Conferir se o consumidor realmente usa o alias/rota configurado.
- Testar juiz com contexto compactado, mantendo evidências do objetivo.
- Medir quantidade de resumos e crescimento do contexto.
- Atualizar `COMPACTION.md`: a frase histórica “entrega texto como veio” deve descrever também a instrução de resumo hoje injetada.
- Ao forçar contexto menor num teste, salvar e restaurar a configuração; baseline local conhecido é `128000`.

**Testes:** compactação com tool pendente; revisão simultânea; resultado tardio; pool cheio; resumo incompleto; várias compactações; objetivo alterado após resumo.

**Aceite:** resumo não rouba invoke, não cancela executor e não apaga a evidência necessária ao juiz.

## 13. P08 — Contratos das APIs, erros e parâmetros

**Estado:** parcial; melhorias de compatibilidade.

### Ajustes

1. **Request ID externo:** criar/propagar identificador limitado e seguro em respostas/logs. O `x-request-id` interno do client não substitui correlação na API pública.
2. **Erros Anthropic:** `GatewayGuard._deny` usa envelope genérico. Testar com o SDK Anthropic e retornar shape compatível na rota correspondente.
3. **Parâmetros não suportados:** inventariar aceitos, mapeados, ignorados com aviso e rejeitados.
4. **Stop/stop_sequences:** não prometer suporte nativo inexistente. Se truncamento local for escolhido, definir limites e interação com JSON/tools antes de implementar.
5. **Parâmetros de imagem:** `size` aceito e ignorado precisa ficar claro para cliente e documentação.
6. **Responses:** remover comentários antigos dizendo que limites de tools não são honrados quando o handler já possui validação. Conferir cada afirmação contra testes atuais.
7. **JSON Schema:** manter rejeição explícita de keywords não suportadas; não fingir validação completa.
8. **Erro após início do SSE:** usar evento terminal compatível; não tentar trocar status HTTP depois de headers enviados.

**Testes:** SDKs reais contra backend fake; 400/401/403/413/429/502; erro antes/depois do primeiro chunk; opções ignoradas; metadados; término único.

**Aceite:** consumidor reconhece erros, limites e resultados sem depender de frases escolhidas pelo modelo.

## 14. P09 — Observabilidade geral

### O que ajustar

- Separar: processo vivo, backend pronto, geração terminada, tarefa concluída e veredito válido.
- Associar métricas ao build, request, conversa e geração.
- Distinguir tempo de pool, conexão, backend, recuperação e buffer.
- Registrar retries e saídas anteriores à falha no probe de anexos.
- Complementar tripwire: hoje um nome novo dentro de prefixo conhecido pode não entrar em “desconhecidos”.
- Mostrar perda/overflow/falha de persistência sem converter tudo em sucesso.
- Conferir sanitização de mensagens de exceção em `/healthz`, logs e scripts.

**Onde:** `muse/metrics.py`, `server.py::_metrics_turn`, `/healthz`, `/live`, scripts de probe/monitor.

**Aceite:** diagnóstico por campos estruturados; sem conteúdo da conversa, cookies, chave nem argumentos de ferramentas nos artefatos compartilháveis.

## 15. P10 — Backup e restauração verificáveis

**Estado:** backup de garantia criado, integridade do ZIP verificada; restauração funcional isolada ainda não demonstrada.

Backup existente:

`backups/muse-gateway-garantia-20261221-115005-4662cdb.zip`

Ele representa `4662cdb`, **não inclui o commit posterior G11**. Contém credenciais e deve permanecer privado.

### Como fazer

1. Se o teste precisar do estado com G11, produzir outro backup identificado pelo SHA atual.
2. Extrair em diretório novo.
3. Verificar manifest, checksums, arquivos essenciais e integridade SQLite.
4. Usar estado/porta próprios no ensaio; não iniciar cópia concorrente apontando aos cookies e ao ledger ativos.
5. Demonstrar continuidade de `previous_response_id` com banco de teste.
6. Demonstrar detecção de operação incerta após restart com ledger de teste.
7. Documentar retorno só de código versus restauração integral de estado.
8. Não substituir banco por snapshot antigo deixando WAL/SHM de outra versão.

**Aceite:** restauração ensaiada sem tocar no serviço principal, com limites explícitos: memória, conexões e validade de cookies não são recuperadas pelo ZIP.

## 16. P11 — Cookies e renovação: limites conhecidos

### Já implementado

Netscape, validação de campos, escrita atômica, `#HttpOnly_`, domínio, remoções e hot-reload. Há locks por instância/caminho; não descrever o client inteiro como “sem lock”.

### O que ainda pode exigir ajuste

- Escopo completo de path/secure e cookies de mesmo nome: loader ainda tem contrato simplificado.
- Escritores em processos diferentes e aliases por hardlink: proteção entre threads não equivale a lock entre processos.
- ACL Windows: substituição herda permissões do diretório.
- Troca de jar versus request simultâneo: reproduzir com o mesmo client antes de ampliar locks.
- Renovação one-tap: depende de credencial realmente disponível; ausência no navegador não é defeito da extensão comprovado.

### Como fazer

1. Manter modo single-process como contrato atual.
2. Só implementar lock interprocesso se houver esse modo de uso.
3. Se ampliar escopo de cookies, modelar chave por domínio/path/nome e testar read/write/renew juntos.
4. Validar ACL efetiva em diretório de teste Windows.
5. Testar expiração/rejeição/renovação com respostas simuladas e métricas.
6. Não prometer prazo de um dia ou renovação perpétua baseado apenas em data nominal do cookie.

**Aceite:** atualização não ressuscita cookie removido; nenhum valor aparece em log; indisponibilidade de renovação é explicada corretamente.

## 17. P12 — Anexos e mídia

**Estado:** recursos principais implementados; ampliar evidência integrada.

### Como fazer

1. Manter testes de round trip nos três protocolos.
2. Verificar anexo novo depois de tool result e ausência de reenvio de anexo antigo.
3. Testar limite individual/agregado, arquivo inválido e URL que muda de destino.
4. Na mídia de saída, testar URL expirada, download parcial, `b64_json`, apresentação duplicada e ausência de `message_done`.
5. Cruzar mídia com buffer JSON, revisão e recuperação: revisor não deve iniciar geração de mídia como efeito lateral.
6. Preservar controle que impede nudge de regerar mídia pendente.
7. Usar marcador somente no conteúdo para comprovar leitura.
8. Registrar separadamente aceitação, ingestão e leitura.

**Aceite:** sem perda/duplicação, sem reenvio indevido, limites respeitados e falhas representadas sem falso sucesso.

`file_ref` externo, upload público e ampliação de allowlist são escolhas opcionais, não dívida obrigatória desta correção.

## 18. P13 — Scripts, Windows e distribuição

### Como fazer

1. Cobrir com testes subprocessos, timeout e códigos de saída de `watchdog.py`, `stability_monitor.py`, `soak_stability.py` e `bench_latency.py`.
2. Conferir que falha de saúde dá exit code de falha; não aceitar qualquer HTTP 200.
3. Validar inicialização em caminho com espaços/acentos, Python ausente, venv incompleta e porta ocupada.
4. Preservar teste de ANSI na linha de prontidão do Uvicorn.
5. Testar fechamento da janela sem processo filho órfão e sem matar processo alheio.
6. Rodar workflow portátil manualmente quando necessário; testar o artefato em máquina/VM sem Python pré-instalado.
7. Conferir denylist do pacote e ausência de estado local.
8. Preservar decisão de publicação manual: gerar artefato não significa publicar release.
9. Corrigir o comentário “sem DNS” do smoke, que também aceita `localhost`, ou restringir efetivamente ao literal loopback com teste.

**Aceite:** pacote inicia, valida sessão, informa erro claro e encerra corretamente; nenhum segredo incluído.

## 19. P14 — Desempenho e crescimento de estado

**Estado:** notas de latência antigas; medições atuais pendentes.

### Como medir

- TTFT de conteúdo separado do primeiro ping.
- Duração total, percentis p50/p95 e máximo.
- Espera por pool, memória, pendências, tarefas em background e tamanho do estado.
- Chat normal, revisão, JSON, tool round trip, anexo e compactação.
- Sessão fria, quente, retomada após idle e concorrência.

Comparar builds com carga equivalente; poucos outliers do modelo não comprovam regressão do proxy.

Usage é estimativa heurística. Não calibrar divisor como se existisse contagem real do backend sem uma fonte de referência confiável.

**Aceite:** relatório reproduzível com versão, ambiente, configuração e número de amostras. Sem crescimento contínuo inexplicado após rodadas/cancelamentos.

## 20. P15 — Consolidar documentação, configuração e dependências

### Como fazer

1. Atualizar o plano de goals para reconhecer G11 implementado.
2. Atualizar `PENDENCIAS.md` com status atual e links para evidências; preservar histórico.
3. Corrigir `docs/SECURITY.md` onde ainda fala de parcial como conclusão limpa.
4. Atualizar notas de performance para reconhecer buffering de revisão/JSON.
5. Conferir defaults e flags em README EN/PT, código e inicializadores.
6. Definir o que é dependência de execução versus testes; avaliar separar `httpx` se o empacotamento justificar, sem quebrar a bateria.
7. Verificar codificação de arquivos antes de regravação integral; houve histórico de texto misto em `PENDENCIAS.md`.
8. Não apresentar diretório de resultados original como versionado quando não está no repo.
9. Revisar ações de CI e avisos de versões conforme política de manutenção, sem atualizar tudo junto com um fix funcional.
10. Manter uma tabela de conclusão com item, commit, testes, CI, deploy e evidência real.

**Aceite:** nova pessoa consegue identificar o estado atual sem interpretar mensagens antigas contraditórias.

## 21. Funcionalidades opcionais

Estas não bloqueiam a correção do proxy atual:

| ID | Ideia | Condição para começar |
|---|---|---|
| O01 | Cookies em JSON de browser | Demanda real; aplicar mesmas regras do Netscape; PR antigo não foi integrado |
| O02 | Upload público ou `file_ref` externo | Contrato real e necessidade definidos; não inventar endpoint |
| O03 | `pyproject.toml`/pacote instalável | Decisão de distribuição; requirements atual continua utilizável |
| O04 | Multi-worker/distribuído | Redesenhar locks, ledger, pool, cookies e rate limit antes de habilitar |

Outras ampliações, como stop local ou formatos adicionais, precisam de contrato e testes próprios. Não ampliar escopo apenas porque um backend aceitou uma amostra.

## 22. Matriz de testes para executar os ajustes

### Nível A — Local determinístico, sem conta

| Grupo | Cenários mínimos |
|---|---|
| Goals | Válido, inválido, interrompido, invoke em todo resgate, overflow |
| Protocolos | Três APIs × stream on/off × schema quando suportado |
| Heartbeat | Silêncio, eventos contínuos, resgate e cancelamento |
| Persistência | Restart, lock, disco indisponível, corrupção, quarentena falhando |
| Watchdog | Auth tardia, sinal antigo, restart com marcador, pool cheio |
| Tarefas | Recibo, resultado tardio, escrita incerta, omissão de envelope |
| Contexto | Compactação concorrente e prova em histórico longo |

### Nível B — Integração real controlada

1. Saúde pronta e identidade do build.
2. Sonda geral 15 pontos.
3. Chat normal versus revisão: conteúdo, deltas, término e contadores.
4. Tool round trip do executor com efeito inerte verificável.
5. Anexo com marcador no conteúdo.
6. Objetivo real completo no aplicativo.

### Nível C — Carga

1. Dez rodadas da bateria ampliada em diretórios distintos.
2. Trinta minutos com uma conversa.
3. Sessenta minutos com duas conversas e revisão/compactação.
4. Cento e cinquenta minutos para estabilidade prolongada.

Antes da carga, definir orçamento e motivo de parada. Se a sessão expirar, classificar como autenticação; não transformar em diagnóstico de bug do juiz.

### Relatório por execução

```text
ID:
SHA:
Versões Python / Node / cliente:
Modo e rota:
Configuração sanitizada:
Cenário e expectativa:
Resultado:
Avaliações do juiz:
Gerações do backend:
Invokes encaminhados / rejeitados / pendentes:
Pings e deltas de conteúdo:
Validação e fase final:
Efeito do executor verificado:
Tempo total:
Artefatos:
Motivo da falha:
```

## 23. Comandos de referência

Execute a partir da raiz do repositório. Estes comandos não alteram a configuração de produção.

```powershell
$repo = "C:\Users\andrey\Documents\Projeto Padrão\muse-gateway"
$py = "C:\Users\andrey\Documents\Projeto Padrão\.venv\Scripts\python.exe"
Set-Location $repo
git status --short
git rev-parse HEAD
node --version
```

Testes de goals:

```powershell
& $py -m pytest tests/test_review_flag.py tests/test_review_request.py tests/test_goal_review_package.py -q -ra
if ($LASTEXITCODE -ne 0) { throw "Testes de goals falharam" }
```

Persistência, cookies e observabilidade:

```powershell
& $py -m pytest tests/test_response_store.py tests/test_keepalive.py tests/test_metrics.py -q -ra
if ($LASTEXITCODE -ne 0) { throw "Testes de estado/observabilidade falharam" }
```

Suíte:

```powershell
& $py -m pytest tests -q -ra
if ($LASTEXITCODE -ne 0) { throw "Suite completa falhou" }
```

Bateria em pasta própria para preservar a árvore do projeto:

```powershell
$out = Join-Path $env:LOCALAPPDATA ("Temp\opencode\proxy-teste-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $out | Out-Null
Push-Location $out
try {
    & $py "$repo\tests\goal_review\testar.py" $repo
    if ($LASTEXITCODE -ne 0) { throw "Bateria falhou: examine $out" }
}
finally {
    Pop-Location
}
```

Nenhum comando de teste deve imprimir chaves ou conteúdo dos cookies.

## 24. Sequência de implementação para outra pessoa ou agente

### Lote 1 — Garantir base de teste

- Conferir alterações posteriores a `f7c1043`.
- Validar G11 sem repetir a implementação.
- Criar regressões faltantes de G01 e P01.
- Registrar falha antes da correção.

### Lote 2 — Corrigir comportamentos críticos

- G01: política de revisão sem tools em todo caminho.
- G02/G03: validador de contrato e finalização canônica.
- P01: erro operacional SQLite sem recuperação destrutiva.
- Rodar testes dirigidos, bateria e suíte.

### Lote 3 — Recuperação e prontidão

- G04/G05/G06: heartbeat, orçamento e overflow.
- P02/P03: readiness e ciclo de alerta.
- P04/P05: transporte e integração de tarefa.

### Lote 4 — Contexto e compatibilidade

- G07/G08/G09: evidência, identificação e telemetria.
- P06/P07: pool e compactação.
- P08/P09: contratos de API e diagnóstico geral.

### Lote 5 — Provar no ambiente real

- G10: aplicativo completo e carga.
- P10: restauração isolada.
- P12/P13/P14: anexos, Windows e desempenho.
- P15/G12: reconciliar documentação com os resultados.

Em cada lote:

1. Não sobrescrever trabalho existente.
2. Não alterar expectativa de teste só para passar.
3. Não remover o PNG não rastreado.
4. Não apagar ledger, histórico ou cookies para esconder falha.
5. Commitar somente arquivos relacionados.
6. Acompanhar CI pelo SHA completo.
7. Para mudanças de código, deployar somente pelo procedimento autorizado.
8. Registrar resultados reais e o que continua pendente.

## 25. Deploy e retorno seguro

**Procedimento autorizado**, com diretório de trabalho do repositório:

```powershell
Set-Location $repo
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\andrey\AppData\Local\Temp\opencode\deploy75.ps1"
if ($LASTEXITCODE -ne 0) { throw "Deploy falhou" }
```

Até P02 ser corrigido, `DEPLOY_OK healthz=200` precisa de conferência adicional do corpo `ok=true` e da sonda.

```powershell
& $py "C:\Users\andrey\Documents\Projeto Padrão\bateria\sonda.py" --executar --contrato --arquivo-chave "$repo\gateway-api-key.txt"
if ($LASTEXITCODE -ne 0) { throw "Sonda falhou" }
```

Depois:

- conferir SHA do código e identidade do processo;
- validar revisão real e executor normal;
- guardar relatório fora da árvore versionada;
- restaurar configuração alterada pelo teste;
- não publicar release automaticamente.

Se houver regressão, preservar primeiro o estado posterior ao teste. Restaurar código não é o mesmo que voltar ledger/cookies/banco para um momento anterior.

Mudança apenas documental não exige reiniciar o serviço.

## 26. Critérios finais de conclusão

- [ ] Todas as pernas de revisão bloqueiam ferramentas e resolvem invokes residuais.
- [ ] Veredito validado pelo contrato correto e resultado canônico nas três APIs.
- [ ] Pings periódicos com atividade contínua do backend.
- [ ] Orçamento de geração demonstrado, sem replay de efeitos.
- [ ] Overflow e truncamento nunca confundidos com sucesso.
- [ ] Evidência preservada em contexto longo e compactação.
- [ ] Readiness exige backend utilizável.
- [ ] Watchdog classifica e limpa alertas corretamente.
- [ ] Erro transitório de SQLite preserva o banco.
- [ ] Ledger integrado ao executor usado, ou limitação explicitada.
- [ ] Identidades concorrentes e pool não cruzam resultados.
- [ ] Contratos SDK/erros exercitados nas três APIs.
- [ ] Goals reais e carga longa têm artefatos verificáveis.
- [ ] Backup restaurado em ensaio isolado.
- [ ] CI executa a bateria obrigatória e preserva diagnóstico de falha.
- [ ] Documentação e relatório identificam commits, testes e limites reais.

**Primeiro passo recomendado para o teste solicitado:** ~~usar uma cópia isolada, validar G11 e reproduzir invoke durante nudge da rodada nova/JSON rescue~~ — FEITO nesta rodada (G11 validado com Node ausente/skip; invoke no nudge/resgate coberto pela bateria 95/0 do `6a919a6`; recuperação SQLite com `OperationalError` em banco temporário implementada e testada — P01). Restam as pendências operacionais da tabela acima: 12.3/12.4 (app real e carga), P05–P07 (consumidor/capacidade), P10 (ensaio de restauração), P14 (medições) e a conferência de CI após push.
