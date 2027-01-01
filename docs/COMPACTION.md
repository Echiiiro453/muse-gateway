# Compactação isolada

Pedidos de resumo/compactacao podem rodar em uma rota isolada para nao
interferir em um turno principal que ainda aguarda `tool_result`. A rota
so e ativada por sinal explicito enviado na origem do pedido autenticado.

## Sinais aceitos

Um pedido e de compactacao quando pelo menos um destes sinais esta
presente:

- `request_kind` exatamente igual a `"compaction"`; ou
- `model`, depois de remover um unico prefixo `provider/`, igual a
  `muse-compaction` ou `muse-compact`.

Exemplos de modelo aceitos: `muse-compaction` e
`muse/muse-compaction`. Aliases adicionais podem ser configurados na
variavel de ambiente `MUSE_COMPACTION_MODELS`, separados por virgula;
eles passam pela mesma normalizacao de prefixo.

Nao ha inferencia: texto pedindo "resuma o historico", ausencia de
ferramentas, `tool_choice` ou formato do historico nao ativam a rota.
Sem sinal explicito, o pedido segue integralmente pelo fluxo normal,
incluindo deteccao de invokes orfaos, guard de tarefa, tools, nudge e
resgates habituais.

## Comportamento da rota isolada

Na rota de compactacao o gateway:

- usa chave de pool e trava proprias, `compact:<conv_key>`, sem manter a
  trava da conversa principal enquanto o resumo aguarda;
- abre uma sessao Muse nova a cada resumo nessa conexao separada, sem
  reutilizar nem substituir a sessao persistida da conversa principal,
  e esquece essa sessao descartavel ao fim de cada resumo
  (`forget_session`, inclusive em erro), para o estado de subscription
  do cliente nao acumular um sid por resumo;
- a limpeza periodica do pool (sweeper) preserva a trava
  `compact:<conv_key>` enquanto a entry de compactacao estiver viva,
  para resumos concorrentes da mesma conversa nao rodarem ao mesmo
  tempo na mesma conexao;
- atribui journal, metricas de turno e consumo agregado a sessao
  `compact:<conv_key>` (ou `__fixed__` se nao houver conv_key), sem
  misturar o resumo com o turno principal na observabilidade;
- usa o formato do cliente nos aliases, mesmo quando também vem
  `request_kind`. Sem alias, `request_kind="compaction"` conserva `COMPACTAO_GUIA`
  com quatro itens, inclusive se o pedido herdar opções JSON do chat.
  Ambos exigem progresso verificado e próxima ação
  pendente. O histórico é evidência, não uma ordem para executar tarefas;
- remove `tools` e `tool_choice` do encaminhamento e nao registra
  device commands;
- não injeta disciplina de agente, lembrete de política de turno ou hint de
  tarefa. Só pede JSON no alias quando o cliente declara esse formato;
- desativa retry de resposta vazia, nudge/auto-continue, JSON rescue e
  continuation;
- ignora um eventual `client.invoke` residual, sem transforma-lo em
  chamada para o cliente ou em pendencia;
- registra log diagnostico sem conteudo do modelo, por exemplo
  `[compaction] resumo isolado via request_kind=compaction` ou
  `[compaction] resumo isolado via model=muse-compaction`.

Autenticacao, limites e validacao normal do corpo continuam valendo.
Desconexao ou erro do resumo encerra somente a geracao do resumo.

## O que nao e feito

A rota de compactacao nao:

- executa deteccao de orfaos;
- le para alterar, expira, notifica ou remove itens de
  `pending_invokes`;
- altera `pending_invoke_ids` da conversa principal;
- faz pop de pendencia por `tool_results`;
- executa o corpo do `_task_guard` ou o `_task_model_events`: a rota
  passa pelo wrapper `_task_guard`, mas ele curto-circuita a
  compactacao antes de lock de escopo, ledger, `begin`,
  `before_request` e `record_calls` do ledger;
- cria holds, conta `model_request` da tarefa ou levanta
  `task_state_required`;
- cancela o turno principal ou suas pendencias.

Se um pedido de compactacao trouxer `gateway_task` nao nulo, ele e
rejeitado com HTTP 400 `invalid_request_error`, sem tocar o ledger.
Envie o resumo sem envelope de tarefa; o turno principal rastreado
continua existindo e pode receber seu `tool_result` depois.

