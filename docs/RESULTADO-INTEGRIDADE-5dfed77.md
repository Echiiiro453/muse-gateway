# Resultado da integridade do goal-review — revisão após `5dfed77` (22/12/2026)

Relatório de fechamento da rodada de correção "aprovações indevidas no
`/goal`". Complementa [VALIDACAO-5dfed77.md](VALIDACAO-5dfed77.md) (backup/
restore A01–A09) e o histórico de [PENDENCIAS.md](PENDENCIAS.md). Estados
usados: **corrigido e testado**, **já atendido com prova**, **pendente**,
**bloqueado**. Nenhum item desta rodada terminou bloqueado.

## 1. Identidade e ambiente

| Item | Valor |
|---|---|
| Base (HEAD, sem commits nesta rodada) | `5dfed77375689835f92c9491744b710463ac3591` |
| Workspace | `C:\Users\andrey\Documents\Projeto Padrão\muse-gateway` |
| Sistema | Windows (win32), PowerShell |
| Interpretador | `C:\Users\andrey\Documents\Projeto Padrão\.venv\Scripts\python.exe` — Python 3.12.10 |
| Node (juiz de referência) | v26.13.1 |
| pytest | `-p no:cacheprovider` em todos os comandos |
| Alterações anteriores do operador | preservadas (sem checkout, sem descarte) |
| PNG e plano não rastreados preexistentes | intocados; SHA-256 do PNG registrado em VALIDACAO-5dfed77.md |

Fronteiras respeitadas: sem push/deploy/publicação, sem reinício do serviço
em uso, sem alteração de permissões/contas/configuração; somente clientes
simulados, estado temporário e dados sintéticos nos testes.

## 2. Escopo por parte (delegação e arquivos)

| Parte | Escopo | Arquivos alterados/criados | Testes |
|---|---|---|---|
| A | Veredito vinculado à tentativa: `status` terminal (`failed`/`cancelled`/`canceled`/`interrupted`), status AUSENTE e truncamento nunca concluem goal; recuperação limpa decide por si | `server.py` (`_review_verdict_calc`, `_review_verdict_final`, pernas de continuação e rodada nova: `status_do_entregavel`, `best_status`, `_json_finalize` com `review_status`/`review_truncated`) | `tests/test_review_verdict_binding.py` (9 unitários + 7 E2E de estado) |
| B | Decisão só de nível superior: array/aninhado nunca é veredito; campos decisórios duplicados na raiz invalidam; conflito não decidido por ordem; cauda acima de `_JSON_EXTRACT_MAX_CHARS` é fail-closed | `server.py` (`_scan_vereditos_top_level`, `_json_root_com_dups`, `_review_juiz_aceitaria`, guardas do consumidor) | idem (8 unitários) + sonda casos `vetor`/`aninhado`/`campo_repetido`/`janela`/`opostos_*` |
| C | Orçamento único: início, retry vazio, nudge/continuação e resgate JSON compartilham `_REVIEW_GEN_BUDGET=2`; após invoke rejeitado nenhuma geração nova (inclusive resgate) | `server.py` (`_json_finalize` com `review_bloqueado`/`review_ger`; chamadores passam `review_ger`) | idem (5 E2E de orçamento/invoke) + sonda casos `orcamento_*`/`invoke` |
| D | Prova de recuperação: compactação parcial/completa, ciclo de vida de sessões, ensaio longo, adaptadores | somente testes: `tests/test_compaction_scenarios.py`, `tests/test_sessao_longa_ensaio.py` (novos) | 53 passed (`...scenarios + ...ensaio + test_compaction_isolation.py`) |
| E | Backup/restore: colisão de nome, publicação atômica, rollback com diário | `scripts/backup_state.py`, `tests/test_backup_restore.py`, `tests/test_backup_security.py:911` (patch de `os.rename`) | 135 passed, 1 skipped (`test_backup_restore + test_backup_security + test_backup_review_adversarial + test_scripts_exit`) |
| Integração | Único responsável pelas partes A/B/C em `server.py` (orquestrador); D e E independentes | — | — |

Testes permanentes novos de A/B/C: `tests/test_review_verdict_binding.py`
(27 testes) e integração da sonda ao pytest:
`tests/test_goal_review_sonda.py` (1 teste, subprocesso isolado com
`cwd` temporário, caminhos absolutos, prazo finito de 900 s, exigência de
exit code 0 e resumo completo; linhas `FALHA` entram na mensagem de erro).

## 3. Comandos executados e códigos de saída (árvore final)

