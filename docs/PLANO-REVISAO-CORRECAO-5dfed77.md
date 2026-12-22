# Plano de revisão, correção e validação após `5dfed77`

Data: 22/12/2026.
Base: `5dfed77375689835f92c9491744b710463ac3591`.
Repositório: `C:\Users\andrey\Documents\Projeto Padrão\muse-gateway`.

## 1. Objetivo e contrato de entrega

Fechar os defeitos restantes da terceira rodada do Autopilot, preservar as correções anteriores e produzir evidências reproduzíveis para cada conclusão.

O resultado esperado não é apenas uma suíte verde. É uma implementação em que:

1. Restaurar um backup não permita escapar do destino autorizado.
2. Arquivos inválidos produzam recusa estruturada e limpeza dos temporários.
3. A evidência trazida pelo request atual seja preservada, inclusive na abertura de uma sessão nova.
4. Evidências antigas, sem vínculo com a instância atual, continuem sendo descartadas.
5. O juiz saiba quando o histórico de evidências está incompleto ou indisponível.
6. Metadados, avisos e documentação descrevam exatamente as garantias implementadas.
7. Cada alegação de fechamento tenha teste, resultado e limite explicitados.

Este documento autoriza planejamento técnico, não publicação ou deploy por si só. O executor deve respeitar o escopo concedido pelo usuário à rodada.

### 1.1 Estado conhecido na elaboração

| Verificação | Evidência já obtida na base |
|---|---|
| Commit local e publicado | `5dfed77` |
| CI | Run `51101161169`, sucesso em 8/8 jobs |
| Suíte local | 1.314 passed, 3 skipped |
| Bateria de goals | 100 verificações, 0 divergências |
| Harness anterior | Flips mantidos, inclusive `evidence_unbound_sid_none` |
| Último deploy confirmado nesta conversa | `4e215f1` |
| Trabalho não rastreado protegido | `Captura de tela 2026-12-16 002439.png` |

Esses dados são históricos. Revalidar HEAD, árvore e referências remotas antes de iniciar. Não inferir o SHA em execução apenas a partir do HEAD do disco.

### 1.2 Limites dos relatórios anteriores

- “E2E real” nos testes citados significa aplicação ASGI e motor reais com backend simulado; não significa conta Muse real.
- Suíte verde não elimina defeitos fora dos cenários cobertos.
- Parte dos achados veio de scripts temporários apagados pelos auditores. Recriar regressões versionadas antes de declarar fechamento.
- O plano anterior sugeriu ligar evidência não vinculada ao sid na abertura. **Ligar indiscriminadamente o ledger global `sid=None` seria inseguro:** pode recuperar conteúdo antigo ou de outro request concorrente. A solução deste plano distingue evidência local do request de estado global antigo.
- `--extra-file` também recebe arquivos legítimos não SQLite, como cookies. **Modo raw, sozinho, não é erro nem exige aviso de banco corrompido.** Avisos devem considerar o papel esperado do arquivo.

## 2. Priorização e mapa dos achados

Referências de linhas são da base auditada e podem mudar. Localizar também pelos símbolos.

| ID | Prioridade | Situação na auditoria | Área |
|---|---|---|---|
| A01 | Alta | Reprodução reportada: escape do destino | `_verificar_zip`, `cmd_restore` |
| A02 | Alta | Reprodução reportada: SQLite inválido escapa e deixa staging | `_quick_check_sqlite`, `cmd_restore`, `main` |
| A03 | Alta | Sobrescrita na origem reproduzida; flag opt-in documenta sobrescrita | Restauração de externos |
| A04 | Alta | Perda no ledger confirmada; impacto no prompt depende do flatten | Registro/injeção/abertura de sessão |
| A05 | Média | Aceite anterior incompleto | Expulsão de conversa inteira do LRU |
| A06 | Média | Contagem cumulativa apresentada de forma ambígua | `omitidos_total` |
| A07 | Média | Avisos e papéis incompletos | Backup, verify, restore |
| A08 | Baixa | Borda identificada por leitura; requer teste dirigido | Overflow de resgate com calls |
| A09 | Baixa | Divergências documentais confirmadas | Planos e pendências |
| A10 | Operacional | Não comprovado pela suíte simulada | Cliente instalado e carga real |

