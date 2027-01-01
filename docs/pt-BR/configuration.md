# Configuração

[Documentação](../README.md) · [English](../en/configuration.md) · [Operação](operations.md)

Defina as variáveis no processo que inicia `python server.py`. Consulte `python server.py --help` para ver as opções da linha de comando. Elas têm prioridade sobre as variáveis correspondentes. Serviços e tarefas agendadas podem usar outro ambiente.

## Instância e autenticação

| Opção ou variável | Padrão | Função |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Endereço de escuta. Mantenha a porta do host em loopback. |
| `--port` / `PORT` | `18081` | Porta de HTTP e WebSocket. |
| `--cookies` / `MUSE_COOKIES` | `cookies-muse.txt` | Arquivo Netscape. Caminhos relativos partem do diretório de trabalho. |
| `--session` / `MUSE_SESSION` | `auto` | Separa as conversas. `primary` ou um UUID fixo reutiliza uma sessão do Muse. |
| `--api-key` / `MUSE_API_KEY` | Arquivo gerado | Prefira o arquivo ou a variável; argumentos podem aparecer na lista de processos. |
| `MUSE_API_KEYS` | Vazia | Chaves adicionais separadas por vírgula. Todas acessam a mesma conta, com limites de requisições independentes. |
| `MUSE_STATE_DIR` | Raiz do projeto | Chave, sessões, IDs dos nós, tarefas, registros de turnos e banco padrão. |
| `MUSE_RESPONSES_DB` | `responses_store.db` no estado | Histórico SQLite da API Responses. |
| `MUSE_TURNS_JOURNAL` | Ligado | `0`, `off` ou `false` desativa a gravação em `turns_journal.jsonl`. |
| `MUSE_BUILD_SHA` | Ausente | Identificador opcional informado no deploy. |

## Conexões e prazos

| Variável | Padrão | Função |
| --- | --- | --- |
| `MUSE_MAX_CONNS` | `6` | Vagas no pool. Turnos ativos e chamadas pendentes ocupam vagas. |
| `MUSE_DEVICE_NAME` | `muse-gateway` | Prefixo dos dispositivos no Muse. |
| `MUSE_PREWARM` / `MUSE_PREWARM_N` | `1` / `2` | Prepara conexões com sessões vazias. Use `0` na primeira para desativar. |
| `MUSE_IDLE_CLOSE` | `900` s | Fecha conexões ociosas, exceto as de reserva e as com trabalho pendente. |
| `MUSE_KEEPALIVE_S` | `600` s | Renova os cookies periodicamente. `0` desativa. A persistência exige permissão de escrita. |
| `MUSE_SSE_KEEPALIVE_S` | `15` s | Comentários SSE durante a espera. `0` desativa. |
| `MUSE_CHAT_TIMEOUT` / `MUSE_CHAT_IDLE` | `300` / `90` s | Prazo total do chat e espera pelo próximo evento. |
| `MUSE_INVOKE_TTL` / `MUSE_INVOKE_TTL_FULL` | `110` / `360` s | Avisa o serviço sobre uma chamada sem resposta e depois remove a pendência. |
| `MUSE_RATE_LIMIT_RPM` / `MUSE_RATE_LIMIT_BURST` | `60` / RPM | Limite por chave para geração, áudio e admissão de voz. Zera ao reiniciar. RPM `0` desativa. |
| `MUSE_WATCHDOG_S` / `MUSE_WATCHDOG_FAILS` / `MUSE_WATCHDOG_TIMEOUT_S` | `120` s / `3` / `30` s | Intervalo entre verificações, falhas consecutivas para alerta e prazo de cada verificação. |
| `MUSE_DEBUG_ROUTES` | Desligada | `1` habilita `/debug/tasks`. As pilhas de execução podem revelar caminhos. |

## Ferramentas e recursos opcionais

| Variável | Padrão | Função |
| --- | --- | --- |
| `MUSE_AGENT_DISCIPLINE` | `1` | Inclui instruções para concluir tarefas e proteger a memória da conta. |
| `MUSE_TURN_POLICY` | `on` | Detecta respostas incompletas e tenta retomá-las quando possível. `legacy` usa regras anteriores. `observe` segue as regras anteriores e registra divergências. |
| `MUSE_TOOLS_LIST` | `0` | Inclui a lista de ferramentas no prompt. O registro nativo funciona separadamente. |
| `MUSE_REVIEW_BUFFER` | `1` | Identifica revisões, retém a resposta, bloqueia chamadas e valida o veredito. `0` desliga todo o modo de revisão. |
| `MUSE_NATIVE_VOICE` | Desligada | `1` habilita as [chamadas nativas](../realtime.md) com as dependências RTC. |
| `MUSE_ATTACH_TOTAL_MAX` | `31457280` bytes | Tamanho total dos anexos decodificados. Veja [mídia e cache](media.md). |
| `MUSE_PRESENCE` / `MUSE_PRESENCE_ROOTS` | `0` / `~/Downloads` | Nó separado de leitura e pastas permitidas, separadas por ponto e vírgula. |

**Ativar a presença muda quem pode ler arquivos.** Conversas no site e no app Muse passam a acessar pastas permitidas mesmo com a API local ociosa. Escolha uma pasta exclusiva com conteúdo compartilhável. O nó oferece `list_dir`, `stat`, `read_text`, `zip_list` e `zip_read_text`, com limites de caminhos, tamanho e frequência. Consulte o [guia de segurança](../SECURITY.md).

## Parâmetros do pedido

- `GET /v1/models` lista `muse` e `muse-web`. O [modelo de resumo](../COMPACTION.md) tem contrato próprio.
- Chat e Messages usam `messages`; Responses usa `input`. `stream: true` seleciona SSE. Saída estruturada, web e revisão podem aguardar a validação antes de enviar o texto.
- `tools` e `tool_choice` dependem do adaptador. Responses confere nomes obrigatórios, lista de permissões e paralelismo antes da entrega. O cliente controla a execução.
- `user` ou `metadata.user_id` ajuda a distinguir conversas. Mantenha um identificador estável e exclusivo por conversa. Veja [roteamento](architecture.md) e o [contrato de tarefas](../TASK_STATE.md).
- A saída JSON aceita `json_object` e um subconjunto de JSON Schema. Responses usa `text.format`. Palavras-chave sem suporte podem gerar `400`.
- Parâmetros como `temperature`, `top_p`, `max_tokens`, `seed`, `n`, penalidades e `logprobs` não controlam o modelo de chat do provedor. Sequências de parada não têm suporte. A geração de imagens tem regras próprias para `n`, `size` e `response_format`.
- Contagens de tokens podem ser estimadas (`estimated: true`). Use `x-request-id` no diagnóstico. Depois dos cabeçalhos SSE, confira o evento terminal para detectar erros.
