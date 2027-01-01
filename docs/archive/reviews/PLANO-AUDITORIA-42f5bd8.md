# PLANO — O que falta após a auditoria do Autopilot (commit 42f5bd8)

Data: 22/12/2026 · Base auditada: `42f5bd854fe58e473703a03e8ee96956b7dce23b` (push concluído, CI verde 8/8, run `51077452071`)
Auditoria independente: 3 fatias (R1, R2, R3/R4) executadas por auditores separados + validação executável local (suíte 1283 passed / 3 skipped, bateria de goals 100 verificações / 0 divergências, harness `audit-autopilot-30abacc.py` com os 4 flips confirmados).

## Sumário executivo

| Achado do autopilot | Veredito da auditoria | Falta algo? |
|---|---|---|
| R1 — overflow por tentativa | **Fechado** | Só telemetria (P6) e cobertura de teste (P7) |
| R2 — backup SQLite unificado p/ externo | **Fechado** | Bordas residuais (P5) |
| R3 — ledger de evidências por sha256 | **Fechado no núcleo** | Expulsão silenciosa + recência (P3) |
| R4 — ciclo de vida TTL/sid | **PARCIAL — bug reproduzido** | `sid=None` não expira + fallback legado inseguro (P1/P2) |

**Produção ainda roda `4e215f1`.** O deploy do `42f5bd8` é pendente de ordem explícita (script autorizado: `C:\Users\andrey\AppData\Local\Temp\opencode\deploy75.ps1`).

**Ordem de execução recomendada:** P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8. P1 e P2 são bug real; P3 é perda silenciosa de evidência; P4 é dívida documental; P5/P6 são bordas; P7/P8 endurecem cobertura e processo.

---

## P1 — Alto: evidência `sid=None` sobrevive ao TTL (bug reproduzido)

### Problema

O ciclo de vida das evidências só funciona para ledger **ligado a um sid**. Mas o registro da evidência acontece **antes** da abertura da sessão da rodada:

- Registro: `server.py:5490-5494`
- Abertura da sessão: a partir de `server.py:6208`

Se o ledger é criado nesse intervalo, ele fica com `sid=None` e:

1. `_expire_stale_conv` (`server.py:1244-1246`) retorna cedo quando não há entrada de sessão (ou ela não tem `sid`) — **o TTL nunca toca esse ledger**;
2. A injeção (`server.py:2581-2585`) injeta ledger `sid=None` **sem conferir sessão**;
3. No próximo registro, os itens `sid=None` são **adotados** pelo sid atual (`server.py:2534-2536`) — a evidência antiga, sem instância, ressuscita em uma execução nova com o mesmo prefixo, mesmo muito depois do TTL.

Reprodução do auditor (in-memory):

```text
unbound_after_expire_injects = True
{'c1': {'sid': None, 'itens': ['VELHA_NAO_LIGADA']}}
```

É o mesmo defeito de fundo do R4 original, restrito ao estado não ligado. **Este é o único bug ativo restante da rodada.**

### Como corrigir

1. **Registrar o sid junto**: mover (ou duplicar) o registro de evidência para depois da resolução do sid da rodada, OU preencher o ledger com o sid assim que a sessão abrir (atualização em `state["evidencias"][conv_key]["sid"] = sid`). O caminho mínimo: quando a sessão abrir e o registro existir com `sid=None`, ligar imediatamente.
2. **Expirar não ligado com idade**: adicionar `ultimo_ts` (time.monotonic) na entrada do ledger e, no `_expire_stale_conv` (ou no mesmo passe de expiração), remover entradas `sid=None` cuja idade exceda o TTL de sessão. Não depender da sessão para expirar o que não tem sessão.
3. **Não injetar não ligado**: na injeção (`server.py:2581-2585`), exigir `sid` não nulo **e** sessão existente com esse sid. Entrada `sid=None` vira "sem evidência" + log/contador (ex.: `review_evidencia_nao_ligada`).
4. **Não adotar legado**: no registro (`server.py:2534-2536`), descartar itens da entrada `sid=None` anterior em vez de fundi-los com o sid atual.