### Ordem sugerida

1. A01 e A02: fronteira de caminhos, validação estrutural e ciclo de vida do restore.
2. A03 e A07: semântica dos externos, preservação de dados e avisos.
3. A04: evidência local por request, identidade e concorrência.
4. A05 e A06: declaração de incompletude e semântica dos contadores.
5. A08: telemetria e contrato no resgate com ferramentas.
6. A09: reconciliação baseada na implementação final.
7. Validação integrada e revisão independente.
8. Publicação e A10 somente no escopo autorizado.

## 3. A01 — Conter todos os caminhos de restauração

### Defeito

Na base, `_verificar_zip` confere os bytes contra o manifest, mas não estabelece uma fronteira de caminhos. `cmd_restore` monta `staging / nome` e escreve diretamente.

O auditor reportou um arquivo com nome `../escape.txt` restaurado fora do destino com `ok=true`. Checksums válidos demonstram consistência de bytes, não autorização do caminho.

Referências: `scripts/backup_state.py`, `_verificar_zip` em torno de 310–329 e extração em 695–699.

### Implementação exigida

1. Definir um formato canônico de caminho relativo para membros do backup.
2. Validar **todos** os caminhos antes de criar arquivos ou diretórios de extração.
3. Recusar caminhos absolutos, componentes de subida, caminhos de unidade Windows, UNC, caminhos de dispositivo e componentes ambíguos.
4. Tratar barras invertidas como vetor de separação Windows, não como nomes inofensivos por o teste rodar em Linux.
5. Recusar formas que gerem aliases no Windows: fluxos alternativos por `:`, nomes reservados e componentes com ponto/espaço final. Definir uma política portátil e testá-la nos dois sistemas.
6. Recusar membros duplicados, colisões após normalização e conflitos arquivo/diretório.
7. Validar referências de `sqlite_snapshot`, `sqlite_linhas` e `externos[].arquivo`: devem apontar a membros autorizados do mesmo inventário.
8. Definir o tratamento de membros extras no ZIP sem registro no manifest. Preferência: recusar inconsistência em vez de ignorar silenciosamente.
9. Verificar contenção real em relação ao staging e ao destino final; não usar comparação textual por prefixo.
10. Impedir escrita através de symlinks/junctions/reparse points preexistentes no destino. O teste da extração no staging sozinho não protege a fase posterior de publicação.
11. Manter staging privado da operação. Documentar o modelo de concorrência: não prometer proteção contra troca concorrente de links se a implementação usar apenas check-then-use.

Não “corrigir” o nome perigoso removendo `../`: isso pode transformar entradas distintas no mesmo arquivo. Recusar o backup inválido.

### Testes obrigatórios

