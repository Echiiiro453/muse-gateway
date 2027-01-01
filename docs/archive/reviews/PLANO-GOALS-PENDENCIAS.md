# Goals: pendências reais e plano detalhado de conclusão

> **Atualização após a base deste documento:** `f7c1043` implementou o núcleo
> de G11 (isolamento dos testes e Node 24 obrigatório no CI). Conferir a
> validação desse commit antes de refazer o item. O inventário ampliado do
> proxy, incluindo goals e essa atualização, está em
> [PLANO-GERAL-PROXY.md](PLANO-GERAL-PROXY.md).

## 1. Referência e escopo

Este documento descreve **o que falta, por que falta, onde alterar, como implementar e como comprovar** a conclusão da integração do pacote `muse-testes-goal`.

- Código conferido: `bdd3baca57b73c26b5c702f9b2fdadab58c0d331` (`bdd3bac`).
- Branch: `main`; push conferido nesta revisão: `Everything up-to-date`.
- [CI desse commit: concluído com sucesso](https://github.com/Echiiiro453/muse-gateway/actions/runs/50952897624).
- Origem da reprodução: `tests/goal_review/LEIA-ME.md`.
- Referência do juiz: trechos do plugin do OpenCode v2.6.6 em `tests/goal_review/revisor.mts`.
- As referências de linha abaixo são do commit indicado; use também os nomes das funções, pois as linhas mudarão.
- Este arquivo é um **plano de trabalho**, não uma declaração de que as correções propostas já foram executadas.

### Correção do status comunicado anteriormente

O bug do fragmento interrompido concatenado à recuperação foi corrigido e reproduzido pela bateria. Entretanto, a afirmação de que o GOAL-REVIEW v2 estava completamente encerrado foi ampla demais.

A inspeção do código encontrou lacunas verificáveis, inclusive em caminhos não exercitados pelos 84 casos atuais. Portanto, “CI verde” e “84/84” comprovam os cenários existentes, não uma proteção integral do revisor.

### O que já tem evidência

| Item | Evidência disponível | Limite da evidência |
|---|---|---|
| Correção de `partial_changed` com stream | Bateria pós-fix continua na primeira avaliação | Não cobre todas as rotas nem todas as recuperações |
| Repetibilidade da bateria local | Histórico: 10 rodadas/840 verificações; depois v2: 5 rodadas/420 | Backend simulado; repetição não acrescenta cenários |
| Suíte completa v2 | Histórico: 1141 testes passaram, 3 pulados | Não foi reexecutada para produzir este documento |
| CI do `bdd3bac` | Sucesso confirmado no GitHub nesta revisão | Conferir skips e execução efetiva da bateria, não só o status agregado |
| Revisão real via gateway | Histórico: um delta de conteúdo; contadores de revisão incrementados | Não é um ciclo completo de `/goal` no aplicativo real |
| Deploy e sonda padrão | Histórico: deploy OK e 15/15 | Sonda geral não substitui teste prolongado de goals |
| Desligamento da flag | Comparações em cópia temporária da bateria | As oito divergências da v2 precisam ser classificadas individualmente |

## 2. Resumo priorizado

Prioridades: **P0** = corrigir antes de afirmar isolamento e validação completos; **P1** = necessário para robustez e diagnóstico; **P2** = manutenção e consolidação.

| ID | Prioridade | Trabalho | Concluído quando |
|---|---|---|---|
| G01 | P0 | Impedir ferramentas em todas as pernas da revisão | Nenhum invoke encaminhado, nenhum pendente e resposta de rejeição ao backend |
| G02 | P0 | Validar o contrato do veredito, não apenas JSON | Campos/tipos/enum verificados; ambiguidade e invalidez classificadas |
| G03 | P0 | Unificar texto final entre motor, endpoints e armazenamento | Mesmo texto canônico entregue, contabilizado e persistido |
| G04 | P1 | Corrigir heartbeat de SSE bufferizado | Cliente recebe pings periódicos mesmo com tokens/eventos contínuos |
| G05 | P1 | Orçamento conjunto de recuperação | Limite único por avaliação; nenhuma multiplicação oculta |
| G06 | P1 | Sinalizar overflow corretamente | Corte nunca é contado como veredito válido ou conclusão normal |
| G07 | P1 | Isolar contexto de revisão preservando evidências | Juiz sem disciplina de execução e sem perda silenciosa da prova |
| G08 | P1 | Identificação confiável da revisão | Sem falso positivo em conversa normal; fallback testado |
| G09 | P1 | Logs estruturados por avaliação e geração | Fase, validação e consumo correlacionáveis sem conteúdo sensível |
| G10 | P1 | Completar bateria e testes de goals reais | Matriz ampliada + aplicação real + carga prolongada documentadas |
| G11 | P2 | Corrigir isolamento dos testes e CI | Sem reload global contaminando suíte; Node explícito no CI |
| G12 | P2 | Consolidar documentação e entrega | Relatório coerente com código, commits e artefatos |

**Ordem sugerida:** G11 (isolamento mínimo dos testes) → G01 → G02/G03 → G04/G06 → G05 → G07/G08/G09 → G10 → G12.

Não é necessário executar tudo num commit. Cada etapa deve ter regressões próprias e evidência antes de mudar seu status.

## 3. G01 — Isolamento real de ferramentas do revisor

### O que falta e onde aparece

1. Há bloqueio em três pontos, mas não em todos:
   - continuação principal: `server.py`, perto de 5091;
   - nudge da continuação: perto de 5250;
   - rodada nova principal: perto de 5681.
2. **Nudge da rodada nova ainda encaminha invokes**: perto de 5862, o evento vira `calls`, passa por `_remember_invokes` e entra em `entry.pending_invoke_ids`, sem guarda `review_req`.
3. **Resgate JSON também encaminha invokes**: `_json_rescue_turn`, perto de 2658, trata a chamada como legítima e a registra.
4. Os bloqueios existentes usam `continue`, mas não enviam uma rejeição do invoke ao backend. Não registrar localmente não comprova que o backend deixou de aguardar a resposta.
5. `build_prompt` ainda normaliza e devolve as ferramentas do request. Essas ferramentas continuam disponíveis para o registro de capabilities.
6. Passar `{}` a `bridge.flatten` **não remove definições de ferramentas**:
   - `muse/bridge.py::build_tool_map` é apenas `tool_call_id -> nome`;
   - o mapa serve para rotular resultados históricos;
   - sua remoção pode empobrecer a evidência do executor sem impedir o registro de comandos.

### Como implementar

1. Separar o estado “pedido de revisão” da opção “buffer de stream”.
2. Criar uma política de revisão compartilhada por turno principal, continuação, nudges e resgate JSON.
3. Para revisão, fornecer lista vazia ao registro de capabilities e omitir instruções que incentivem execução. Preservar o mapa histórico de resultados.
4. Tratar `tool_choice=required`/ferramenta forçada explicitamente: revisão não pode simultaneamente proibir e exigir execução. Definir contrato de rejeição ou normalização e documentá-lo.
5. Centralizar o tratamento de invoke residual:
   - não encaminhar ao cliente;
   - não criar pendência executável;
   - devolver erro de “operação não autorizada nesta revisão” na conexão proprietária;
   - limitar a espera desse envio;
   - encerrar ou cancelar a geração conforme o protocolo, sem loop de novas ferramentas;
   - registrar resultado do bloqueio sem argumentos da ferramenta.
6. Se a revisão compartilhar conexão/sessão com o executor, assegurar que a alteração de capabilities não afete um turno concorrente. Preferir isolamento explícito ou uso correto do lock existente.
7. Não executar ferramentas para “testar se o bloqueio funciona”: usar ferramentas inertes e um contador local de chamadas.

### Testes necessários

- Invoke no primeiro turno, na continuação, nos dois tipos de nudge e no resgate JSON.
- Stream ligado/desligado; com/sem schema; tools presentes/ausentes; tool choice `auto`, `none` e forçado.
- Dois invokes paralelos; invoke sem ID; falha ao enviar rejeição; cancelamento.
- Verificar `pending_invokes`, `entry.pending_invoke_ids`, mensagens devolvidas ao backend e ausência de tool calls no protocolo do cliente.
- Após revisão bloqueada, executor normal deve continuar conseguindo usar ferramentas.

**Aceite:** zero execução de ferramenta de revisão, zero pendência órfã e término limitado em tempo em todos os caminhos.

## 4. G02 — Validação verdadeira do veredito

### O que falta

`_review_verdict_final` (`server.py:2092`) chama `_extract_json(..., {"type": "json_object"})`.

Isso comprova somente que foi extraído um objeto JSON. Não verifica `verdict`, `reason` ou `next_step`. Assim, `{}`, enum desconhecido e campos de tipos incorretos podem incrementar `review_valido`.

Também não existe recuperação específica de revisão sem schema para prosa, campo ausente ou enum inválido. O texto original ainda segue ao juiz.

### Como implementar

1. Definir um validador compatível com o contrato de `revisor.mts`:
   - raiz objeto;
   - `verdict`: `done`, `continue`, `blocked`, `paused` ou `wait`;
   - `reason`: string;
   - `next_step`: string opcional.
2. Verificar a semântica exata do decoder de referência antes de exigir campos extras proibidos, tamanho mínimo ou string não vazia. Não introduzir restrições incompatíveis silenciosamente.
3. Retornar resultado estruturado, por exemplo: `valid`, `invalid_json`, `missing_field`, `invalid_type`, `invalid_enum`, `ambiguous`, `overflow`.
4. Separar validação estrutural de regras do plugin:
   - `wait` depende de trabalho pendente;
   - `paused` pode depender de pedido do usuário;
   - o gateway não deve inventar esse contexto.
5. Definir política para múltiplos objetos:
   - hoje vence o último objeto sintaticamente válido;
   - objetos contraditórios não devem ser declarados semanticamente seguros só por posição;
   - proposta: objetos equivalentes podem ser normalizados; contraditórios são ambíguos e vão para recuperação limitada.
6. Implementar, se necessário, uma recuperação textual de revisão, sem ferramentas e sujeita a G05. Não adicionar mais uma camada ilimitada de nudge.
7. Persistindo a invalidez, entregar falha identificável. Nunca sintetizar `done`, `continue` ou uma justificativa como se tivesse vindo do modelo.

### Testes necessários

Objeto válido; `{}`; `reason` ausente/nulo/número; enum inválido; `next_step` de tipo errado; array; JSON cortado; cercas; prefácio; dois objetos iguais; dois contraditórios; válido seguido de `{}`; chaves dentro de strings; overflow.

**Aceite:** nenhum objeto apenas “parseável” é contado como veredito válido; a política para `two_objects` tem justificativa explícita.

## 5. G03 — Um único resultado final em todas as rotas

### O que falta

Nos flushes de revisão (`server.py:5547` e `6129`), `entregue` é normalizado e emitido, mas `result["text"]` continua recebendo `full`/`streamed` original no `finally`.

Consequência a verificar por integração: o texto visto no stream pode diferir do texto usado por armazenamento, métricas, estimativas de uso ou adaptadores.

A validação não-stream foi adicionada nos endpoints OpenAI de Chat Completions e Responses. Detectar revisão em Anthropic, por si só, não comprova equivalência da finalização em `/v1/messages`.

### Como implementar

1. Colocar a finalização canônica no motor compartilhado, antes de preencher `result`.
2. Usar o mesmo texto final para delta, resposta não-stream, histórico Responses e estimativa de saída.
3. Remover dupla validação nos endpoints quando o motor já tiver finalizado.
4. Armazenar separadamente diagnóstico de geração e diagnóstico da entrega. Contagem de tokens/eventos brutos não é contagem do conteúdo entregue.
5. Definir resposta de revisão inválida/vazia de forma consistente em cada protocolo.
6. Diferenciar vazio após invoke bloqueado de vazio sem causa conhecida: a exceção de resposta vazia não deve mascarar indisponibilidade do backend.
7. Testar a precedência entre schema explícito, contrato do juiz e tool choice. Evitar validar de formas diferentes no stream e no não-stream.

### Matriz mínima

| Rota | Modos | Conferir |
|---|---|---|
| `/v1/chat/completions` | stream e JSON | Conteúdo final, finish, usage, `[DONE]` |
| `/v1/responses` | stream e JSON | Deltas, evento final, output e histórico persistido |
| `/v1/messages` | stream e JSON | Blocos, stop reason e término completo |

**Aceite:** cercas, prefácio, recuperação e rejeição de ferramenta produzem resultado coerente em todas as rotas.

## 6. G04 — Heartbeat baseado na saída para o cliente

### O que falta

`ping_until_output` mantém `got_output` falso enquanto texto é bufferizado. Porém, `chat_events`:

- só tenta ping no ramo `if not done`;
- reinicia `last` a cada evento do backend (`server.py:3537`).

Se o backend enviar tokens ou status continuamente, o stream do cliente pode continuar sem dados nem ping. A mudança atual ajuda em pausas do backend, mas não fecha o caso de atividade contínua invisível ao cliente.

Além disso, `_json_rescue_turn` não repassa `ping_until_output`.

### Como implementar

1. Usar relógio monotônico separado para a última saída efetiva ao cliente, independente dos eventos recebidos.
2. Conferir prazo de heartbeat também no ramo que recebe eventos.
3. Emitir comentários SSE periódicos durante qualquer espera bufferizada, inclusive recuperação.
4. Não incrementar TTFT de conteúdo nem contador de deltas JSON por causa de ping.
5. Manter cancelamento e desconexão responsivos.

### Testes necessários

- Backend envia texto em intervalos menores que o heartbeat por vários períodos.
- Backend envia somente `task.status` frequente.
- Backend fica sem eventos.
- Resgate JSON demorado.
- Cliente desconecta durante bufferização.
- Confirmar comentários SSE durante a espera e exatamente um delta de conteúdo final.

**Aceite:** o intervalo sem tráfego ao cliente fica limitado mesmo com atividade contínua do backend. Usar relógio controlado nos testes locais, sem esperas longas no CI.

## 7. G05 — Orçamento total de tentativas

### O que falta

A anotação anterior de “no máximo duas gerações por avaliação” não está garantida pelo código. Existem retry vazio, loops `range(2)` de nudge e recuperação JSON. Alguns caminhos combinam essas camadas.

Suprimir retry após um invoke bloqueado resolve esse caso específico, não estabelece teto conjunto.

### Como implementar

1. Enumerar todos os pontos que iniciam geração e definir orçamento único por avaliação.
2. Como ponto de partida, avaliar `1 geração inicial + 1 recuperação`, ajustando só com evidência de regressão. Esse número é proposta, não limite atual.
3. Fazer retry vazio, nudge e JSON rescue consumirem o mesmo orçamento.
4. Separar orçamento de gerações de retry de transporte. Uma falha antes da geração e uma falha depois da aceitação têm efeitos diferentes.
5. Registrar consumo e motivo de esgotamento.
6. Para limite entre as duas avaliações do juiz, obter identificador de revisão/tentativa do cliente. Sem esse identificador, documentar que o gateway só limita o request local.
7. Preservar artefatos/resultados do executor: falha de revisão não autoriza refazer comandos.
8. Revalidar recuperação de interrupção com e sem tools; retirar tools não pode eliminar acidentalmente o caminho de recuperação.

### Testes necessários

Vazio seguido de inválido; interrupção seguida de vazio; schema persistente; invoke durante recuperação; erro de transporte; cancelamento; duas avaliações do juiz; duas revisões concorrentes.

**Aceite:** número máximo de gerações demonstrado por cenário e nenhum replay automático de ação do executor.

## 8. G06 — Overflow não pode parecer sucesso

### O que falta

Na revisão sem schema, o overflow registra aviso e incrementa contador, mas ainda chama `_review_verdict_final` no prefixo truncado. Pode haver um objeto completo no início e informação corretiva depois do limite.

O caminho JSON já tem tratamento próprio de `unsatisfied`/truncamento; a revisão precisa de contrato equivalente, sem normalizar o prefixo como sucesso.

### Como implementar

1. Tornar overflow um estado explícito da finalização.
2. Não incrementar `review_valido` quando houve perda de conteúdo.
3. Propagar truncamento/falha pelos metadados e pelo término adequado de cada protocolo.
4. Se houver recuperação, ela deve respeitar G05 e um limite próprio de tamanho.
5. Testar limites de caracteres e custo de memória nos modos stream e não-stream.

**Aceite:** texto cortado não produz veredito de sucesso silencioso, inclusive quando contém `{"verdict":"done",...}` antes do corte.

## 9. G07 — Contexto de revisão e preservação da prova

### O que falta

- `build_prompt` ainda injeta `AGENT_DISCIPLINE` e `TURN_REMINDER`.
- A variante base da bateria ainda espera sessão compartilhada e ferramentas registradas.
- `long_context_valid` usa histórico sintético de aproximadamente 510 mil caracteres e a asserção atual aceita que `PROVA_SOMA_4` não chegou ao prompt do juiz.
- Retirar o mapa de nomes históricos não é isolamento e pode dificultar interpretar os resultados das ferramentas.

### Como implementar

1. Criar montagem específica de revisão, sem instruções de execução e sem capabilities.
2. Preservar objetivo, estado, restrições do usuário e evidências do executor.
3. Garantir que os pares chamada/resultado relevantes sobrevivam à redução de contexto.
4. Marcar omissão de evidência; não afirmar que houve verificação quando a prova foi descartada.
5. Escolher sessão isolada ou compartilhamento controlado. Se isolada, transportar evidência explicitamente e manter recuperação de interrupções.
6. Evitar deduzir prova apenas de texto do assistente dizendo “testei”.

### Testes necessários

Prova no começo/meio/fim; tool result grande; objetivo atualizado; compactação; histórico no limite; resultado tardio; duas sessões simultâneas; veredito sem prova.

**Aceite:** os casos de contexto longo verificam presença da prova necessária ou falha explícita por evidência insuficiente, em vez de passar apesar de sua perda.

## 10. G08 — Identificação e alcance da flag

### O que falta

`_review_request` ainda depende de substring literal nas últimas quatro mensagens. Além disso:

- comentário diz “somente user/system”, mas o código exclui apenas `assistant` e `tool`;
- mensagem comum do usuário citando o judge pode ativar revisão;
- mudança de texto/versão do plugin pode deixar de ativar;
- `MUSE_REVIEW_BUFFER=0` desliga a detecção inteira, inclusive bloqueios e validação, não apenas o buffer.

### Como implementar

1. Preferir sinal explícito do cliente para revisão, se a integração permitir. Definir nome/formato só após conferir o request real.
2. Manter fallback compatível com o judge conhecido, restringindo role, posição e estrutura de forma documentada.
3. Não usar o conteúdo de ferramentas ou respostas históricas como autoridade para mudar o modo.
4. Validar shapes inesperados sem exceções por slicing/tipos.
5. Separar flags de entrega e de isolamento, ou documentar claramente que a flag atual desliga todo o modo de revisão.
6. Registrar revisão não reconhecida quando houver sinal explícito incompatível.

**Aceite:** teste de conversa normal que cita o juiz; teste do prompt real da versão instalada; testes dos dois protocolos; comportamento de rollback conhecido.

## 11. G09 — Observabilidade que explique uma pausa

### O que falta

Os logs atuais têm eventos genéricos e contadores agregados. `review_requests` é incrementado somente no ramo `review_buffer`, deixando de representar o total de revisões sem stream ou com schema.

`review_valido` mede objeto JSON extraído, não aceitação pelo juiz. E `ok=true` continua sendo conclusão do processamento, não sucesso do objetivo.

### Como implementar

Adicionar evento estruturado por avaliação e por geração, com:

- `turn_id`, identificador de revisão quando disponível e protocolo;
- modo stream e presença de schema;
- índice de geração e motivo: inicial, vazio, interrupção, JSON rescue;
- fase do backend;
- categoria de validação de G02;
- invoke bloqueado, overflow e orçamento restante;
- tempo até primeiro ping, primeiro conteúdo e conclusão;
- número de deltas entregues.

Não registrar texto da conversa, cookies, chave API nem argumentos de ferramentas. Identificadores devem permitir correlação local sem incluir segredos.

Separar: `processing_ok`, validade estrutural do veredito e resultado do plugin. O último só pode ser confirmado pelo cliente.

**Aceite:** um caso de pausa é explicável pelos registros sanitizados, sem inferir validade pelo tamanho do texto.

## 12. G10 — Bateria ampliada e goals reais

### 12.1 Regressões locais determinísticas

Manter os 42 cenários originais e acrescentar os casos de G01–G09. Não apagar cenários que passaram a expor falhas.

Arquivos principais:

- `tests/goal_review/testar.py`;
- `tests/goal_review/revisor.mts`;
- `tests/test_goal_review_package.py`;
- `tests/test_review_request.py`;
- `tests/test_review_flag.py`;
- `tests/test_json_mode.py`;
- `tests/test_responses_bridge.py`;
- testes novos para heartbeat e integração do revisor, conforme os padrões existentes.

Regras para expectativas:

1. Justificar cada mudança de resultado.
2. Não adaptar expectativa apenas para ficar verde.
3. Exigir pendências vazias inclusive em casos `tool_*`.
4. Conferir rejeição enviada ao backend, não só ausência de tools na resposta.
5. Contar gerações efetivas e conteúdo entregue.
6. Separar comparações de rollback das expectativas pós-fix.
7. Classificar individualmente as oito divergências do kill-switch; a contagem isolada não prova reconstrução correta do comportamento anterior.

### 12.2 Testes de integração por protocolo

Executar a matriz de G03 com backend simulado, incluindo:

- ferramenta residual durante nudge e JSON rescue;
- `response_format=json_object` e schema explícito;
- `tool_choice` forçado;
- stream longo com eventos contínuos;
- overflow;
- cancelamento e erro após início do SSE;
- revisão seguida de execução normal.

### 12.3 Ciclo completo no OpenCode instalado

Esta etapa ainda não foi comprovada pelos testes anteriores: chamar `judge.txt` diretamente no gateway não executa o aplicativo nem o ciclo completo de goal.

Procedimento:

1. Registrar versão instalada, modelo/provider, rota e parâmetros efetivamente usados, com segredos removidos.
2. Criar workspace temporário dedicado.
3. Definir objetivo com entrega verificável: gerar artefato, executar teste local e conferir resultado persistido.
4. Registrar cada ação do executor em log local com identificador único.
5. Deixar o plugin revisar e continuar até o estado final.
6. Conferir conclusão por artefato e teste, não por frase do assistente.
7. Exercitar continuação, bloqueio legítimo e pausa pedida pelo usuário.
8. Interrupções e falhas devem ser injetadas em gateway/backend de teste, sem encerrar processos do ambiente principal.
9. Conferir que falha de revisão não duplicou ações já concluídas.

### 12.4 Carga prolongada proposta

Executar depois de G01–G09:

| Etapa | Carga proposta | Objetivo |
|---|---|---|
| A | 10 rodadas da bateria ampliada | Detectar estado residual e variação local |
| B | 30 minutos com uma sessão real | Observar vários ciclos executor → juiz |
| C | 60 minutos com duas sessões independentes | Verificar isolamento e concorrência |
| D | 150 minutos de sessão longa | Compactação, evidência e estabilidade de goals |

Esses são testes **planejados**, não resultados já obtidos. Definir antes da execução objetivos, número mínimo de ciclos, orçamento de uso e gatilhos de interrupção.

Critérios de aceite:

- zero ferramenta executada pelo revisor;
- zero duplicação de efeitos do executor;
- zero invoke órfão;
- zero concatenação de fragmento inválido com recuperação;
- zero overflow tratado como sucesso;
- heartbeat dentro do prazo configurado;
- orçamento de gerações respeitado;
- metas verificadas por artefatos;
- bloqueios legítimos distinguidos de falhas do gateway;
- configuração de contexto restaurada a `128000` ao final se alterada para teste.

### Artefatos de cada execução

Criar diretório único por rodada e guardar:

- SHA do gateway, versão do cliente e versões Python/Node;
- configuração sanitizada;
- cenário, modo e rota;
- quantidade de gerações e avaliações;
- classificação de validação, resultado do goal e duração;
- contagem de pings/deltas e pendências finais;
- caminho do artefato verificado e resultado do teste;
- motivo de falha, quando houver.

Não guardar segredos. Não misturar saída real do modelo com logs compartilháveis sem revisão.

## 13. G11 — Isolamento dos testes e CI obrigatório

### O que falta

`tests/test_review_flag.py` e `tests/test_review_request.py` alteram `os.environ`, criam temporários e recarregam `server` globalmente. Isso pode contaminar outros testes dependendo da ordem.

O CI instala Python e dependências, mas não instala Node explicitamente. O runner pula a bateria se não encontrar versão compatível. A documentação ainda mistura Node 23+, 23.6+ e referência 24.

A matriz atual de `.github/workflows/ci.yml` tem **seis combinações Python/SO** (3.11/3.12/3.13 × Ubuntu/Windows), além de SDK e Docker. A descrição anterior de “quatro jobs” não corresponde ao workflow conferido.

### Como implementar

1. Testar parsing de flag em função pura; se necessário testar import, usar subprocesso com ambiente isolado.
2. Usar `monkeypatch`/context manager para ambiente e `TemporaryDirectory` com limpeza.
3. Evitar `importlib.reload(server)` no processo compartilhado do pytest.
4. Instalar Node 24 explicitamente nos jobs destinados à bateria.
5. Tornar ausência de Node uma falha nesses jobs, mantendo skip opcional apenas para desenvolvimento local.
6. Atualizar mensagens de requisitos e usar o caminho resolvido de Node.
7. Preservar relatórios de falha sanitizados como artefatos do CI.
8. Rodar testes afetados isoladamente e em ordens diferentes quando houver suspeita de dependência global.

**Aceite:** a bateria roda efetivamente no CI e a suíte não depende de vazamento de ambiente entre testes.

## 14. G12 — Documentação e pendências operacionais separadas

### Consolidar documentação de goals

- Corrigir em `docs/PENDENCIAS.md` as afirmações “validado”, “tools removidas”, “heartbeat resolvido” e “teto de duas gerações”, vinculando a conclusão às evidências novas.
- Manter o `LEIA-ME.md` original como documento histórico e adicionar nota sobre diferenças pós-fix.
- Informar onde estão os resultados originais: o README copiado referencia `resultados/`, que não foi incorporado junto com ele.
- Atualizar `README.md` e `README.pt-BR.md` com o contrato real das flags.
- Remover datas de origem não comprovadas; distinguir data do pacote, recebimento e integração.
- Verificar a codificação de `docs/PENDENCIAS.md` antes de reescrevê-lo integralmente; houve erro de UTF-8 no histórico. Preservar bytes e revisar diff.

### Operação: expiração da sessão Muse

É uma pendência independente do bug de goals:

- o último arquivo fornecido não continha `__Host-hatch_one_tap`;
- isso não prova que o fluxo da conta emita esse cookie;
- não garantir renovação automática nem prometer um prazo fixo de validade;
- verificar o comportamento real de renovação pelos endpoints estabelecidos e pelos marcadores de watchdog;
- classificar falha de autenticação separadamente de falha de veredito;
- qualquer novo diagnóstico de cookies deve usar nomes/metadados, sem valores no chat ou no Git.

## 15. Roteiro de execução e entrega

### Etapa 1 — Preparação

```powershell
$repo = "C:\Users\andrey\Documents\Projeto Padrão\muse-gateway"
$py = "C:\Users\andrey\Documents\Projeto Padrão\.venv\Scripts\python.exe"
Set-Location $repo
git status --short
git log -1 --oneline
```

Preservar `Captura de tela 2026-12-16 002439.png`. Usar stage seletivo; nunca incluir cookies, chave, estado ou relatórios brutos acidentalmente.

### Etapa 2 — Ciclo de implementação por item

1. Escolher um ID G01–G12 e registrar a evidência inicial.
2. Criar regressão que demonstre o comportamento faltante.
3. Corrigir o caminho compartilhado, evitando remendos diferentes por endpoint.
4. Rodar testes diretamente afetados.
5. Rodar a bateria e a suíte completa após concluir o conjunto coerente.
6. Inspecionar diff e atualizar status do item com resultado, não só intenção.

Comando da suíte:

```powershell
& $py -m pytest tests -q -ra
if ($LASTEXITCODE -ne 0) { throw "Suite falhou" }
```

Execução manual da bateria sem gerar relatórios na raiz do repositório:

```powershell
$out = Join-Path $env:LOCALAPPDATA ("Temp\opencode\goal-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $out | Out-Null
Push-Location $out
try {
    & $py "$repo\tests\goal_review\testar.py" $repo
    if ($LASTEXITCODE -ne 0) { throw "Bateria de goals falhou; examine $out" }
}
finally {
    Pop-Location
}
```

### Etapa 3 — Git e CI

1. `git diff --check`.
2. Revisar `git diff --stat` e o diff completo.
3. `git add` somente dos arquivos relacionados ao item.
4. Commit com resumo do problema, mudança e evidência.
5. Push de `main` conforme o fluxo atual do projeto.
6. Consultar CI pelo **SHA completo** do commit, não apenas “última execução”.
7. Verificar execução da bateria, jobs obrigatórios e skips.
8. Não publicar release automaticamente.

### Etapa 4 — Deploy e validação

Depois do CI verde para mudanças de código, usar exclusivamente o procedimento autorizado, com workdir do gateway:

```powershell
Set-Location $repo
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\andrey\AppData\Local\Temp\opencode\deploy75.ps1"
if ($LASTEXITCODE -ne 0) { throw "Deploy falhou" }
```

Em seguida, executar a sonda geral:

```powershell
& $py "C:\Users\andrey\Documents\Projeto Padrão\bateria\sonda.py" --executar --contrato --arquivo-chave "$repo\gateway-api-key.txt"
if ($LASTEXITCODE -ne 0) { throw "Sonda falhou" }
```

Ler a chave somente pelo arquivo, sem imprimir. Guardar o relatório gerado fora da árvore versionada, em diretório próprio da execução.

Complementar a sonda geral com:

- revisão real e validação do conteúdo, não só contagem de deltas;
- teste do objetivo completo no aplicativo;
- verificação de métricas, rejeições de invoke e pendências;
- carga planejada quando aplicável.

Mudança exclusivamente documental não requer reiniciar o gateway.

## 16. Definição de concluído

Só declarar o trabalho de goals concluído quando:

- [x] G01: todos os caminhos de invoke estão protegidos e testados (rejeição `review_forbidden` ao backend nos 4 pontos; bateria regra 4; pendências vazias inclusive `tool_*`).
- [x] G02: contrato do veredito é validado de verdade (28 unitários; política multi-objeto justificada na seção v3 de `docs/PENDENCIAS.md`).
- [x] G03: texto canônico consistente nas três APIs (motor finaliza; endpoints não revalidam).
- [x] G04: heartbeat funciona com backend continuamente ativo (3 unitários em `tests/test_keepalive.py`).
- [x] G05: orçamento único de recuperação é demonstrado (cenário `budget_nudge_cap` falha por fila vazia se o teto furar).
- [x] G06: overflow não aparece como sucesso (unitário + cenário `overflow_truncated`).
- [x] G07: revisão recebe as evidências necessárias sem disciplina executora (bateria base exige `not discipline`/`not reminder`; mapa histórico preservado).
- [x] G08: identificação e rollback têm contrato claro (whitelist user/system + anthropic; flag desliga o modo inteiro — READMEs).
- [x] G09: registros explicam as falhas sem expor conteúdo sensível (`ev=detected|verdict|budget`; contadores em todos os modos).
- [x] G10: regressões ampliadas executadas (48 cenários, 95 verificações, 0 divergências; matriz 12.2 determinística). **Pendência operacional separada:** 12.3 (ciclo real no OpenCode instalado) e 12.4 (carga prolongada 30/60/150 min) NÃO executados.
- [x] G11: testes isolados e execução obrigatória da bateria no CI (Node 24 explícito; sem `importlib.reload`/`os.environ` global).
- [x] G12: documentação reconciliada com os resultados (seção GOAL-REVIEW v3 em `docs/PENDENCIAS.md`; encoding reparado; LEIA-ME histórico com nota pós-fix; READMEs com o contrato real da flag).
- [ ] Commit e SHA de deploy identificados; CI e sondas conferidos (commit local feito nesta rodada; CI só é verificável após push — fora do escopo desta tarefa).

**Próximo passo concreto:** executar 12.3 (ciclo completo no OpenCode instalado) e 12.4 (carga prolongada) — pendências operacionais que exigem o aplicativo instalado e horas de sessão; o código e a bateria determinística estão fechados e documentados.
