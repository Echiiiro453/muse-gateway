# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) (adaptado),
versionamento SemVer.

## [Não lançado]

## [0.11.10] - 2027-01-01

- Linux: `install.sh` instala dependências em ambiente virtual do usuário, cria `~/.local/bin/muse-gateway`, mantém o estado fora do projeto e permite iniciar com `--start`. `--rtc` inclui as dependências opcionais de voz.
- O CI no Ubuntu instala as dependências em um diretório temporário e verifica a inicialização sem cookies.

## [0.11.9] - 2027-01-01

- Bloqueia chamadas enquanto o usuário pede para aguardar confirmação em português ou inglês, inclusive após checkpoint. Reconhece revogações explícitas de somente leitura seguidas de autorização para editar os arquivos.
- Preserva o diagnóstico e remove o anúncio de escrita pendente em cópia isolada. Ao esgotar retomadas, mantém o aviso de tarefa incompleta sem repetir o anúncio após o diagnóstico.

## [0.11.8] - 2027-01-01

- Evita truncar chat, compactação e continuação quando o temporizador do texto retido acorda antes do prazo.
- Com ferramentas registradas e sem tarefa de mídia em andamento, aguarda até 60 s após o comentário pela próxima ação na mesma conexão, sem reenviar o pedido. A espera continua sujeita ao prazo global.

## [0.11.7] - 2027-01-01

- Mantém o início e o fim de uma instrução longa na compactação e conclui o fechamento da conexão substituída no cache de resumos mesmo sob cancelamento repetido.
- Reconhece outras formas de revogação, confirmação e retomada de tarefas em português e inglês. Suprime anúncios de gravação pendente ao esgotar tentativas.
- Recompõe invocações órfãs divididas entre frames e entrega repetições ao cache de presença.

## [0.11.6] - 2027-01-01

- Responses: `store:false` desliga o histórico local da resposta. Cada continuação exige a mesma chave de API e identificação de usuário. IDs antigos sem vínculo exigem reenvio do histórico sem o ID.
- Mantém a identidade de conversas incrementais, substitui instruções por turno, reconhece o ID de item de ferramenta reenviado e renova o prazo de uma hora no acesso autorizado. Sob pressão, remove primeiro versões antigas da mesma conversa.
- Recibos de teste: reconhece código de saída negativo em JSON e descarta contagens contraditórias de erros ou códigos de saída.

## [0.11.5] - 2027-01-01

- Corrige cancelamento durante troca de conexão, pré-aquecimento e encerramento de resumo. Preserva trecho do objetivo extenso na compactação.
- Transporte: isola invocações órfãs inválidas, deduplica após roteamento, limita linhas completas e preserva deltas iguais completos no mesmo frame.
- Responses: compara mídia e argumentos ao reconhecer histórico reenviado e recusa continuação vazia.
- Bloqueia chamadas após revogação explícita em português e inglês, inclusive com confirmação genérica posterior. Reconhece dispensas de somente leitura com autorização explícita e anúncios de escrita em inglês.
- Retoma anúncios de escrita de artefatos com destino explícito e sequências de ações após “Retomando do ponto salvo”, mantendo os controles de autorização.

## [0.11.4] - 2027-01-01