| Caso | Resultado exigido |
|---|---|
| Arquivo e subdiretório relativos normais | Restauração preserva os bytes |
| Subida por `/`, `\` ou combinação | Recusa antes de extrair |
| Absoluto POSIX e formas absolutas/relativas de unidade Windows | Recusa |
| Nomes duplicados e colisão `Outro.db`/`outro.db` | Recusa conforme contrato portátil |
| Membro que conflita com diretório ancestral | Recusa |
| Referência de externo ou SQLite fora do inventário | Recusa |
| Destino com link apontando para diretório irmão | Nenhuma escrita fora da fronteira |
| ZIP inválido com sentinelas fora do destino | Sentinelas byte a byte intactas |

Todos os testes de caminhos devem operar apenas em diretório temporário sintético. A evidência principal é a ausência de escrita externa, além do exit code.

### Aceite

`ok=false`, código de falha definido, nenhum arquivo publicado, sentinelas intactas e staging limpo. `--force` não desativa validações de caminhos.

## 4. A02 — Recusa estruturada e restauração com limpeza garantida

### Defeito

O backup pode preservar um SQLite corrompido em modo raw como evidência. Ao restaurar `responses_store.db` inválido, `_quick_check_sqlite` pode levantar `sqlite3.DatabaseError`.

Na base, essa exceção não atravessa o caminho de limpeza `_recusa` nem o tratamento de `main`. O auditor reportou traceback, staging residual e destino vazio criado.

### Implementação exigida

1. Validar o schema do manifest antes de consumir campos:
   - raiz objeto;
   - `files` mapa de entradas válidas;
   - tamanho inteiro não negativo, sem aceitar booleano como inteiro;
   - checksum no formato esperado;
   - mapas SQLite e lista de externos com tipos explícitos;
   - campos opcionais ausentes compatíveis com backups antigos legítimos.
2. Transformar erros esperados de SQLite, ZIP, JSON e filesystem em erro operacional estruturado.
3. Usar `try/finally` ou gerenciador de contexto para o staging. Limpeza não pode depender de todos os branches lembrarem de chamar `_recusa`.
4. Preservar o erro original se a limpeza também falhar; informar falha de limpeza sem afirmar que ela ocorreu.
5. Não apagar diretório preexistente do usuário. Remover somente artefatos criados pela operação, sob controle dela.
6. Validar banco canônico e bancos declarados SQLite antes de publicar arquivos no destino.
7. Manter separado “arquivo raw preservado como evidência” de “banco válido para retomada do serviço”.
8. Dar semântica explícita à fase de publicação:
   - para destino novo, preferir publicação do conjunto validado no mesmo volume;
   - para destino existente com `--force`, definir rollback ou estado parcial observável;
   - não chamar vários `os.replace` individuais de transação atômica do conjunto.
9. Não mascarar erro de programação com `except Exception: ok=false` sem diagnóstico apropriado. Validar formatos e capturar categorias operacionais conhecidas.

### Testes obrigatórios

- Round-trip produzido pelo próprio backup com banco raw inválido: restore recusa em JSON, sem traceback e sem staging residual.
- Manifest com raiz lista, campo `files` inválido, externos inválidos e tipos incorretos.
- ZIP truncado, membro ausente e inconsistência de checksum.
- Destino inexistente, existente vazio e existente com sentinelas usando `--force`.
- Erro injetado na validação, na primeira publicação e após uma publicação parcial.
- Retry depois de recusa de validação funciona sem limpeza manual.
- Um arquivo raw não SQLite legítimo, sem papel de banco, continua restaurável.

### Aceite

Para recusas de validação, o destino preexistente permanece idêntico. Falhas de publicação nunca produzem `ok=true`; o estado parcial ou rollback é explícito e testado.

Contrato da CLI a fixar:

- `0`: operação concluída conforme o contrato, com avisos quando aplicável.
- `1`: falha operacional/recusa de dados.
- `2`: argumento inválido segundo argparse.

Se dependências de argumentos, como restore sem `--into`, continuarem usando `1`, documentar a exceção. Não mudar o contrato silenciosamente.

## 5. A03 — Restaurar externos sem confiar na origem gravada no ZIP

### Defeito e alcance

A flag `--restaurar-externos-na-origem` é opt-in e seu help já anuncia sobrescrita. Portanto, a existência da flag não constitui, sozinha, comportamento oculto.

O problema técnico é usar `externos[].origem` do manifest como destino de escrita com `shutil.copyfile`, sem distinguir arquivo existente, estado ativo e autorização do operador para aquele caminho específico.

Também há risco de combinação incorreta de principal e sidecars quando uma escrita falha ou quando um snapshot autossuficiente substitui um banco que tem WAL antigo.

### Contrato exigido

1. Restore padrão escreve somente dentro de `--into` e informa como reapontar o serviço.
2. `origem` do manifest é metadado histórico, não autorização para escrever fora de `--into`.
3. Escrita externa exige destino explicitamente fornecido pelo operador, por associação entre membro e caminho local. A implementação pode evoluir a CLI existente, mantendo mensagem de migração clara.
4. Arquivo externo existente é recusado sem opção explícita de sobrescrita.
5. `--force` do destino principal não deve autorizar implicitamente uma lista arbitrária de origens vindas do ZIP.
6. Para SQLite, exigir serviço parado como condição operacional de restauração na origem. Não alegar que uma simples verificação de existência detecta serviço ativo.
7. Planejar principal e sidecars como um conjunto:
   - snapshot via backup API não deve herdar WAL/SHM antigos do destino;
   - raw e seus sidecars são evidência de recuperação, não promessa de banco utilizável;
   - definir recusa/rollback se houver sidecars preexistentes ou falha no meio.
8. Listar exatamente quais externos foram restaurados, recusados ou deixados em `--into`.

### Testes obrigatórios

- Manifest aponta uma origem fora do sandbox: restore padrão não a toca.
- Mapeamento explícito para novo destino funciona.
- Origem existente sem permissão explícita de sobrescrita permanece intacta.
- Destino permitido com sentinela e falha injetada não termina com sucesso falso.
- Snapshot SQLite autossuficiente frente a sidecars preexistentes: recusa ou transição segura definida.
- Externo com nome diferente do canônico, colisão de nomes e principal raw com sidecars.

### Aceite

Nenhuma origem do manifest é escrita apenas porque apareceu no backup. O contrato de sobrescrita e o tratamento do conjunto SQLite estão documentados e testados.

## 6. A04 — Preservar evidência atual sem ressuscitar ledger antigo

### Defeito e cautela de interpretação

Fluxo da rodada nova na base:

1. `server.py:5619–5623`: expira e registra tool results; sem sessão, nasce `sid=None`.
2. `6334–6339`: constrói prompt e tenta injetar ledger; injeção é recusada.
3. `6385–6406`: abre sessão e descarta o ledger não ligado.

A perda no ledger foi confirmada. Um tool result ainda pode estar no prompt normal produzido por `build_prompt`; portanto, não afirmar que toda abertura de sessão necessariamente perde toda evidência visível.

A regressão crítica deve ser reproduzida no fluxo completo em que o flatten/limite elimina o tool result do prompt normal e o ledger seria o mecanismo de retenção.

### Modelo de correção

Separar três fontes:

| Fonte | Tratamento |
|---|---|
| Evidência recebida no request atual | Objeto local ao request, elegível para a sessão que esse request resolver |
| Ledger ligado ao mesmo sid/generation válido | Reutilização conforme limites |
| Ledger antigo sem sid, legado ou de outra instância | Descarte; nunca adoção automática |

### Passos de implementação

1. Extrair os tool results do corpo em estrutura local imutável ou isolada do request.
2. Expirar o estado anterior antes de decidir reutilização da sessão.
3. Resolver a instância da sessão antes da injeção final do ledger.
4. Associar somente a evidência local do request atual à instância resolvida.
5. Registrar/reter esses itens e montar o bloco de evidência do prompt final.
6. Calcular `input_tokens` depois da composição final, para refletir o texto efetivamente enviado.
7. Não recuperar um objeto global `sid=None` apenas porque ele é recente: dois requests podem compartilhar `conv_key`, e idade não comprova origem.
8. Cobrir os modos `auto`, sid fixo e `primary` com identidade explícita. Se algum modo não suportar ledger persistente, preservar a evidência local e documentar esse limite.
9. Conferir a perna de continuação e a queda para rodada nova. Registro não pode duplicar itens nem perder os resultados ao trocar de perna.
10. Coordenar atualização de sessão/ledger sob a disciplina de concorrência existente. Não segurar lock global durante I/O de rede.
11. Se sessão mudar enquanto o request aguarda pool/abertura, revalidar a instância antes de registrar e injetar.
12. Em cancelamento/erro antes de resolver sid, evidência local não vira estado global adotável por outro request.

### Matriz mínima de regressão

| Cenário | Evidência atual | Evidência antiga indevida |
|---|---|---|
| Sessão preexistente válida | Presente | Ausente |
| Primeira abertura da sessão | Presente | Ausente |
| Nova sessão após TTL | Presente | Ausente |
| Restart com ledger vazio | Presente se trazida pelo request | Não inventada |
| Ledger sintético `sid=None` antigo + tool result atual | Atual presente | Antiga ausente |
| Lista pura legada + tool result atual | Atual presente | Legada ausente |
| Dois requests concorrentes, um cancelado | Apenas associação válida por request/instância | Sem adoção cruzada |
| Continuação inviável → rodada nova | Presente | Sem duplicação/ressurreição |
| Sid muda durante resolução | Registro revalidado | Sid anterior não injeta |
| Sem tool results e sem ledger | Ausência declarada honestamente | Nenhuma prova fabricada |

Usar marcadores sintéticos diferentes para evidência antiga e atual. Inspecionar o prompt efetivamente recebido pelo backend simulado, não apenas o estado do dicionário.

### Teste decisivo de contexto longo

- Construir histórico em que a ferramenta de achatamento realmente exclua o resultado relevante.
- Demonstrar essa exclusão no prompt base.
- Executar request de revisão com abertura de sessão.
- Verificar que o prompt final contém a evidência atual pelo mecanismo de retenção.
- Verificar que o marcador antigo sem vínculo não aparece.
- Exercitar stream e no-stream; manter contrato de veredito e bloqueio de invokes.

### Aceite

Preservação e isolamento passam juntos. Um teste que só exige “não injeta `sid=None`” não fecha este item. Não alterar o teste para aceitar perda de evidência atual como sucesso.

## 7. A05/A06 — Incompletude visível e contadores com semântica precisa

### A05: expulsão de conversa inteira

Na base, remover a conversa do LRU remove também qualquer indicação de que ela existiu. O prompt intacto não distingue ausência original de expulsão.

Implementar um contrato limitado em memória:

1. Se houver ledger, declarar os limites e o histórico de expulsões daquela instância.
2. Se não houver ledger, inserir em pedidos de revisão uma nota neutra: “evidências anteriores indisponíveis; isso não comprova que não houve execução”.
3. Se for necessário distinguir especificamente expulsão de nunca observado, usar metadados de descarte limitados por TTL e capacidade.
4. Quando esses metadados também expirarem, retornar estado “desconhecido/indisponível”, não afirmar “nunca houve”.
5. Vincular metadados à instância adequada; não carregar eventos de uma sessão antiga como evidência da atual.
6. Não criar um segundo ledger ilimitado para compensar o primeiro.

### A06: significado de `omitidos_total`

O valor atual conta eventos cumulativos de expulsão. Um item expulso pode voltar; assim, o número não representa necessariamente itens distintos atualmente ausentes.

Solução preferida: manter a métrica cumulativa, mas nomear e descrever corretamente, por exemplo, “eventos de expulsão pelo limite nesta instância”. Não prometer contagem exata do conjunto perdido sem armazenar as identidades necessárias.

### Testes

- Mais de oito itens: nota de expulsão no prompt.
- Mais de 32 conversas: revisão da conversa removida declara indisponibilidade.
- Reintroduzir item expulso: contador histórico e texto do cabeçalho permanecem semanticamente corretos.
- Reemissão move para o fim; injeção válida toca LRU; registro vazio não toca.
- TTL/sid novo não herda metadados da instância velha.
- Muitas conversas demonstram que todos os mapas auxiliares têm limite.

### Aceite

Nenhuma revisão recebe ausência silenciosa do mecanismo de retenção. O prompt distingue informação disponível de desconhecida, sem fabricar histórico.

## 8. A07 — Avisos, deduplicação e papéis dos arquivos

### Regras

- `MUSE_RESPONSES_DB` inexistente: aviso destacado no backup, persistido no manifest.
- Banco configurado que degrada para raw: aviso de impossibilidade de garantir snapshot SQLite utilizável.
- `--extra-file` inexistente: aviso de fonte explicitamente pedida e ausente.
- `--extra-file` legítimo não SQLite: cópia raw normal, sem falso aviso de corrupção.
- Externo explicitamente identificado como banco e inválido: aviso específico. Definir o papel por configuração/metadata; não equiparar todo raw a banco.
- Deduplicar bytes por caminho resolvido sem apagar papéis: um arquivo pode ser interno e também ser o banco configurado.
- Preserve a associação `papel → membro do ZIP` mesmo quando não há uma cópia adicional em `externo/`.
- Verify e restore devem reapresentar os avisos relevantes do backup, distinguindo-os de avisos da operação atual.
- Colisão que omita um sidecar deve ser observável na saída e no manifest.

### Testes

1. Mesmo arquivo via state dir, env e `--extra-file`: uma cópia, todos os papéis necessários preservados.
2. Cookie sintético externo raw: sucesso sem aviso falso de banco.
3. Externo ausente: aviso persiste por backup → verify → restore.
4. Banco externo com nome não canônico: restauração e instrução de reapontamento corretas.
5. Sidecar raw incluído/omitido por colisão: manifest e saída concordam.
6. Alias de caminho e variante de caixa suportada pelo filesystem: sem duplicação ou sobrescrita silenciosa.

## 9. A08 — Resgate JSON com overflow e chamadas de ferramentas

### Situação

O auditor encontrou o branch de calls retornando antes da marcação de overflow em `_json_finalize`. O caso de revisão deve continuar bloqueando invokes; o caso JSON comum pode admitir ferramentas.

Antes de mudar a precedência do finish, fixar o contrato:

- Em revisão: nenhuma chamada deve chegar ao cliente, mesmo no resgate.
- Fora de revisão: não suprimir chamada válida silenciosamente para forçar `finish_reason=length`.
- Distinguir overflow da tentativa de recuperação de truncamento do texto selecionado para entrega.
- Evitar incrementar duas vezes a mesma ocorrência nos finalizers.

### Testes dirigidos

- Resgate sem calls que estoura: comportamento atual mantido.
- Resgate com calls que estoura em revisão: invokes bloqueados e terminação coerente.
- Resgate com calls fora da revisão: chamada preservada ou recusa explícita segundo contrato definido; telemetria não omite o overflow.
- Seleção entre tentativa limpa e truncada, policy e legacy.
- Consumidores OpenAI, Anthropic e Responses com asserts nos eventos terminais corretos.

### Aceite

Nenhum `done` é aceito a partir de texto cortado. Ferramentas e métricas não desaparecem por conflito entre flags.

## 10. A09 — Revisão documental e critérios de linguagem

Atualizar:

- `docs/PENDENCIAS.md`;
- `docs/PLANO-GERAL-PROXY.md`;
- docstring/help de `scripts/backup_state.py`;
- docstrings e notas do ledger em `server.py`;
- documentação da CLI afetada.

Correções obrigatórias:

1. “Código do repo não entra no ZIP” → explicar seleção por nomes/diretórios e código aninhado que pode entrar.
2. “11 testes” no P10 → contagem revalidada ou claramente histórica. Evitar contagem fixa desnecessária.
3. “P1–P7 concluídos” → estado por critério, incluindo os não atendidos.
4. “Restore não suja destino” → delimitar validação pré-publicação e falhas durante publicação.
5. “Snapshot/verify válido” → separar consistência de bytes, validade SQLite e continuidade funcional.
6. “Retenção após compactação” → qualificar mudança de `conv_key`/sid; teste com primeiro user preservado não prova compactação completa.
7. Explicar avisos raw, deduplicação de papéis, overwrite externo e limite das contagens SQLite acima de 200.000 linhas.

Manter planos anteriores como histórico; acrescentar status/errata, sem apagar os critérios que revelaram a incompletude.

## 11. Estratégia de testes e evidências

### 11.1 Camadas

| Camada | Propósito |
|---|---|
| Unitário | Regras de caminho, schema, identidade, contadores e seleção |
| Integração filesystem/SQLite | ZIP real, WAL aberto, sidecars, staging, rollback e sentinelas |
| Integração ASGI | Prompt final, sessão, buffer, invokes e eventos terminais |
| Concorrência/cancelamento | Ordem entre resolução de sid, registro e publicação |
| Regressão completa | Contratos antigos e bateria de goals |
| CI multiplataforma | Semântica de caminhos/locks em Windows e Linux |
| Operacional autorizado | Gateway instalado, backend real e duração prolongada |

### 11.2 Disciplina

- Primeiro demonstrar a falha na base, depois passar o mesmo teste com a correção.
- Usar `tmp_path`, backend roteirizado e dados sintéticos.
- Controlar relógio em testes TTL; não usar sleeps longos.
- Usar barreiras/eventos em concorrência, não depender de corrida probabilística.
- Não substituir asserts de conteúdo por apenas HTTP 200 ou exit 0.
- Não reduzir o número esperado da bateria para acomodar regressão.
- Skips exigem motivo de plataforma; um skip não vale como teste aprovado daquele comportamento.
- Testes com links precisam de execução em ao menos uma plataforma que ofereça o recurso.
- O harness externo anterior é auxiliar: regressões novas essenciais devem viver no repositório.
- Evitar rerodar toda a suíte sem mudanças ou falhas novas; executar focados por alteração e completa na integração final.

### 11.3 Registro mínimo por critério

```text
id:
sha_testado:
cenário:
teste_ou_comando:
resultado_na_base:
resultado_apos_correcao:
exit_code:
artefato:
limite_da_prova:
estado: aprovado | falhou | nao_executado | bloqueado
```

Registrar também duração, versão de Python/Node e plataforma. Logs não devem conter chaves, cookies ou conteúdo real de conversas.

## 12. Roteiro executável de validação local

Executar no diretório `muse-gateway`. Os comandos abaixo são válidos em PowerShell.

### 12.1 Conferência inicial

```powershell
git status --short
git rev-parse HEAD
git diff --check
& '..\.venv\Scripts\python.exe' --version
node --version
```

Não sobrescrever modificações alheias. O PNG protegido deve permanecer fora de qualquer stage.

### 12.2 Testes focados

```powershell
& '..\.venv\Scripts\python.exe' -m pytest tests/test_backup_restore.py tests/test_scripts_exit.py -q -ra
if ($LASTEXITCODE -ne 0) { throw 'Falha nos testes de backup/CLI' }