## Protocolos

Os sinais funcionam em Chat Completions, Anthropic Messages e
Responses. No Responses, o gateway copia `model` e `request_kind` do
pedido original para o corpo convertido e remove `tools`/`tool_choice`
antes da conversao. Formatos de entrada/historico que a conversao Responses ja
rejeita continuam retornando o erro normal de validacao.

Em Responses, `text.format` é o campo nativo e continua sendo validado antes de
abrir a sessão ou iniciar SSE. Só o alias de compactação reconhece também
`response_format`: com alias, enviar os dois campos retorna HTTP 400. Com apenas
`request_kind="compaction"`, `response_format` é ignorado mesmo se for inválido
ou vier junto com `text.format`. Em Messages, `output_config` deve ser
um objeto; use só um entre `output_config.format`, `output_format` e `response_format`.

No modo legado, a validação de entrada da API continua valendo, mas os campos de
formato não alteram o prompt nem obrigam o resumo a ser JSON. Para solicitar essa
validação de saída, use um alias de compactação. Com alias, mesmo se também
vier `request_kind`, `response_format` (Chat), `text.format` (Responses) e
`output_config.format` (Messages) podem exigir `json_object` ou `json_schema`.
O prompt recebe a restrição de formato e, quando aplicável, o esquema como
dados. O Gateway valida a saída inteira com o subconjunto de JSON Schema
suportado localmente. Esquema não suportado retorna 400 antes da geração.
Somente na compactação, `properties: null` ou `required: null` é inválido mesmo
em um subesquema. Sem sinal de compactação, Chat Completions e Responses mantêm
o comportamento anterior: tratam essas restrições nulas como ausentes.
Para representar um valor nulo, use
`"type": "null"`, `"const": null` ou `"enum": [null]`.
Prosa ao redor do JSON, chaves duplicadas e violações do esquema causam
`invalid_summary_format` (502 ou erro SSE após ping). Não há extração de
trechos, reparo, segunda geração nem armazenamento da resposta inválida.
Quando válido, o texto é entregue sem reserialização.
Em `const` e `enum`, o Gateway compara os valores decimais do esquema
recebido e da saída sem arredondar para ponto flutuante binário. Por exemplo,
`1.0` satisfaz `const: 1`, mas `1.0000000000000001` não. A cópia do esquema
usada no prompt também preserva os números como literais JSON.

Na compactação, `delta.presentation` e `resources` de `delta.message_done`
não geram Markdown nem separadores. Deltas já marcados com `payload.media`
também ficam fora do resumo e da contagem de caracteres. Erros estruturados
continuam sendo examinados antes do descarte. Com apenas mídia, `completed`
resulta em `empty_summary`: HTTP 502 ou erro SSE após ping, sem terminal de
sucesso nem armazenamento em Responses. Se houver texto, os fragmentos são
concatenados literalmente, inclusive quando o próprio texto cita Markdown.

## OpenCode V2

No assistente, selecione V2. Deixe `muse/muse` para conversa, ferramentas,
revisão e subagentes. Uma configuração nova já escolhe o alias para resumos.
A V1 continua usando `provider` e `options`, sem o agente V2.

Se já existe JSON ou JSONC, o assistente grava um fragmento separado
`muse-v2-*.exemplo.jsonc` ([exemplo completo](../opencode-v2.example.jsonc)).
Na V2, o assistente verifica `agents.compaction.model` nos arquivos `opencode.json`,
`opencode.jsonc`, `config.json` e `config.jsonc` da pasta selecionada. A janela e
o fragmento exibem **CONFLITO DETECTADO** quando encontram uma seleção fora de
`muse/`, sem mostrar seu valor. Se não houver conflito, o aviso é diferente.
Arquivos ilegíveis ou acima de 2 MiB e configurações personalizadas exigem
conferência manual. A verificação local não resolve sobreposições do projeto.
Mesmo sem conflito com outro provedor, `muse/muse` sem sinal explícito
continua na rota normal. Confira o modelo recebido antes de concluir a migração.
Guarde uma cópia do original. Se `providers.muse` já está funcionando,
mescle **só** as duas entradas abaixo, preservando comentários, limites do
modelo real, referências de chave e demais opções. Não duplique chaves.
Se `agents.compaction` já usa outro provedor, mantenha a escolha do operador:
o agente pode encaminhar históricos de outras sessões ao provedor selecionado.

