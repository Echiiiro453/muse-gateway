# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) (adaptado),
versionamento SemVer.

## [Não lançado]

### Corrigido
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
- Limitações documentadas em `docs/PENDENCIAS.md` (LIMITACOES) e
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