- Transporte: encerra a conexão após falha de decodificação, limita buffers de eventos, preserva deltas idênticos em frames distintos e tolera reenvio de fragmento idêntico durante montagem. O cancelamento de uma leitura de presença mantém a vaga ocupada até o fim da leitura.
- Responses: quando o armazenamento de uma resposta normal falha, o terminal informa `gateway_history_available: false`. Nesse caso, envie o histórico no próximo pedido.
- Pool: libera a vaga mesmo com cancelamento duplo, avisa quem espera quando sai a última pendência e trata registros inválidos na adoção de uma sessão.
- Permissões: separa checkpoints e notificações do pedido, preserva restrições em confirmações genéricas e retoma anúncios de gravação de relatório ou pedidos repetidos de autorização após ordem explícita.
- Contexto: histórico de Responses guarda marcadores de mídia em vez de dados inline; anexos antigos e resumos evitam resolução de mídia. A chave de conversa distingue mensagens developer e anexos, o que pode iniciar uma nova sessão para essas entradas na atualização.
- Entrega: recusa corpos de sucesso incompletos, evita encaminhar chamadas de outra sessão ou repetir IDs no roteamento estrito, reconhece mais recibos de timeout e separadores de milhar. Ajustes de validação de tarefas e vereditos citados.
- Voz e web: descarta áudio pré-admissão sem repetir a leitura, valida CRC das páginas Ogg, limita o tempo de upload e mantém citações intercaladas separadas por mensagem.
- Operação: scripts locais exigem loopback e bloqueiam redirects, o menu Windows evita encerrar processos por porta, a regeneração usa aleatoriedade do sistema e a rota de depuração exige `MUSE_DEBUG_ROUTES=1`.

## [0.11.3] - 2027-01-01

- Compactação: separa até duas conexões de resumo das vagas de conversa, inclusive quando o resumo começa antes do último agente. A espera por resumo tem aviso próprio.

## [0.11.2] - 2027-01-01

- Retomada após ferramenta: detecta anúncios informais de cópia em português e aplica a conferência de destino em caso de timeout.

## [0.11.1] - 2027-01-01

- Compactação concorrente: a espera pela conexão temporária exclusiva passa de 10 para 60 segundos. Os turnos comuns mantêm a espera anterior e nenhum pedido é reenviado.
- Permissões: reconhece mais formas explícitas de revogar somente leitura e dispensar espera por aprovação em português e inglês, preservando restrições adicionais.

## [0.11.0] - 2027-01-01

- Compactação: uma conexão temporária extra, exclusiva para resumos quando as vagas estão ocupadas, sem registro de ferramentas. O corte preserva a instrução final e reserva espaço para indicar omissões e manter o fim de evidências extensas.
- Autorizações: notificações de tarefas não substituem o pedido do usuário. A política distingue restrições revogadas explicitamente de restrições ainda ativas, recusas e condições.
- Retomada: novos casos de anúncios informais após ferramentas, preservação de diagnósticos, filtros de voz e web, JSON estrito e proteção contra vereditos citados.
- Contexto: pedidos repetidos e fragmentos iniciais de assistente em Responses, erros de ferramenta Anthropic e estimativa de tokens antes do corte incluindo ferramentas.
- Histórico: preserva a ordem dos blocos de texto e ferramentas, sinaliza cortes após 200 partes, mantém a abertura diante de um bloco intermediário excessivo e remove apenas a sobreposição entre o fim do histórico e o início do novo turno em Responses.
- Retomada em oito idiomas com testes de negações e resultados concluídos. A revisão diferencia um conflito real de um `next_step` vazio ou ausente.

## [0.10.4] - 2027-01-01