```json
{
  "providers": {
    "muse": {
      "models": {
        "muse-compaction": {
          "name": "Muse • somente resumo",
          "limit": { "context": 200000, "output": 32768 }
        }
      }
    }
  },
  "agents": {
    "compaction": {
      "model": "muse/muse-compaction"
    }
  }
}
```

Nesse exemplo, `agents.compaction.model` seleciona o provider `muse` e
o model `muse-compaction`. O gateway tambem aceita o model ja sem
prefixo, `muse-compaction`, quando o cliente o envia dessa forma.

Para desfazer, restaure o valor anterior de `agents.compaction.model`
(ou remova apenas o campo adicionado) e remova somente o alias criado em
`providers.muse.models`. Preserve o modelo de chat e os outros agentes.

### Conferência em perfil descartável

Use somente dados sintéticos, sem plugins, ferramentas reais, MCP ou contas.
Aponte `settings.baseURL` para o adaptador local de teste com porta e estado
próprios. A [documentação V2](https://opencode.ai/docs/compaction/) descreve
o retorno ao modelo da sessão se o agente não for resolvido.

1. Abra a conversa com `muse/muse`, inclua objetivo, decisão, arquivo e
   próxima ação identificáveis. Solicite compactação manual no perfil isolado
   (`POST /api/session/{id}/compact` com `{}`). Acompanhe `session.compaction.*`
   até o resultado, não apenas o HTTP inicial.
2. Em `metrics_history.jsonl` no `MUSE_STATE_DIR` (por padrão junto ao
   servidor em código-fonte), confira `ev=turn`, `route=compaction`,
   `signal=model=muse-compaction`. Se chegar `route=normal` sem sinal,
   confira o modelo resolvido e as sobreposições de configuração. Repita
   com alias inexistente como controle. O catálogo não comprova seleção.
3. Confirme os quatro fatos no pedido seguinte. Em sessão longa, diferencie
   resumo preparado em segundo plano de resumo aplicado. Simule erro ou
   corte no adaptador e confira que o cliente mantém o histórico anterior.
4. `ts` é Unix UTC; `turn_id` aleatório relaciona a métrica ao `id` do
   journal. Para localizar um turno de compactação, procure o valor do `x-request-id`
   da resposta em `request_id` no início e fim do journal e na métrica do turno.
   O Gateway gera esse valor por requisição e ignora o cabeçalho enviado pelo cliente.
   A associação vale também após ping SSE e cancelamento. Rejeições anteriores
   ao início do turno, como falha de autenticação, não geram métrica de turno.
   `terminal` descreve o fluxo do provedor. Mesmo com `terminal=completed`,
   o envio pode ser cancelado (`reason=cancelled`) ou falhar (`send_failed`).
   O Gateway só registra sucesso local após o envio do terminal pelo ASGI.
   Em Responses, só então o resumo pode ser salvo para `previous_response_id`.
   `client_acceptance=unknown`: só os eventos do cliente confirmam o aceite.

## Limites operacionais

- A conexão `compact:<conv_key>` normalmente usa o pool. Se todos os
  lugares estiverem ocupados, o processo pode abrir **uma conexão extra**
  temporária só para compactação, sem dispositivo nem ferramentas. Ela
  fecha ao fim do resumo, inclusive em caso de erro ou cancelamento.
  Se a reserva também estiver em uso, a espera é de até 60 segundos e ainda pode
  ocorrer HTTP 429 `pool_busy`. Nenhum turno em andamento é reenviado.
- Como cada resumo usa sessao nova, o pedido precisa trazer o historico
  que deve ser resumido; a rota nao le a sessao principal para completa-lo.
  Se o histórico exceder o teto, o Gateway prioriza as instruções de sistema,
  o pedido final e os blocos recentes. Se houver espaço, sinaliza a omissão
  e mantém a primeira mensagem de usuário inteira quando ela abre o histórico.
- Uma geração por pedido, sem reenvio após reset. O Gateway retém até
  524288 caracteres por resumo, mantendo os pings. Exige `delta.message_done`
  com `completed`; descarta saídas vazias, cortadas, acima do teto ou iguais
  à mensagem de falha conhecida. O parcial fica apenas no resultado interno.
  Antes de publicar, o Gateway verifica se o texto completo pode ser codificado
  em UTF-8 sem substituições (`invalid_summary_encoding`). Em resumos JSON,
  chaves e valores com substitutos isolados após decodificar escapes são
  rejeitados como `invalid_summary_format`. Em Responses sem streaming, a
  serialização do resumo precede seu armazenamento para `previous_response_id`.
  Falhas de validação retornam 502 ou erro SSE após abertura (em Responses,
  `response.failed`, sem salvar para reúso). O custo estimado continua contado.
  O Gateway não inventa nem valida títulos de um contrato desconhecido.
- Erros estruturados do provedor têm precedência sobre o texto parcial.
  Mesmo sem `event` ou `type`, um `code` ou `kind` reconhecido na raiz ou
  em `payload` interrompe a geração. Um `completed` posterior não publica
  nem armazena o parcial. O mesmo vale quando o erro acompanha o terminal.
  JSON citado no texto e metadados desconhecidos não acionam essa regra.
  Um objeto `error` explícito na raiz ou no `payload` também interrompe
  eventos nomeados, como `task.status`. Nesse evento, um estado de falha
  ou status HTTP de erro também é suficiente, mesmo sem o campo `error`.
  Assim, `status: "failed"`, `status_code: 402` e `code: "insufficient_quota"`
  prevalecem sobre um `completed` posterior. Progresso sem erro segue normalmente.
  Em `task.status`, um `code` ou `kind` de erro reconhecido na raiz ou
  no `payload` basta, mesmo sem `error`, estado de falha ou status HTTP.
  Por exemplo, `payload: {"code":"insufficient_quota"}` interrompe o resumo
  com HTTP 402 ou erro SSE após ping. `code: "progress"` e a simples menção
  de `insufficient_quota` em `message` não interrompem a geração.
  Paradas informadas apenas por `code` ou `kind` interrompem a compactação:
  `interrupted` mantém o motivo `interrupted`; `canceled` e `cancelled`
  produzem `cancelled`. Um `completed` posterior não libera o parcial.
  A parada usa o HTTP informado ou 502 se ausente, sem substituir uma
  causa específica como `insufficient_quota`.
  Sem código adicional, `task.status` ou `delta.message_done` com `canceled` ou `cancelled` registra
  `cancelled`; `interrupted` registra `interrupted`. A causa aparece na
  resposta, nas métricas e no journal. O Gateway preserva o status HTTP
  informado (502 se ausente) ou encerra o SSE já aberto com erro, sem
  publicar nem armazenar o parcial. A causa explícita reconhecida, como
  `insufficient_quota`, tem prioridade sobre o estado da tarefa. O estado
  tem prioridade sobre a causa padrão do HTTP. Por exemplo, `interrupted`
  com HTTP 429 mantém o tipo `rate_limit_error` e o motivo `interrupted`.
  No terminal `delta.message_done`, `status: "interrupted"` com
  `status_code: 503` mantém `overloaded_error` e o motivo `interrupted`.
  Isso vale também em `payload.error.status` e `error.status`, nessa ordem,
  mesmo quando `payload.status` indica `completed`. Sem status HTTP, a
  parada aninhada retorna 502 ou encerra com erro o SSE já aberto.
  Se houver também `code: "insufficient_quota"`, esse código prevalece.
  Mesmo sem status HTTP, `status: "interrupted"`, `"cancelled"`, `"canceled"`,
  `"failed"` ou `"error"` na raiz de `delta.message_done` impede o sucesso
  quando `payload.status` diz `"completed"`. O parcial é descartado e o
  diagnóstico registra a causa nos dois modos, HTTP e SSE.
  No sentido inverso, se a raiz diz `"failed"` ou `"error"` e o `payload`
  informa uma parada específica, o motivo é `interrupted` ou `cancelled`
  (inclusive para `canceled`), mesmo sem status HTTP. Um código explícito
  reconhecido, como `insufficient_quota`, continua tendo prioridade.
  Antes dos cabeçalhos, o status HTTP identifica a falha; após um ping SSE,
  use `error.type` em Messages, `error.code` em Chat e
  `response.error.code` no evento `response.failed` de Responses.
  Para HTTP 429, o motivo no journal e nas métricas distingue `pool_busy`
  (pool local), `rate_limit_exceeded` (limite) e `insufficient_quota`
  (cota explícita). Se o evento combinar `rate_limit_error` com um código
  de cota sem status numérico, o Gateway infere HTTP 429 e mantém
  `insufficient_quota` como causa, mesmo em campos aninhados. Um status
  HTTP de erro explícito (`status` ou `status_code`, 400–599) prevalece
  mesmo fora da tabela de categorias, em evento, terminal ou exceção.
  O Gateway verifica esse status antes de acumular cada trecho. Um
  `delta.text_append` com `payload.status_code=503` interrompe o resumo
  com `service_unavailable`, mesmo que o próximo evento indique `completed`.
  Após um ping SSE, o erro encerra o fluxo já aberto sem publicar o texto.
  Procura-se primeiro no erro aninhado; no mesmo objeto `status_code`
  precede `status`. Um `code` numérico é uma causa, não um status explícito.
  O status determina o tipo do erro, sem substituir a causa reconhecida.
  Com `code="insufficient_quota"`, o HTTP 503 mantém `overloaded_error`
  e o HTTP 502 mantém `api_error`. Nos dois casos, Chat e Responses devolvem
  `insufficient_quota` como código, Messages inclui essa causa na mensagem
  sanitizada e o journal e as métricas registram `reason=insufficient_quota`.
  Só sem causa reconhecida usa-se o código padrão do status (por exemplo,
  `service_unavailable` para 503) ou `provider_error` se não houver padrão.
  Cota isolada, sem indicação de limite
  de requisições ou status numérico, resulta em HTTP 402. Citar a cota apenas
  na mensagem não muda a classificação. Categorias desconhecidas não
  expõem o texto do provedor.

## Verificação reproduzível da revisão P0

Para executar os auditores originais, consulte as [instruções do arquivo histórico](archive/README.md).
**Validação da correção de Responses:** [delta, manifesto atualizado e execuções](archive/compaction/P0-42765a8c.md).
O [auditor](archive/compaction/auditar_p0_42765a8c.py) aceita `check`, `core`, `matrix`, `suite` e `probe`.
O teste `test_responses_response_format_requires_alias` compara os mesmos campos
com e sem alias, em HTTP e SSE.

### Referência anterior à correção de Responses

Em 27/12/2026 às 12:08 UTC, a matriz HTTP/SSE e a
suíte completa aprovaram os mesmos 1.176 IDs de `test_compaction_http.py`.
O cruzamento dos dois XMLs do pytest confirma 36 casos de mídia e 42 de
precisão decimal, incluindo Chat Completions, Responses e Messages em HTTP e SSE.
O núcleo passou com 93 testes e 27 subtestes. Os quatro testes pulados
na suíte dependem de permissões de symlink ou de modos POSIX no Windows.

[Saídas completas, IDs individuais, manifesto e conferência reproduzível](archive/compaction/VALIDACAO-P0-ATUAL.md)

[Diff da implementação e dos testes, com reconstrução do manifesto](archive/compaction/P0-6373062f.md)

[Auditoria 9a1a4978: comparação com o checkout, saídas das sondas e versão do Desktop](archive/compaction/AUDITORIA-P0-9a1a4978.md)

```text
2026-12-27T12:08:08.685253+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv
============================ 1176 passed in 13.48s ============================
exit = 0

2026-12-27T12:08:08.673695+00:00
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
3214 passed, 4 skipped, 27 subtests passed in 498.46s (0:08:18)
exit = 0
```

SHA-256 de `server.py`: `43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d`.
SHA-256 de `tests/test_compaction_http.py`: `0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5`.
O manifesto dos 25 arquivos conferidos permaneceu idêntico antes e depois
de cada comando. A [reprodução inicial](archive/compaction/PROVA-P0-f2afc797.md) documenta
os 79 casos da referência com o apêndice A. O núcleo atual inclui mais
dois casos de isolamento e doze do assistente.

Na rota isolada, a espera pela trava, pelo pool ou pela sessão também
emite keepalives. O cancelamento encerra a leitura antes de devolver a
conexão. Um `completed` só é aceito após o fim do iterador do adaptador:
truncamento posterior, segundo terminal ou texto malformado invalidam o resumo.

O teste de perfil usa um cliente sintético. Para confirmar o aceite no
Desktop 2.6.6, siga a [conferência em perfil descartável](#conferência-em-perfil-descartável).