### Testes obrigatórios (`tests/test_review_lifecycle.py`)

- Registrar evidência → `_expire_stale_conv` sem sessão → montar prompt: **prompt limpo**.
- Registrar evidência com `sid=None` → abrir sessão → abrir rodada: evidência antiga **não** aparece (foi descartada ou foi ligada e expirou junto — escolher o comportamento e testar).
- Entrada `sid=None` mais velha que o TTL → expirada no próximo passe de expiração.
- Integração ASGI: request real cujo registro precede a abertura da sessão.

### Aceite

- Reprodução acima inverte: `unbound_after_expire_injects = False`.
- Harness (`audit-autopilot-30abacc.py`) mantém o flip `evidence_after_session_expiry.old_evidence_retained: false` **e** cobre o caminho `sid=None`.

---

## P2 — Alto: fallback de formato legado (lista pura) é uma via de ressurreição

### Problema

A normalização aceita ledger legado em **lista pura** e vira `sid=None` (`server.py:2492-2493`). Como evidências são **in-memory** (não persistidas — `_save_sessions` só grava `state["sessions"]`, `server.py:1165-1175`), esse fallback **nunca é necessário**: não existe fonte legítima de ledger em lista no disco. Ele só cria a via de adoção insegura descrita em P1 (combinado: `{"c2": ["LEGADO_VELHO"]}` + sessão `sid-B` → injeção e adoção por `sid-B`).

### Como corrigir

1. Remover o branch da lista pura (`server.py:2492-2493`): estrutura sem `sid`/`itens` é **inválida** — loga e descarta a entrada.
2. Se quiser manter compatibilidade de leitura defensiva, aplicar imediatamente as regras de `sid=None` do P1 (não injeta, não adota, expira por idade) — nunca adoptar itens legados.

### Testes

- Estado sintético `{"c2": ["LEGADO_VELHO"]}` + sessão `sid-B` → prompt **sem** `LEGADO_VELHO`; registrar `NOVO` → estado contém apenas `NOVO` ligado a `sid-B`.
- Nenhum teste existente depende da lista pura (conferido na auditoria — os 60 testes de lifecycle/request passam sem esse caminho).

### Aceite

- Formato legado não é adotado nem injetado; docs do ledger (docstring + prompt) declaram a estrutura única `{"sid", "itens"}`.

---

## P3 — Médio: expulsão silenciosa e recência no ledger (R3 — bordas)

### Problema

Limites: 8 itens/conversa, 2.000 chars/item, 32 conversas (`server.py:2452-2454`). Ao exceder:

- Itens: sai o **mais antigo** (`server.py:2554-2555`);
- Conversas: sai a menos recentemente **registrada** (`server.py:2558-2561`).

Gaps reproduzidos:

1. **Juiz não é avisado**: com 10 itens, o prompt contém só `ev2`–`ev9`, sem contagem de omissão. Se a conversa inteira é expulsa pelo LRU, o juiz recebe prompt sem ledger **e sem declaração de ausência** — a auditoria anterior exigia "marcar truncamento e retenção limitada, evitando apresentar fragmentos como prova completa"; a retenção está declarada no cabeçalho (`server.py:2590-2596`), mas a **expulsão concreta** não.
2. **Recência**: reemitir um item idêntico não atualiza sua posição (identidade em `server.py:2547-2552` ignora itens já presentes). Reprodução: registrar `CRITICA`, 7 itens, reemitir `CRITICA`, +1 → `CRITICA` é expulsa apesar de reobservada há pouco. O cabeçalho promete "only the most recent items" (`server.py:2593-2595`) — é recência de **primeira inserção**, não de última observação.
3. **Injeção não toca recência**: conversa em revisão ativa pode ser expulsa por registros de outras 32.
4. **Registro vazio**: lista só com textos vazios/inválidos ainda cria/atualiza a entrada e pode expulsar outra conversa (criação/touch LRU ocorrem antes/depois do filtro, `server.py:2524-2561`).

### Como corrigir