| Comando (interpreter do venv no lugar de `python`) | Resultado | Exit |
|---|---|---|
| `python -B tests/goal_review/sonda_integridade.py` | `CASOS 120 FALHAS 0` | 0 |
| `python -B -m pytest -q tests/test_goal_review_package.py` | 3 passed | 0 |
| `python -B -m pytest -q tests/test_review_verdict_binding.py` | 27 passed | 0 |
| `python -B -m pytest -q tests/test_goal_review_sonda.py` | 1 passed | 0 |
| `python -B -m pytest -q tests/test_review_request.py tests/test_review_overflow.py tests/test_review_lifecycle.py tests/test_compaction_isolation.py tests/test_turn_policy.py tests/test_task_guard_flow.py tests/test_backup_restore.py` | 180 passed | 0 |
| `python -B -m pytest -q tests/test_json_calls_overflow.py` | 10 passed | 0 |
| `python -B -m pytest -q tests/test_review_request.py tests/test_review_overflow.py tests/test_review_lifecycle.py tests/test_review_flag.py` | 99 passed | 0 |
| `python -B -m pytest -q -ra tests` | **1485 passed, 4 skipped** | 0 |
| `git diff --check` | sem erros de espaço | 0 |
| `git diff --stat` | 8 rastreados alterados: server.py, scripts/backup_state.py, tests (backup/lifecycle/request), README, docs | 0 |
| `git status --short` | alterações locais + não rastreados novos (listados na seção 8) | 0 |

Evidências salvas: `docs/sonda-antes.txt`, `docs/sonda-depois-final.txt`,
`docs/suite-antes.txt`, `docs/suite-depois-final.txt`
(`docs/sonda-depois-tentativa1.txt` e `docs/suite-depois-tentativa1.txt`
registram a passagem intermediária).

## 4. Sonda de integridade — antes/depois

| Momento | Resultado | Exit |
|---|---|---|
| Antes de qualquer edição funcional | `CASOS 120 FALHAS 78` | 1 |
| Depois (árvore final) | **`CASOS 120 FALHAS 0`** | 0 |

Grupos que falharam antes e passam depois: `done_failed/cancelled/canceled/interrupted`
(6 variantes formato×stream cada), `recuperacao_falhou`, `resgate_falhou`
(obj/schema), `opostos_cd/dc` (obj/schema), `vetor`, `aninhado`,
`campo_repetido`, `janela` (todas), `orcamento_vazio/corte` (3 gerações em
obj/schema) e `invoke` (2 gerações em obj/schema). A sonda não teve
expectativas alteradas. Casos já corretos antes (`done_limpo`,
`continue_limpo`, `cerca`, `equivalentes`, `retomada`, `resgate_falhou` e
`opostos_*` em base) continuam passando — contratos preservados.

## 5. Suíte completa — antes/depois e skips

| Momento | Resultado |
|---|---|
| Antes (`docs/suite-antes.txt`) | 6 failed, 1417 passed, 4 skipped (exit 1) |
| Depois (`docs/suite-depois-final.txt`) | **1485 passed, 4 skipped** (exit 0) |

As 6 falhas iniciais eram todas de overflow com tool calls
(`test_finalize_rescue_calls_overflow_counts_once[False/True]`,
`test_engine_calls_preserved_and_overflow_visible[False/True]`,
`test_adapter_does_not_suppress_tool_call_for_overflow[False/True-anthropic]`):
`_json_finalize` retornava em `rescue["calls"]` antes de tratar
`rescue["overflow"]`, os caminhos do motor não propagavam overflow com
calls e o adaptador Anthropic priorizava `max_tokens` sobre `tool_use`.
Corrigido (contagem única de overflow, calls preservadas,
`stop_reason="tool_use"` vence `max_tokens`) e coberto por
`tests/test_json_calls_overflow.py` (10 passed).

Os 4 skips são os mesmos do baseline e todos de capacidade do Windows:
`test_backup_security.py:234`, `test_keepalive.py:751`,
`test_presence.py:117`, `test_probe_attachment_acceptance.py:384`
(symlink/ACL POSIX indisponíveis neste ambiente).

## 6. Segunda revisão independente (subagente de revisão)

Veredito: **SEM BLOQUEANTES**. Contratos verificados item a item
(`review_failed_status`/`review_cancelled_status`, `two_objects`, overflow
com contagem única, orçamento/invoke, extração genérica fora de revisão,
backup/restore): OK.

Achados não-bloqueantes e desfecho:

1. **Corrigido nesta rodada** — em revisão com `json_object`/`json_schema`,
   veredito válido seguido de `{}`/objeto sem contrato perdia a decisão
   (a extração genérica escolhe o fechamento mais tardio e devolvia o
   ruído). Falha fechada (juiz pausava), mas violava o contrato "válido
   seguido de `{}` é aceito". Correção: o span extraído só é entregue se
   ele MESMO satisfaz o contrato (`_review_valida_objeto`), tanto na
   entrega principal quanto no resgate
   (`server.py`, `_json_finalize`). Regressão coberta por 4 testes novos
   em `test_review_verdict_binding.py` (incl. `next_step` duplicado
   sozinho).
2. Aceito como limitação — `stack.clear()` ao exceder 512 níveis em
   `_scan_vereditos_top_level` pode promover objeto interno a "nível
   superior" em texto adversarial com 512+ abre-chaves; exige
   fechamento balanceado para ter efeito no consumidor.
