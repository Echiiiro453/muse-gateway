# Compactacao isolada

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
- faz uma unica chamada ao modelo e entrega o texto como veio — com uma
  excecao documentada: o gateway ANEXA o `COMPACTAO_GUIA` (linha 4890),
  instrucao de resumo que exige objetivo, restricoes, estado REAL
  verificado e o PROXIMO PASSO NAO CONCLUIDO. O pedido do cliente nao
  e reescrito (historico segue intacto); a instrucao entra APOS o
  prompt porque resumo sem ela encerrava o turno no meio (falha
  observada na bateria §6.2 endurance-r3);
- remove `tools` e `tool_choice` do encaminhamento e nao registra
  device commands;
- nao injeta disciplina de agente, lembrete de politica de turno,
  instrucao JSON nem hint de tarefa;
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
antes da conversao; `text.format` nao ativa instrucao ou resgate JSON
nessa rota. Formatos de entrada/historico que a conversao Responses ja
rejeita continuam retornando o erro normal de validacao.

## OpenCode V2

Declare o alias no provider `muse` e aponte o agente de compactacao
para ele. Exemplo de trecho de configuracao:

```json
{
  "provider": {
    "muse": {
      "models": {
        "muse": {
          "name": "Muse",
          "tool_call": true,
          "limit": { "context": 200000, "output": 32768 }
        },
        "muse-compaction": {
          "name": "Muse Compaction",
          "tool_call": false,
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

## Limites operacionais

- A conexao `compact:<conv_key>` e separada, mas compartilha a
  capacidade total do pool e seus limites normais. Se todas as conexoes
  estiverem ocupadas por turnos/pendencias nao evacuaveis, o resumo
  pode aguardar ou receber o erro normal de pool ocupado.
- Como cada resumo usa sessao nova, o pedido precisa trazer o historico
  que deve ser resumido; a rota nao le a sessao principal para completa-lo.
- Resposta vazia ou incompleta nao gera nova tentativa. No nivel da
  rodada ela e entregue como veio (com o `COMPACTAO_GUIA` anexado ao
  prompt, ver acima); endpoints nao-stream mantem seu comportamento
  normal para resposta vazia.