1. **Divulgação de omissão**: o cabeçalho do prompt deve informar quando houve expulsão nesta conversa e quantos itens foram omitidos (ex.: `itens omitidos por limite: N`). Se a conversa foi expulsa por LRU, o prompt deve conter a declaração "sem evidências anteriores disponíveis" — distinguir "nunca houve" de "houve e descartou".
2. **Recência por reemissão**: reemissão de item idêntico move o item para o fim (refresh da posição) OU registra contador de observações com timestamp — escolher e **documentar no cabeçalho do prompt**. A auditoria aceita política explícita; o que não pode é o prompt prometer "most recent" com semântica de primeira inserção.
3. **Recência por injeção**: injetar o ledger conta como uso — atualiza a posição LRU da conversa.
4. **Registro sem itens válidos**: não cria entrada nova nem toca LRU (retorna cedo).

### Testes (`tests/test_review_request.py`)

- 10 itens → prompt contém aviso de N omitidos; expulsão de conversa inteira → prompt declara ausência.
- Reemissão idêntica + teto → item reemitido sobrevive.
- Injeção mantém conversa viva no LRU.
- Registro de itens vazios → sem entrada nova, sem expulsão de terceiros.

### Aceite

- Nenhum cenário em que o juiz leia o prompt sem saber que evidência existente foi omitida.

---

## P4 — Documentação: alegações ainda mais fortes que a evidência

Reconciliar **com o código já implementado**, sem prometer o que P1–P3 ainda não entregam:

1. **`docs/PENDENCIAS.md:1828`** — título "R1-R4 corrigidos": trocar para "R1-R3 corrigidos; R4 parcial (sid=None e legado pendentes — ver PLANO-AUDITORIA-42f5bd8)". Revisar após P1/P2.
2. **`docs/PLANO-GERAL-PROXY.md:182` (G07)** — afirma que o ledger reenvia evidência em contexto "longo/compactado" e que `evidence_after_compaction` "prova a retenção". Qualificar: retenção provada **apenas** para mesma `conv_key` + mesmo sid; teto de 8 itens; expulsão silenciosa (até P3); restart recomeça vazio. O teste `tests/goal_review/testar.py:238-242` só remove mensagens não-user/system, preservando o prefixo que define a chave.
3. **`docs/PENDENCIAS.md:1870-1879` (R3)** — "sha256 do texto integral" → "sha256 do item armazenado (o marcador de truncamento embute o sha256 do original, separando textos que diferem além do corte)".
4. **`docs/PENDENCIAS.md:1778-1787` (A5)** — acrescentar os limites: 8 itens/2.000 chars/32 conversas, recência de primeira inserção (até P3), restart vazio.

As frases antigas ("todos os pontos de overflow corrigidos", "fail-safe", "backup exclui codigo") já estão só na nota meta de reconciliação (`PENDENCIAS.md:1895-1902`) — não são alegações vigentes. **Manter assim.**

### Aceite

- Nenhuma frase no repo que declare corrigido o que o código não cobre; cada ressalva aponta o item deste plano.

---

## P5 — Menor: bordas residuais do backup (R2)

Auditoria confirmou o núcleo fechado (WAL externo preservado; teste `test_backup_db_externo_wal_preserva_dados_commitados` reproduz a falha original com `wal_autocheckpoint=0`, checkpoint TRUNCATE, linha só no `-wal`, conexão aberta durante o backup → `restored_rows == 1`). Bordas, em ordem:

1. **`MUSE_RESPONSES_DB` ausente → `ok=true` silencioso**: externo inexistente é pulado (`scripts/backup_state.py:468-469`). Corrigir: se o papel é `MUSE_RESPONSES_DB` (configuração explícita de serviço), ausência do arquivo deve virar **aviso destacado no JSON de saída** (ex.: `avisos: ["MUSE_RESPONSES_DB inexistente: <nome>"]`) — não falhar (operador pode ter movido de propósito), mas nunca sucesso mudado.
2. **Externo raw com papel de db → `ok=true` sem destaque**: modo `raw` (incl. arquivo de 0 bytes) já é registrado honestamente em `externos[].modo` (`:484-486`, fallback em `:248-254`), mas a saída não destaca. Mesmo tratamento do item 1: aviso quando `papel=MUSE_RESPONSES_DB` e `modo=raw`.
3. **Sidecars de externo em raw não viajam** (`:496-504` remove, ninguém adiciona): em modo raw, incluir `-wal`/`-shm` do externo como evidência, como já acontece com internos em raw. O comentário "internos E externos" ali está errado para esse caso — corrigir o comentário junto.
4. **Restore não recoloca externo fora do nome canônico**: restore escreve em `<into>/<nome>` e a saída não menciona `externos` — com `MUSE_RESPONSES_DB` apontando nome diferente de `responses_store.db`, o serviço restaurado não acha o db sem reconfig manual. Corrigir: emitir na saída do restore a lista `externos` (arquivo/origem/papel) com instrução de reapontamento; opcionalmente restaurar de volta para a origem com `--restaurar-externos-na-origem` (off por default, segurança).
5. **Exclusão de código case-sensitive e por nome** (`ENTRADAS_FORA_RAIZ:437`, `_e_codigo_raiz:176-188`): num FS case-insensitive, `Docs/`/`TESTS/`/`dockerfile` escapam; código aninhado (`sub/server.py`) entra; estado legítimo com cara de código (`.md`/`.toml`/`requirements*.txt` na raiz) sai. Corrigir mínimo: comparar nomes com `casefold()`; documentar o trade-off do docstring com exemplos do que sai e o que fica.
6. **`--verify` não valida `sqlite_linhas`/`quick_check`** (só checksum): decidir conscientemente e documentar; se validar, cuidado com `null` para tabelas > 200.000 linhas (`row_counts_omitidas`) — `null == null` passa mesmo com variação grande acima do limiar (cegueira conhecida e documentada).
7. **Restore extrai antes de validar linhas**: na recusa os arquivos ficam no destino e retry sem `--force` é bloqueado por "destino nao vazio". Corrigir: em recusa de divergência de linhas, limpar o destino criado pela tentativa (ou extrair para diretório temporário e mover só após todas as validações).
8. **`ValueError` de ilegível/contagem sai como traceback** (`main()` não captura): envolver `cmd_backup`/`cmd_restore` e imprimir `{"ok": false, "erro": ...}` como os outros erros; exit code ≠ 0 já está correto.

### Testes

- `MUSE_RESPONSES_DB` apontando caminho inexistente → backup exit 0 + aviso no JSON; papel destacado.
- Externo raw (texto com nome `.db`) + papel de db → aviso; sidecars em raw incluídos.
- Colisão de caixa no Windows (interno `Outro.db` × externo `outro.db`) → comportamento definido (recusar externo com aviso) e testado.
- Restore com divergência de linhas → destino limpo após recusa; retry limpo funciona.
- Exclusão: `Docs/`, `dockerfile` não escapam; `sub/server.py` coberto ou documentado.

---

## P6 — Menor: telemetria de overflow (R1 — resíduos, nenhum conclui goal indevidamente)

Auditoria confirmou o R1 fechado (taint por tentativa nas duas pernas — `server.py:5607/5684/5697/5714/5799/5860-5861/5876/5881-5892` e `6284-6288/6365/6373/6382/6522/6587/6605-6615`; taint final em `6090-6092/6166-6168/6796-6797/6863-6865`; adaptadores em `7353/7420-7422`, `8200-8201/8281-8282`, `_mark_responses_truncated:7793-7803` chamado em `8028/8087-8096`; contador único via `_review_verdict_final:2346-2353`). Resíduos:

1. **Resgate JSON que estoura o teto** (`server.py:3262-3269`): entrega a `base` original completa com `json_unsatisfied`, sem `truncated`/`review_overflow` e finish pode sair `stop`. O overflow do resgate não aparece em finish nem no contador. Corrigir: setar `review_overflow` (e incrementar) quando o resgate estoura, mesmo entregando a base completa; ou documentar explicitamente que resgate com overflow devolve a base e não conta.
2. **`entregue` vazio pós-reann** (`server.py:6129-6133`): veredito pulado, contador não incrementa, finish `stop` com texto vazio. Corrigir: registrar no contador/log um estado distinto (ex.: `review_vazio_pos_reann`) para telemetria honesta; finish pode continuar `stop`.
3. **`pick_best`/legacy preferem attempt overflow longo a limpo curto** (empate de score por comprimento; `muse/turn_policy.py:486-500`): fail-closed (nota sai, juiz pausa) — custa só disponibilidade. Decidir: penalizar score de attempts com overflow para preferir recuperação limpa quando existir.

---

## P7 — Cobertura de testes (gaps confirmados, código OK)

1. **`tests/test_review_overflow.py`**: os 6 testes de adaptador usam `run_chat_round` fake (provam o consumidor, não o produtor); só OpenAI stream é ponta a ponta. Adicionar: Anthropic e `/v1/responses` ponta a ponta com motor real; `json_object` + overflow; resgate JSON estourando (acompanha P6.1); duas tentativas de nudge competindo (limpo curto × overflow longo); modos skip/suffix explícitos; empate de score com overflow vencendo por comprimento.
2. **`tests/test_review_request.py`**: alguns testes restauram `evidencias` mas não isolam `sessions` — sid lido depende do estado global prévio. Corrigir fixture para isolar ambos.
3. **`test_review_lifecycle.py`**: asserção explícita de que `_save_sessions` exclui evidências (persistência acidental — hoje OK por leitura de código, `server.py:1153-1175`); integração ASGI do caminho registrar-antes-de-abrir-sessão (acompanha P1).
4. **`tests/test_backup_restore.py`**: bordas do P5 (não-SQLite em raw, dedup dentro do state dir, colisão `externo/`, nome ≠ canônico, tabela acima do limiar 200k).

---

## P8 — Pendências operacionais (fora de código, exigem conta real)

- Carga real 30/60/150 min com TTFT/throughput medidos (baseline atual é overhead próprio com backend simulado).
- Consumidor real do envelope `gateway_task`.
- Capacidade/concorrência com conta real.
- Nuance de hardening: troca de chave após compactação **completa** do cliente no cenário de evidência (o ciclo TTL/sid já coberto).
- Observação do auditor R2: uma sonda extra ficou em `C:\Users\andrey\AppData\Local\Temp\opencode\audit_r2_probe.py` (Temp, sem segredos) — pode apagar.

---

## Roteiro de validação (após implementar P1–P4)

```powershell
# dentro de C:\Users\andrey\Documents\Projeto Padrão\muse-gateway
& "..\.venv\Scripts\python.exe" -m pytest tests -q -ra          # suíte completa (esperado: 1283+N passed, 3 skipped)
& "..\.venv\Scripts\python.exe" tests\goal_review\testar.py .   # bateria: 100 verificações, 0 divergências
Remove-Item execucoes.json -ErrorAction SilentlyContinue        # resíduo da bateria na raiz
& "..\.venv\Scripts\python.exe" C:\Users\andrey\AppData\Local\Temp\opencode\audit-autopilot-30abacc.py  # flips R1-R4 mantidos
git diff --check                                                # whitespace
git add seletivo (preservar "Captura de tela 2026-12-16 002439.png" não rastreado)
git commit + git push origin main                               # aguardar CI verde no SHA final
```

Deploy (só com CI verde e por ordem explícita):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\andrey\AppData\Local\Temp\opencode\deploy75.ps1
# critério: DEPLOY_OK readyz=200; processo novo na 18081; sonda pós-deploy ok=true
```

## Regras da casa (aplicar em toda rodada)

- Não mascarar expectativas de teste para passar; corrigir a causa.
- `git add` seletivo; nunca commitar o PNG protegido nem artefatos (`execucoes*.json`, `smoke-review.json`).
- Nunca imprimir cookies/chaves/valores de sessão; saídas de backup/restore mostram nomes, nunca conteúdo.
- Publicação de release continua decisão manual; deploy só pelo script autorizado.
- Relatórios finais declaram pendências explicitamente — não vender "correção total" enquanto P1 existir.
