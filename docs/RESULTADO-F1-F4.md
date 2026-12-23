# Correção local F1–F4 — auditoria de a98a3a8

## Identidade e fronteiras

- HEAD inicial: `a98a3a80b131f8830c655b9767c1063d47dcec78`.
- Árvore inicial: apenas `Captura de tela 2026-12-16 002439.png` não rastreada.
  Arquivo preservado; SHA-256:
  `F7017D602408AA5C8D97678D4BC5D6B3E51F1D3F9C1BB38545EEB1BFAD641489`.
- Windows; Python original do Gateway:
  `..\.venv\Scripts\python.exe`, **3.12.10**; pytest 9.2.0,
  HTTPX 0.29.0, OpenAI 3.69.1, Anthropic 2.21.0.
- Node inicial do PATH: v26.13.1. Validações desta rodada usam
  **v24.24.0**, instalado localmente em
  `.venv\node24\node_modules\node\bin\node.exe` (diretório ignorado).
  O ambiente `.venv` local Python 3.11.18 foi preparado durante a
  descoberta; os resultados abaixo usam o ambiente original 3.12.10.
- Sem push, commit, deploy, publicação, conta ou serviço Muse real.
  ASGI em memória e respostas simuladas; estado e restaurações temporários.
  Nenhum comando operacional de documentos históricos foi executado.

### Retomada após limite de cota

O HEAD foi novamente conferido e continua no SHA acima. A árvore da
retomada já continha modificações em `docs/PENDENCIAS.md`,
`scripts/backup_state.py`, `server.py`, `tests/test_backup_restore.py` e
`tests/test_backup_security.py`, além deste relatório e dos novos testes
`validar_f1_f4.py`, `test_goal_review_f1_f4.py`,
`test_review_f1_f3_audit.py` e `test_review_reann_finalize.py`.
Esse progresso foi preservado e relido antes de qualquer edição.
A imagem local continua com o mesmo SHA-256. Python 3.12.10 e Node
24.24.0 foram conferidos novamente; o Node padrão continua sendo 26.13.1.
As evidências pré-correção abaixo são o registro preservado da rodada
anterior, não uma alegação de nova execução contra código revertido.

## Evidência anterior às correções

`tests/goal_review/validar_f1_f4.py` incorpora os exemplos e asserções
do anexo. A execução literal inicialmente encontrou um problema de
bootstrap no Windows: o audit hook recusava o `socketpair` interno
usado para criar o event loop antes de qualquer teste.
Adaptação de portabilidade: instalar o mesmo hook dentro de
`revisar()`, já com o loop criado, antes de executar qualquer caso
(mesmo padrão de `sonda_integridade.py`). Nenhuma expectativa alterada.
Após a troca da primitiva de rename, somente o alvo da injeção da falha
foi adaptado para `_rename_sem_substituir`, conforme autorizado no
anexo: a operação real continua acontecendo antes da interrupção e a
asserção de que a fronteira foi atingida permanece obrigatória.

Executada antes de editar `server.py` e `scripts/backup_state.py`:

```text
F1: schema com e sem streaming concluía indevidamente.
F2: 513 listas promoviam done interno, nos seis formatos/modos.
F3: duplicata junto de candidato válido era aceita; o stream F3b
    chegou a complete com review_valido=0.
F1 resgate/lista/exemplo: seis conclusões indevidas adicionais.
REVISOES 36 FALHAS 22
RESTORE FALHA vazio False retry 1
exit 1
```

## Mudanças por item

### F1 — raiz autorizada

`_json_finalize` não aplica a extração genérica a respostas de revisão.
Tentativa inicial e resgate usam `_review_format_decisao`, que recebe
somente o objeto raiz já autorizado. Se necessário, remove extras para
o schema, preservando presença e conteúdo de `verdict`, `reason` e
`next_step`; só usa a projeção se ela satisfizer o schema. Caso contrário,
preserva a raiz. `_extract_json` e o comportamento genérico não mudaram.
Na segunda revisão, a projeção passou a escapar Unicode na serialização:
surrogates solitários válidos no JSON continuam escapados, preservando o
conteúdo dos campos sem quebrar a codificação UTF-8 do HTTP/SSE.

### F2 — profundidade

O scanner de revisão recusa a tentativa ao cruzar 512 níveis,
sem limpar a pilha e reinterpretar filhos. A pilha tem no máximo
512 entradas. A categoria `profundidade_excedida` prevalece sobre
candidatos coletados e entrega sempre nota sem JSON. Não se usa uma
falha de recursão de `json.loads` como prova de rejeição por `JSON.parse`
(que aceita profundidades maiores). Recuperação nova e limpa continua
no mesmo orçamento. A guarda do consumidor também trata recursão local
como inconclusiva nos caminhos de estado ruim/truncamento, que são
avaliados antes do scanner, para não vazar o mesmo objeto profundo.

### F3 — duplicatas e entrega