- Corrigido o registro de parâmetros `array` em ferramentas como `AskUserQuestion`, `question` e `TodoWrite` (#15). Listas usam o código nativo 6 e objetos continuam com 5. O Gateway preserva listas aninhadas e rejeita objetos no lugar de listas declaradas antes de encaminhar a chamada ao cliente.
- A validação de listas considera alternativas `anyOf` e `oneOf` e evita percorrer cada elemento de listas de tipos escalares simples.

## [0.10.3] - 2027-01-01

- Páginas iniciais em inglês e português com [guias por assunto](docs/README.md), exemplos de clientes, mídia, voz e diagnóstico. Os relatórios e patches antigos ficam no [arquivo histórico](docs/archive/README.md).
- Exemplo de ferramenta com catálogo fictício e configuração do OpenCode V1 por referência à variável de ambiente. Corrigida a documentação dos limites de anexos e do acesso à mídia.
- [Guia de contribuição](CONTRIBUTING.md), formulários de issues, modelo de pull request e testes de navegação e exemplos.

## [0.10.2] - 2026-12-31

- Corrige a capitalização de ferramentas no Claude Code e nos demais adaptadores (#12). O Gateway usa os nomes do pedido atual, prioriza o ID exato e só aceita variações de caixa sem ambiguidade. Chamadas fora da lista autorizada são rejeitadas.

## [0.10.1] - 2026-12-31

- Integração experimental de voz do OpenCode por WebSocket, com credencial local de uso único e áudio PCM16 a 24 kHz. [Configuração e limites](docs/realtime.md).
- Removido o limite de duração da chamada nativa no Gateway e no cliente Python. `--seconds` permanece opcional. O ditado continua com seus limites próprios.

## [0.10.0] - 2026-12-31

- Chamada nativa experimental por `WS /v1/realtime/native`, em Python com WebRTC/Opus e sinalização ULLC da sessão Muse. Desativada por padrão. Exige `requirements-rtc.txt` e consentimento para áudio sem filtro. [Instruções](docs/realtime.md).

- Anexos de áudio nos três protocolos, retorno por link de mídia, síntese e transcrição autenticadas. Veja [formatos e limites](docs/audio-web.md).
- `web_links` extrai até 100 links visíveis da mesma origem na leitura direta de HTML.
- Conversa de até seis turnos na mesma sessão de chat com `--turns`; Enter pode silenciar a reprodução no cliente Windows.

- `reply: "text"` retorna a resposta do Muse sem pedir síntese ao provedor. O cliente oferece leitura local em português do Brasil no Windows (`--reply-local`), blocos de 40 ms e encerramento por Enter ou pausa configurável.

- Resposta falada opcional em `/v1/realtime`: `reply: "voice"` prepara uma sessão durante o ditado, envia somente a transcrição final ao chat e transmite PCM16 mono a 24 kHz. O cliente de exemplo usa `--reply`.

- Ditado experimental em `WS /v1/realtime` via Voyager, com PCM16 ou Ogg Opus, parciais, final e cancelamento. Exige chave em header e conexão local, sem `Origin`. Limite de duas sessões simultâneas e três minutos de áudio por turno.

- `muse-web` preserva citações HTTPS nativas em `gateway_web.citations` e recupera respostas cujo link veio apenas em um evento de citação. O Gateway não faz download desses links.
- `gateway_web.presented_links` distingue cartões de links das citações da sessão.
- Entrada experimental de MP4 nos três protocolos, com validação estrutural e os limites existentes de anexos.
- Alias experimental `muse-web` para consultas com fontes em sessões isoladas, sem ferramentas locais. O acesso em tempo real depende do backend.
- `web_url` lê HTML, texto, Markdown ou JSON público com até três redirecionamentos HTTPS revalidados. `web_offset` seleciona o trecho, `web_quote` exige citação conferida e `gateway_web` informa a origem e os limites da leitura.
- Corrigido o envio de instruções junto de anexos: o texto agora integra a lista `items`, evitando que o serviço o descarte. Tentativas permitidas preservam o mesmo corpo.
- O histórico de Responses substitui URLs remotas de `input_file` e vídeos identificados por marcadores, evitando guardar links assinados de arquivo.

## [0.9.1] — 2026-12-31

### Corrigido
- Reconhecimento de promessas de cópia, etapas em lotes, restrições e avisos
  de recuperação em inglês, espanhol, francês, alemão, italiano, chinês e japonês.
  Resultados estruturados de timeout também podem interromper uma repetição.
- Preservação de inventários ao retomar promessas de cópia e organização de
  arquivos. Repetir o inventário não confirma a ação prometida.
- Recuperação de etapas implícitas após ferramentas, como a geração de índices
  e relatórios. Ofertas condicionais e consultas não exigem uma nova ação.
- Bloqueio da repetição imediata de uma operação após tempo limite reconhecido.
  A retomada orienta a conferir o destino e restringe as chamadas automáticas.

## [0.9.0] — 2026-12-31

### Adicionado
- Migração do estado para um diretório externo por instância.
- Verificação de relatos de testes com base nos resultados das ferramentas e
  interrupção de tentativas idênticas após duas falhas iguais no modo `on`.

### Corrigido
- Recuperação de promessas de ação em português, preservando diagnósticos e
  exemplos de código nas respostas HTTP e SSE.
- Tratamento de envios com resultado incerto, retomadas de respostas
  interrompidas e reutilização de identificadores de chamadas rejeitadas.
- Renovação de cookies, continuidade dos resumos de compactação e leitura
  de permissões no Windows.

## [0.8.0] — 2026-12-25

### Adicionado
- Revisão de goals com veredito único validado, bloqueio de invokes do
  revisor, controle de orçamento e evidências vinculadas à sessão.
- Rota isolada de compactação, guia de continuidade e contrato opcional
  `gateway_task` para acompanhamento de tarefas.
- Backup/restore com manifesto, snapshots SQLite, staging e rollback de
  publicação; readiness e diagnóstico de sessão expirada.
- Assistente Windows e workflow manual de empacotamento portátil.
- Laboratório de skills, contratos de mídia via ASGI/SDK e ensaios offline
  de estabilidade, concorrência e retomada após reinício.

### Corrigido
- Revisão JSON vinculada à raiz, com recusa de duplicatas decisórias,
  profundidade excessiva, inteiros fora do limite do parser e constantes
  não JSON; paridade entre respostas com e sem stream.
- Preservação de sessões ativas, expiração e locks; journal de continuações
  e tratamento de resultados incertos para evitar reenvio indevido.
- Backup de bancos vivos e externos, consistência dos snapshots e rollback
  após interrupção da publicação de arquivos restaurados.
- Versão interna e diagnóstico alinhados à versão publicada.
- **Expiração com timestamps gigantes**: `math.isfinite(10**400)` levanta
  `OverflowError`, que derrubava o loop de expiração de sessões; timestamp
  não finito agora é tratado como inválido (fail-safe, sessão expira).
- **Journal de turnos reabertos**: a reabertura mantinha a posição antiga
  na ordem de replay e um `end` sem ID fechava o turno errado; a fila de
  replay usa `OrderedDict` e a reabertura entra no fim.
- **Turn policy (promessas pendentes)**: substantivos como "Conferência
  concluída." disparavam nudge/recover e uma segunda geração; o detector
  agora só reconhece formas verbais (verificar/conferir/checar) e o
  resultado aceita feminino/plural ("concluída", "corrigidas").
- **`/v1/images/generations`**: mídia extraída dos eventos estruturados do
  turno (`delta.presentation`/`resources[]`) em vez do texto Markdown —
  vídeo, citação externa ou `/media/` ecoado no texto não é mais entregue
  como imagem gerada; dedup entre fontes/rounds mantido.

### Testes
- Regressões de expiração/journal (anexo da validação), sonda ASGI de
  6 conversas × 100 ondas, aceites de bytes de mídia (PNG/vídeo
  determinísticos via `b64_json` + `GET /media`) e sonda de rajada de
  32 consumidores com pool de 6 (mesma conversa serializa, pico 1).
- Base de funcionalidades validada em `1fa2523`: 2004 testes passaram,
  4 skips no Windows; carga simulada de 1000 pedidos sem erros; CI 8/8.
  Detalhes e limites na [auditoria de publicação](docs/archive/stability/AUDITORIA-NOITE-PUBLICACAO.md).

## [0.7.0] — 2026-12-18

### Adicionado
- Rate limiting por chave API, com token bucket e resposta 429.
- Consumo estimado em `/metrics`, com totais, buckets diários e sessões.
- Publicação de imagem Docker no GHCR por tag SemVer e smoke por digest.

### Corrigido
- Concorrência na gravação/renovação de cookies e contrato de cancelamento
  do probe de anexos.

## [0.6.0] — 2026-12-18

### Adicionado
- **JSON mode / structured outputs**: `response_format` (`json_object` e
  `json_schema`) no Chat Completions e `text.format` no Responses API.
  Extração/validação no gateway com um rescate automático; nunca fabrica
  JSON (unsatisfied marcado com `metadata.gateway_json_unsatisfied`).
  Schema sanitizado (tetos de 32KB/profundidade/nós, anotações removidas,
  keywords não suportadas → 400); stream agrupado no fim do turno em json
  mode (preço da garantia de parseabilidade); tool calls continuam
  permitidos; `usage` inclui a instrução injetada e o turno de rescate.

## [0.5.0] — 2026-12-18

Primeira release oficial. O gateway expõe a sessão do browser Muse como API
compatível com OpenAI (Chat Completions + Responses) e Anthropic Messages,
via tunnel Noise + protobuf, sem browser automático em runtime.

### API e protocolo
- Chat Completions, Anthropic Messages e `/v1/responses` (Responses API,
  compatibilidade com Codex) sobre o mesmo backend Muse.
- Tool calling nativo: multi-invoke, resultado por `tool`/`invoke-result`,
  continuação sem rodada nova, rescate de turno (nudge, reannouncer,
  orphan invoke purge em duas fases), `tool_choice` tratado no gateway.
- Anexos além de imagem: `input_file`/`file`/`document` inline com
  allowlist por magic bytes e fetch manual anti-SSRF; continuação
  carrega resultado só como texto; anexo novo entra em rodada nova.
- Geração de mídia: `delta.presentation` reescrito para `/media/<token>`
  (proxy de bytes com dedup, refcount, mime allowlist, anti-traversal),
  `/v1/images/generations` e fallback `resources[]`.
- Usage estimado por heurística documentada quando o backend não reporta
  consumo de entrada.

### Confiabilidade
- Keepalive de cookies (rotação a cada 600s, validação de cookies
  RFC 6265, jar canônico com domínio/path reais, sincronização de
  remoção arquivo↔jar, tmp exclusivo + `O_EXCL` + `fsync`).
- Pool de conexões com prewarm (standby FIFO anti-inanição), rescate
  de sessão zumbi, fail-fast 429, retry de transporte com política
  anti-reenvio após emissão observável.
- Store persistente de `previous_response_id` + journal de turnos.

### Segurança
- Tunnel Noise com `Authorization`/`Cookie` proibidos; middleware
  fail-closed; API key nunca em stdout.
- Hardening adversarial de presence/media/auth (denylist, cache,
  validação de traversal, CSP sandbox p/ SVG).
- Limitações documentadas no [histórico de pendências](docs/archive/reviews/PENDENCIAS.md) (LIMITACOES) e
  `docs/SECURITY.md`.

### Observabilidade e operação
- `/healthz`, `/metrics` (histórico rotativo O(1), tripwire de drift),
  watchdog interno + externo, dashboard `/live`.
- Docker (Dockerfile + compose + job de CI), `bench_latency.py`,
  gerenciador `iniciar_gateway.bat`.
- Probe de aceitação de anexos (`scripts/probe_attachment_acceptance.py`)
  com classificação ciente de cenário e smoke E2E opt-in
  (`scripts/e2e_smoke.py`).

### Qualidade
- Suite: 617 passed + 3 skip (3.12) / 596 passed + 24 skip (3.11);
  CI com job dedicado de contratos SDK (OpenAI/Anthropic reais).
- Revisões independentes (muse + gemini) com achados corrigidos;
  sondagem real comprovando leitura de DOCX/XLSX/PPTX/MD/CSV/JSON e
  leitura visual de PNG (marcador apenas em pixels).