3. Aceito como limitação — janela TOCTOU no rollback de destino novo
   (`bak is None`): arquivo criado por outro processo entre o preflight e
   o rollback seria removido sem checagem de identidade; o cabeçalho do
   script já declara operação check-then-use sem lock global.
4. Aceito como limitação — `recuperacao.json` cobre substituições
   (`originais`), não `principal_movido`/criações novas; nesse caso o
   diretório inteiro já está no destino e não há cópia a reconciliar.

Lacuna de cobertura apontada e fechada: cenário `DONE + "\n{}"` sob
`json_object` (testes E2E novos); delta de `review_overflow` continua
coberto pela sonda (casos de overflow exigem nota sem JSON).

## 7. Isolamento de testes descoberto pelo conjunto exigido

`tests/conftest.py` fixa `MUSE_RESPONSES_DB` global por processo; quando
testes de revisão/compactação rodam antes e criam esse banco no temp,
`cmd_backup` o incluía como externo e o restore publicava arquivos além
dos sintéticos — `test_falha_segundo_movimento_destino_novo_retry_limpo`
e `test_falha_segundo_movimento_force_preserva_originais` falhavam na
ordem do conjunto exigido (passavam isolados e na suíte alfabética).
Corrigido no helper `_backup_tres_arquivos` (hermético: `delenv` via
monkeypatch; os 3 chamadores passam `monkeypatch`). Defeito de higiene de
teste pré-existente (conftest de 16/12), não de produção; sem mudança de
expectativa — o zip sintético volta a ter exatamente a/b/c.txt.

## 8. Estado de entrega

| Item | Estado |
|---|---|
| A — estado terminal/truncado nunca conclui; recuperação limpa decide por si | corrigido e testado |
| B — decisão só de nível superior; dups invalidam; conflito sem ordem | corrigido e testado |
| C — orçamento único 2 gerações; invoke rejeitado bloqueia resgate | corrigido e testado |
| Overflow com tool calls (6 falhas da suíte) | corrigido e testado |
| Sonda `CASOS 120 FALHAS 0` integrada ao pytest | corrigido e testado |
| D — compactação/sessões/adaptadores com prova | já atendido com prova |
| E — colisão/publicação/rollback de backup | corrigido e testado |
| Isolamento `MUSE_RESPONSES_DB` no backup sintético | corrigido e testado |
| Contratos históricos (two_objects, ERR, cercas, retomada, budget_nudge_cap) | já atendido com prova (bateria 3 passed + 180 passed) |
| Push/CI/deploy, conta real, carga 30/60/150 min, concorrência real, consumidor real de `gateway_task` | pendente (fora desta execução, proibidos pela tarefa) |
| Bloqueios | nenhum |

## 9. Limitações declaradas

- Partes D: troca de prefixo estável ou compactação completa muda
  `compute_conv_key` e isola o ledger por desenho; TTL, troca de `sid`,
  reinício e LRU não reinjetam prova antiga; TTFT/vazão e 30/60/150 min
  reais não medidos (conta real, fora do escopo).
- Parte E: queda abrupta/energia entre syscalls não simulada (sem
  promessa de durabilidade sem `fsync` do diário); publicação sem
  sobrescrita depende de hardlink no volume de saída; rollback `--force`
  é arquivo a arquivo, não transação atômica; proteção symlink/junction é
  check-then-use.
- Revisão: limitações 2–4 da seção 6 (não-bloqueantes, aceitas e
  registradas); detecção de pedido de revisão continua por marcador
  (`_review_request`), fragilidade já documentada em rodadas anteriores.
- Testes ASGI usam motor/aplicação reais com backend simulado; "E2E real"
  não significa conta Muse real. O SHA do disco não identifica o processo
  em execução.

## 10. Arquivos da entrega

Rastreados alterados: `server.py`, `scripts/backup_state.py`,
`tests/test_backup_restore.py`, `tests/test_review_lifecycle.py`,
`tests/test_review_request.py`, `README.md`, `docs/PENDENCIAS.md`,
`docs/PLANO-GERAL-PROXY.md` (este último e PENDENCIAS com erratas
preexistentes da rodada `5dfed77`, histórico preservado).

Não rastreados novos desta rodada: `tests/test_review_verdict_binding.py`,
`tests/test_goal_review_sonda.py`, `tests/goal_review/sonda_integridade.py`
(preexistente do pacote, agora integrado ao pytest), `tests/test_compaction_scenarios.py`,
`tests/test_sessao_longa_ensaio.py`, `tests/test_json_calls_overflow.py`,
`tests/test_backup_security.py`, `tests/test_backup_review_adversarial.py`,
`tests/test_review_adversarial_independent.py`, `docs/BACKUP-RESTORE.md`,
`docs/VALIDACAO-5dfed77.md`, `docs/PLANO-REVISAO-CORRECAO-5dfed77.md`,
`docs/sonda-*.txt`, `docs/suite-*.txt`. Diagnósticos temporários
(`tests/goal_review/diag_casos.py`, `tests/diag_overflow.py`) foram
removidos. `Captura de tela 2026-12-16 002439.png` é trabalho do usuário,
fora do escopo.