Duplicatas decisórias na raiz deixam sinal persistente durante a
varredura e invalidam a tentativa mesmo com outro candidato válido.
Os dois chamadores de `_json_finalize` retêm os itens de conteúdo de
revisão até a entrega canônica do motor: guarda final, contagem única,
texto interno e delta usam o mesmo resultado. Pings não são retidos.
O cálculo dos buffers também dá prioridade à revisão sobre
`tool_choice=required`/chamada forçada, coerente com a normalização para
`none` já existente. A rodada nova e a continuação não podem assim
desabilitar a guarda de entrega por uma escolha de ferramenta ignorada.

### F4 — interrupção na publicação

O restore registra identidade do staging e intenção no diário antes
do rename. Ao capturar a interrupção, inspeciona staging e destino:
reverte somente a árvore de identidade conhecida e verifica o resultado.
Falha de reversão, colisão ou identidade incerta são estado parcial,
com caminhos de recuperação preservados e informados, não sucesso.
O cleanup também exige identidade conhecida, igual e tipo seguro.
Destino existente mantém o protocolo anterior de reversão por arquivo.
Na revisão independente, foi identificado que `os.rename` no POSIX
poderia substituir um diretório vazio alheio criado na janela de colisão.
A publicação e o rename reverso passam a exigir rename exclusivo:
`os.rename` no Windows e `renameat2(RENAME_NOREPLACE)` no Linux,
`renamex_np(RENAME_EXCL)` no macOS, sem fallback POSIX que possa
sobrescrever o destino. Linux/macOS têm testes da chamada nativa com
respostas simuladas; a execução real desta rodada foi no Windows.
Interrupções durante a própria inspeção/verificação do rollback também
declaram estado parcial, preservando e informando os resíduos reais.
O journal tem identidade verificada antes/depois das escritas e criação
exclusiva da intenção. Atualizações conferem a identidade do descritor
antes de truncar, para não danificar arquivo alheio trocado nessa janela.

## Validações

Todos os comandos partem da raiz, com Node 24 anteposto ao PATH e
`PYTHONIOENCODING=utf-8`. Nos testes pytest, `MUSE_STATE_DIR` aponta
para diretório de teste exclusivo; os harnesses também isolam o estado.

| Comando (interpretador original) | Resultado |
|---|---|
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_review_verdict_binding.py tests/test_review_overflow.py tests/test_json_mode.py tests/test_json_calls_overflow.py` | 135 passed, 3,03 s |
| `python -B tests/goal_review/sonda_integridade.py .` | `CASOS 120 FALHAS 0`, exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_goal_review_package.py tests/test_sessao_longa_ensaio.py tests/test_compaction_scenarios.py` | 32 passed, 7,59 s; inclui bateria original de 100 verificações e ensaio de 90 turnos |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_review_reann_finalize.py` | 2 passed, 1,09 s |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_review_reann_finalize.py tests/test_review_verdict_binding.py tests/test_review_overflow.py tests/test_sessao_longa_ensaio.py tests/test_compaction_scenarios.py` | 88 passed, 2,69 s |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_review_f1_f3_audit.py tests/test_review_reann_finalize.py` | 270 passed, 3,98 s, após reforçar a matriz de duplicatas e as fronteiras de profundidade |

Validação da retomada, antes dos achados adicionais da segunda revisão:

| Comando | Resultado observado |
|---|---|
| `python -B tests/goal_review/validar_f1_f4.py .` | `REVISOES 36 FALHAS 0`; `RESTORE OK vazio True retry 0`; exit 0 |
| `python -B tests/goal_review/sonda_integridade.py .` | `CASOS 120 FALHAS 0`; exit 0 |
| pytest dos seis arquivos exigidos no plano | 131 passed, 15,54 s; exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests` | 1780 passed, 4 skipped, 135,70 s; exit 0 |

Após corrigir Unicode e `required`, o orquestrador executou os testes de
auditoria/reanúncio (303 passed, 5,97 s) e reanúncio/binding/overflow/JSON
(139 passed, 2,62 s). A diferença de contagem na primeira linha histórica
de auditoria reflete os casos adicionados durante as revisões; não
substitui a validação final registrada abaixo.

### Validação final pelo orquestrador

Árvore de código e testes final, após todas as correções das revisões;
mesmo Python 3.12.10/Node 24.24.0 e isolamento descrito acima.
Cada comando foi executado independentemente na raiz:

| Comando | Resultado |
|---|---|
| `python -B tests/goal_review/validar_f1_f4.py .` | `REVISOES 36 FALHAS 0`; `RESTORE OK vazio True retry 0`; exit 0 |
| `python -B tests/goal_review/sonda_integridade.py .` | `CASOS 120 FALHAS 0`; exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_goal_review_package.py tests/test_review_verdict_binding.py tests/test_review_overflow.py tests/test_sessao_longa_ensaio.py tests/test_compaction_scenarios.py tests/test_backup_restore.py` | 136 passed, 16,88 s; exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests` | **1837 passed, 4 skipped**, 134,76 s; exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_review_f1_f3_audit.py tests/test_review_reann_finalize.py` | 329 passed, 5,14 s; exit 0 |
| `python -B -m pytest -q -ra -p no:cacheprovider tests/test_backup_restore.py tests/test_backup_security.py` | 129 passed, 1 skipped, 19,20 s; exit 0 |
| `git diff --check` | exit 0, sem erros; apenas avisos LF/CRLF dos arquivos existentes |
| `git status --short` | exit 0; cinco arquivos rastreados modificados e seis não rastreados (cinco arquivos desta tarefa e a imagem preservada), sem remoções |

A suíte completa inclui o subprocesso isolado da nova sonda, com timeout,
cwd temporário, caminhos absolutos e exigência dos dois resumos finais;
a bateria original exige `100 verificacoes confirmadas` e
`0 divergencias`; o ensaio de 90 turnos também passou. Nenhum teste
obrigatório foi ignorado. Os quatro skips são:

- `test_backup_security.py:234`: criação de symlink indisponível neste Windows;
- `test_keepalive.py:751`: modos POSIX não se aplicam à ACL Windows;
- `test_presence.py:117`: criação de symlink indisponível;
- `test_probe_attachment_acceptance.py:384`: criação de symlink indisponível.

Não foram alteradas permissões para contornar essas limitações.

## Revisão e limitações

`server.py` teve um único responsável por edição. F4 e os novos testes
foram delegados em escopos separados a subagentes Muse. A revisão
independente e a releitura pessoal do diff pelo orquestrador são
registradas no fechamento deste relatório.

- A primeira revisão independente encontrou uma seleção indevida de
  `streamed` após o finalize na continuação com reanúncio suprimido.
  Corrigido: após finalize, prevalece `full`. Duas regressões permanentes
  verificam resgate e schema sem extras. O orquestrador também executou
  uma mutação **somente em memória**, retirando essa guarda: os dois
  testes falharam (exit 1), confirmando que detectam o defeito.
- A releitura do orquestrador reforçou F2 para não depender do limite
  de recursão do parser Python: em teste local, `json.loads` recusou
  3000 níveis, mas Node 24 aceitou a raiz `done`; a versão corrigida
  entregou nota e categoria `profundidade_excedida`.
- Na retomada, uma nova revisão Muse de F1–F3 encontrou os escapes
  Unicode e o bypass de buffering por `tool_choice=required`. Ambos
  foram corrigidos pelo responsável de `server.py`, com 26 casos ASGI
  adicionais e dois casos de continuação. A segunda passagem Muse
  aprovou F1–F3 e executou 440 testes relacionados sem falhas.
  A releitura pessoal conferiu a prioridade dos buffers, os dois
  chamadores do finalize, a seleção pós-reanúncio e os arquivos novos.
  A injeção de instruções JSON e a estimativa de uso ainda distinguem
  `required` antes dessa normalização; isso não desabilita a guarda
  de entrega e não foi alterado fora do escopo desta auditoria.
- A revisão pessoal de F4 exigiu cleanup fail-closed com identidade
  indisponível e preservação explícita da preparação no estado parcial,
  além do diário. Regressões incluem interrupção no rename reverso.
- Na retomada, a revisão Muse de F4 encontrou interrupções durante a
  inspeção do rollback e journal substituído na escrita da intenção.
  O responsável por F4 corrigiu ambos com quatro regressões. Na
  releitura pessoal subsequente, o orquestrador encontrou truncamento
  anterior à prova do descritor na atualização do journal; corrigiu a
  ordem e acrescentou uma regressão que troca o diretório pai exatamente
  antes do `open`, preservando sentinela e originais. A revisão final
  Muse aprovou F4 e repetiu restore/security: 129 passed, 1 skipped.
- A revisão pessoal final cobriu o diff dos arquivos de produção,
  alterações dos testes existentes e todos os arquivos novos. Foram
  reforçados também os controles de ruído inofensivo e equivalentes
  repetidos (24 combinações), sem modificar o juiz TypeScript nem a
  bateria original. F1–F4 estão corrigidos e aprovados localmente.

Os documentos históricos, a bateria original e o juiz TypeScript foram
preservados. Testes com conta real, publicação e deploy permanecem fora
do escopo; resultados simulados não medem taxa de erro em uso real.
As garantias de identidade dependem das identidades informadas pelo
filesystem; quando indisponíveis, o restore deve falhar fechado e
preservar os caminhos de recuperação. O diário não constitui um serviço
de recuperação automática após perda de energia ou encerramento forçado
do processo. Testes da rodada usam falhas e interrupções capturáveis.
As verificações de identidade reduzem trocas detectáveis, mas não criam
lock global nem garantia contra substituição concorrente arbitrária entre
quaisquer syscalls. Caminhos deslocados por terceiros ficam preservados,
mas sua nova localização arbitrária não pode ser descoberta pelo restore.