& '..\.venv\Scripts\python.exe' -m pytest tests/test_review_lifecycle.py tests/test_review_request.py tests/test_review_overflow.py tests/test_turn_policy.py -q -ra
if ($LASTEXITCODE -ne 0) { throw 'Falha nos testes de review/ledger' }
```

Adicionar à execução os novos arquivos de teste que a implementação criar.

### 12.3 Integração final

```powershell
& '..\.venv\Scripts\python.exe' -m pytest tests -q -ra
if ($LASTEXITCODE -ne 0) { throw 'Falha na suite completa' }

$repo = (Get-Location).Path
$bateria = Join-Path $repo 'tests\goal_review\testar.py'
$artefatos = Join-Path 'C:\Users\andrey\AppData\Local\Temp\opencode' ('auditoria-5dfed77-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $artefatos | Out-Null
$python = (Resolve-Path '..\.venv\Scripts\python.exe').Path
Push-Location $artefatos
try {
    & $python $bateria $repo
    if ($LASTEXITCODE -ne 0) { throw 'Falha na bateria de goals' }
} finally {
    Pop-Location
}

git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Diff invalido' }
git status --short
```

Executar a bateria em diretório próprio evita apagar um `execucoes.json` que já pertença ao usuário.

O harness anterior pode ser reexecutado após leitura de seu conteúdo e confirmação de isolamento. Não depender dele como prova única: seu código já foi adaptado por rodadas anteriores.

### 12.4 Revisão do diff final

- Conferir todos os arquivos alterados e expectativas removidas.
- Buscar dados sensíveis e artefatos gerados no diff a publicar.
- Validar UTF-8, ausência de U+FFFD e cercas Markdown.
- Verificar todos os critérios A01–A09, inclusive os que ficaram bloqueados.
- Produzir relatório curto por achado, com testes e limitações.

## 13. Organização da execução

### Fatias propostas

| Fatia | Arquivos principais | Dependência |
|---|---|---|
| Restore seguro | `scripts/backup_state.py`, testes de backup | A01/A02 primeiro |
| Externos e avisos | Mesmos arquivos de backup | Após fixar validação/publicação |
| Sessão e evidência local | `server.py`, lifecycle/request | Identidade/concorrência definidas |
| LRU e contadores | Mesma região de ledger | Após identidade da sessão |
| Overflow residual | `server.py`, `muse/turn_policy.py`, testes | Evitar edição concorrente de `server.py` |
| Docs e integração | Docs e relatório de validação | Depois dos contratos finais |

Se houver delegação explicitamente autorizada, atribuir donos por arquivo e limitar sobreposição. Cada subagente deve entregar um relatório final único com achados, testes e limitações; retorno parcial não significa tarefa concluída.

Revisor independente não deve apenas rerodar os testes do autor. Deve conferir pelo menos um cenário adversarial novo por área crítica, sem alterar expectativas para aprovar o patch.

## 14. Publicação, CI e deploy

### 14.1 Git

- Commitar apenas o escopo revisado, por caminhos explícitos.
- Não usar `git add .` neste workspace.
- Preservar PNG, credenciais e trabalho não relacionado.
- No relatório, informar SHA completo e estado real da árvore.
- Push somente quando autorizado pelo usuário para a rodada.
- Após push, consultar o CI do SHA completo, não a execução mais recente de outro commit.
- Se CI falhar, corrigir a causa e registrar o novo SHA antes de deploy.

### 14.2 Deploy autorizado

Único comando de deploy permitido, no workdir `muse-gateway`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\andrey\AppData\Local\Temp\opencode\deploy75.ps1'
if ($LASTEXITCODE -ne 0) { throw 'Deploy falhou' }
```

Critérios:

1. CI verde no SHA efetivamente publicado.
2. Saída `DEPLOY_OK readyz=200`, ou fallback documentado e validado pelo script.
3. Processo novo confirmado na porta 18081.
4. Sonda autenticada sem imprimir a chave.
5. `/readyz` 200 e `ok=true`.
6. Revisão real com veredito válido, sem tool deltas.
7. Turno normal posterior funcionando.
8. Registrar que isso é smoke test, não prova de carga nem de todos os cenários de evidência.

Usar `smoke-review-30abacc.py` apenas após conferir se ainda corresponde ao contrato atual. Preferir sonda versionada se existir equivalente.

### 14.3 Recuperação operacional

- Antes de mudanças operacionais, identificar a versão em execução e o estado necessário para recuperação.
- Não usar um restore cuja correção de A01/A02 ainda não foi validada.
- Não restaurar banco/sidecars por cima do serviço vivo.
- Em falha de deploy, coletar diagnóstico sem segredos e usar somente o procedimento autorizado; não executar reset destrutivo do repositório.
- Release pública continua sendo decisão manual separada.

## 15. A10 — Validação operacional que continua pendente

Esses itens exigem autorização e ambiente real; não são pré-requisitos para editar documentação ou executar testes sintéticos.

1. Cliente OpenCode instalado: execução, ferramenta, revisão, compactação e retomada.
2. Compactação que substitui a primeira mensagem user e muda `conv_key`: medir perda/migração real, sem pressupor o comportamento do teste simplificado.
3. Carga de 30/60/150 minutos com TTFT, throughput, erros, recuperações e ocupação do pool.
4. Concorrência com conta real, incluindo cancelamento.
5. Consumidor real de `gateway_task` e retomada de estado.

Definir workload e critérios antes de iniciar. Registrar ambiente, versão, duração efetiva e interrupções. Uma execução de 30 minutos não comprova 150 minutos.

## 16. Critério final de conclusão

### Bloqueadores técnicos

- [ ] A01: nenhuma escrita fora da fronteira autorizada.
- [ ] A02: recusas operacionais estruturadas e limpeza comprovada.
- [ ] A03: externos não escritos por confiar somente na origem do manifest.
- [ ] A04: evidência atual preservada e evidência antiga não adotada, incluindo abertura de sessão.

### Completude do plano

- [ ] A05: ausência/expulsão inteira do ledger visível ao juiz.
- [ ] A06: contadores com semântica correta após reintrodução.
- [ ] A07: avisos e papéis sobrevivem à deduplicação e à restauração.
- [ ] A08: comportamento de overflow com calls definido e testado.
- [ ] A09: docs conciliados com limites e testes reais.
- [ ] Suíte, bateria e CI executados no SHA informado, conforme escopo.
- [ ] Pendências operacionais A10 explicitamente listadas.

### Modelo de resposta final do executor

```text
Base:
SHA final:
Arquivos alterados:

Corrigido:
- ID, comportamento e teste que demonstra a correção.

Parcial / pendente:
- ID, motivo, impacto e próximo passo.

Validação:
- Focados:
- Suite completa:
- Bateria:
- Reproduções extras:
- CI:

Entrega:
- Commit:
- Push:
- Deploy:
- Sonda:

Limites:
- O que esta rodada não comprovou.
```

“Código implementado”, “teste aprovado”, “publicado” e “em produção” são estados diferentes. Informar cada um separadamente. Não declarar correção total enquanto houver bloqueador técnico aberto.
