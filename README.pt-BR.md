# muse-gateway

Gateway local que expõe uma sessão logada do [Muse](https://muse.ai) (Meta)
como uma **API compatível com OpenAI e Anthropic**, com **tool-calling
nativo**, **sessões isoladas** e **visão** — falando o mesmo canal que a
extensão Chrome oficial usa.

Idioma: [English](README.md) | **Português (BR)**

![OpenCode dirigindo o muse-gateway: lendo um arquivo com bug, corrigindo com uma edição guiada pela Muse e rodando os testes até passar — sessão real, sem mock](docs/opencode-demo.gif)

![demo do muse-gateway: health check, chat em streaming e tool call nativa capturados de ponta a ponta](docs/demo.gif)

![CI](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml/badge.svg)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Status: experimental](https://img.shields.io/badge/status-experimental-orange)

## Funcionalidades

| Recurso | Detalhes |
|---|---|
| API compatível com OpenAI | `POST /v1/chat/completions` (stream + JSON), `GET /v1/models` |
| API compatível com Anthropic | `POST /v1/messages` (stream + JSON), `POST /v1/messages/count_tokens` |
| Tool-calling nativo | O modelo invoca tools pelo protocolo `device_commands` / `client.invoke` do daemon — sem prompt injection, sem emulação |
| Isolamento de sessões | Cada conversa ganha sua sessão Muse e conexão dedicada (validado com subagents paralelos, zero cross-bleed) |
| Confiabilidade de turno | Injeção de disciplina de agente + turnos de recuperação automáticos quando o modelo encerra o turno num preâmbulo em vez da resposta |
| Visão | Imagens nas mensagens viram items multimodais nativos; o modelo enxerga de verdade |
| Geração de mídia | Imagens/vídeos gerados chegam como markdown com URL proxyada do gateway (`GET /media/<token>` — o host da VM só resolve dentro do túnel Noise); fetch lazy + cache em disco content-addressed, e `POST /v1/images/generations` (Images API da OpenAI) |
| Dashboard ao vivo | `GET /live` (HTML, refresh 1s) — veja o que o modelo está fazendo agora: fase, TTFT, chunks, tool calls, eventos crus do daemon |
| Pré-aquecimento | Conexões standby **com sessões vazias pré-materializadas** ficam quentes em background; as conversas que chegam herdam as duas — sem handshake TLS + Noise, sem round-trips de `open_session` |
| Segurança local | Bind em loopback, API key obrigatória, sem CORS, allowlist de Host |
| Health check | `GET /healthz` com estatísticas do pool |

Funciona com qualquer ferramenta que fale os protocolos OpenAI ou Anthropic:
[OpenCode](https://opencode.ai), Claude Code, os SDKs OpenAI/Anthropic, curl,
etc.

## Como funciona

```mermaid
flowchart LR
    C["Agentes / harnesses<br/>OpenCode · Claude Code · SDKs OpenAI/Anthropic"]

    subgraph GW["muse-gateway · 127.0.0.1:18081"]
        AUTH["GatewayGuard<br/>bind loopback · Bearer/x-api-key · allowlist de hosts"]
        POOL["ConnPool (max_conns=6)<br/>1 conversa = 1 conexao dedicada<br/>standby pre-aquecida com sessoes pre-materializadas"]
        RESC["Maquinaria de resgate de turnos<br/>retry vazio · nudges · reannouncer"]
        KEEP["Loop de keepalive de cookies<br/>rotaciona cookies de sessao a cada 600s"]
    end

    subgraph M["Backend Meta Muse (muse.ai)"]
        TOK["/api/hatch/token<br/>auth_token ~25 min"]
        WS["wss:// handshake Noise_XX_25519<br/>RPC protobuf: chat/subscribe · register-capabilities ·<br/>chat/stream · client.invoke ⇄ invoke-result (tools nativas)"]
    end

    C -->|"protocolo wire OpenAI / Anthropic"| AUTH
    AUTH --> POOL
    POOL --> RESC
    POOL -->|"refresh preguicoso + keepalive"| TOK
    POOL -->|"frames protobuf criptografados — sem browser, sem Chromium"| WS
    KEEP -.->|"/api/session"| M
```

Fluxo bruto do protocolo:

```
Sessao do browser (cookies)
        |
        v
GET  https://muse.ai/api/session          -> id da VM dedicada
POST https://muse.ai/api/hatch/token       -> auth_token (~25 min)
        |
        v
ConnPool (ate MUSE_MAX_CONNS=6 conexoes dedicadas — 1 conversa = 1 conexao)
  |- wss://hatch.metaaivm.com/v1/noise?vm_id=...&auth_token=...&app_id=hatch-web&app_version=2
     Noise_XX_25519_AESGCM_SHA256           -> handshake de 3 mensagens
     RPC protobuf (ServiceFrame / ServiceRequest / NoiseTransportFrame com chunks)
       |- POST /chat/subscribe              -> stream de eventos NDJSON (global + por sessao)
       |- POST /client/register-capabilities -> toolset da conversa (device_commands)
       |- POST /chat/stream                 -> turno do chat (sessao isolada)
       |      evento NDJSON: client.invoke {command_id, invoke_id, params_json}
       |      (o modelo decide chamar a tool — roteado pra conexao dona do turno)
       |- POST /client/invoke-result        -> devolve o resultado pela mesma conexao
        |
        v
http://127.0.0.1:18081
  POST /v1/chat/completions   (OpenAI, stream + JSON, tool_calls nativos)
  POST /v1/messages           (Anthropic, stream + JSON, tool_use nativos)
  POST /v1/messages/count_tokens
  POST /v1/images/generations (Images API da OpenAI)
  GET  /v1/models | GET /healthz (inclui estatisticas do pool)
  GET  /readyz                (readiness: 200 somente com backend utilizavel)
  GET  /media/<token>         (bytes do anexo gerado, sem API key —
                               o token de 144 bits E a autorizacao)
```

## Inicio rapido

### Windows com assistente

1. Extraia o projeto e abra **Muse.cmd**. Use Python 3.11+ com pip e Tcl/Tk.
2. Clique em **Procurar** e escolha o arquivo de sessão da sua própria conta
   no formato Netscape. Mantenha esse arquivo privado.
3. Clique em **Iniciar**. Quando aparecer **Conectado ao Muse**, mantenha a
   janela aberta. Use **Configurar OpenCode** se quiser adicionar o modelo.

O assistente prepara a `.venv` local. O agendamento é opcional.
[Guia para Windows](docs/muse-facil.md) · Instalação manual abaixo.

### 1. Exporte os cookies da sua sessao

Faca login no web app do Muse no browser e exporte os cookies em formato
Netscape (ex.: extensao "Get cookies.txt LOCALLY"). Mantenha apenas os
cookies dos dominios `muse.ai` / `hatch` e salve como `cookies-muse.txt` na
raiz do projeto.

Esse arquivo da acesso total a sua conta. Nunca compartilhe, nunca comite.

### 2. Instale e rode

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (ou: source .venv/bin/activate)
pip install -r requirements.txt

python server.py --port 18081
```

No primeiro boot o gateway gera uma API key aleatoria, persiste em
`gateway-api-key.txt` e a imprime uma unica vez quando recem-gerada em
terminal interativo (nunca vai para saida capturada/logada). Todo request
precisa envia-la como `Authorization: Bearer <key>` (estilo OpenAI) ou
`x-api-key: <key>` (estilo Anthropic).

### 2b. Iniciar automaticamente no Windows (opcional)

`scripts/start_gateway.cmd` roda o gateway com a saida redirecionada para
`%LOCALAPPDATA%\muse-gateway\gateway.log` (rotaciona em ~10 MB), pronto
para o Agendador de Tarefas. O script usa `MUSE_GW_PYTHON` quando definido,
depois procura `.venv` no projeto e por ultimo na pasta acima. Para agendar,
use `cookies-muse.txt` na raiz ou defina `MUSE_COOKIES`. Registre a tarefa
de logon:

```powershell
$action    = New-ScheduledTaskAction -Execute "<repo>\scripts\start_gateway.cmd" `
                                      -WorkingDirectory "<repo>"
$trigger   = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId "<usuario>" -LogonType Interactive
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
              -MultipleInstances IgnoreNew -RestartCount 3 `
              -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "muse-gateway" -Action $action -Trigger $trigger `
                       -Principal $principal -Settings $settings -Force
```

`ExecutionTimeLimit ([TimeSpan]::Zero)` importa: o default do Agendador
(72 h) mataria um gateway de longa vida. `MultipleInstances IgnoreNew`
evita colisao entre um run manual e o agendado.

### 2c. Docker (qualquer SO)

Roda o gateway em container; requer Docker com Compose v2. Exporte os cookies
da sua sessao Muse como no passo 1 e salve como `cookies-muse.txt` na raiz do
projeto (ou aponte `MUSE_COOKIES` para outro caminho no host). O arquivo e
montado como volume somente-leitura em `/app/cookies-muse.txt` — ele **nunca**
e copiado para a imagem, e o gateway recarrega no proximo request.

O arquivo de cookies da acesso total a sua conta Muse. Nunca compartilhe,
nunca commite.

```bash
docker compose up -d --build
```

A porta e publicada apenas no loopback (`127.0.0.1:18081`): o gateway fica
acessivel somente desta maquina. No primeiro boot o gateway gera uma API key
aleatoria em `/app/state/gateway-api-key.txt` (volume nomeado `gateway-state`,
que tambem preserva `sessions.json` e os UUIDs de devices pareados entre
`docker compose down` e rebuilds). O stdout do container nao e TTY, entao a
key nunca aparece nos logs; leia com:

```bash
docker compose exec gateway cat /app/state/gateway-api-key.txt
```

### 3. Use

SDK OpenAI (Python):

```python
import json
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:18081/v1",
                api_key=open("gateway-api-key.txt").read().strip())
tools = [{
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Le um arquivo de texto na maquina do usuario.",
        "parameters": {"type": "object",
                       "properties": {"path": {"type": "string"}},
                       "required": ["path"]}}}]

messages = [{"role": "user", "content": "Leia C:\\temp\\notas.txt."}]
while True:
    resp = client.chat.completions.create(
        model="muse", messages=messages, tools=tools)
    msg = resp.choices[0].message
    if not msg.tool_calls:
        print(msg.content)
        break
    messages.append(msg)
    for tc in msg.tool_calls:
        result = open(json.loads(tc.function.arguments)["path"],
                      encoding="utf-8").read()
        messages.append({"role": "tool", "tool_call_id": tc.id,
                         "content": result})
```

Visao (multimodal):

```python
messages = [{
    "role": "user",
    "content": [
        {"type": "text", "text": "O que tem nesta imagem?"},
        {"type": "image_url",
         "image_url": {"url": "data:image/png;base64,<base64>"}},
    ],
}]
```

**OpenCode V2:** [configuração com modelo de resumo](opencode-v2.example.jsonc)
e [migração, diagnóstico e reversão](docs/COMPACTION.md#opencode-v2).
Use `muse/muse` no chat e `muse/muse-compaction` só para compactação.

OpenCode V1 (`~/.config/opencode/opencode.json`):

```json
{
  "provider": {
    "muse": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Muse Gateway",
      "options": {"baseURL": "http://127.0.0.1:18081/v1",
                  "apiKey": "{env:MUSE_API_KEY}"},
      "models": {
        "muse": {"name": "Muse", "tool_call": true,
                 "limit": {"context": 200000, "output": 32768}}
      }
    }
  }
}
```

Claude Code:

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:18081
export ANTHROPIC_API_KEY=$(cat gateway-api-key.txt)
claude
```

Codex (Responses API — `/v1/responses`, stream + tools incl.
`apply_patch`):

```toml
# ~/.codex/muse.config.toml
model_provider = "muse"
model = "muse"
model_context_window = 128000
model_max_output_tokens = 16384
```

```toml
# ~/.codex/config.toml
[model_providers.muse]
name = "muse"
base_url = "http://127.0.0.1:18081/v1"
wire_api = "responses"
env_key = "MUSE_GATEWAY_API_KEY"
```

```bash
export MUSE_GATEWAY_API_KEY=$(cat gateway-api-key.txt)
codex --profile muse
```

O `user` que voce manda (ou `prompt_cache_key`) semeia a chave da
conversa; sem nenhum identificador cada request roda stateless (seguro
— o Codex reenvia o history completo a cada turno). Limitacoes
conhecidas do protocolo Responses estao na secao 8 da spec do bridge:
toolset congelado durante a continuation de tool result,
`parallel_tool_calls: false` e `tool_choice: "none"` nao honrados, e
schemas de funcao achatados pelo backend.

## Configuracao

| Flag / Env | Default | Descricao |
|---|---|---|
| `--session` / `MUSE_SESSION` | `auto` | `auto` (sessao + conexao isoladas por conversa), `primary` (sessao primaria da conta) ou UUID de sessao fixa |
| `--cookies` / `MUSE_COOKIES` | `cookies-muse.txt` | Caminho do arquivo de cookies Netscape |
| `--host` | `127.0.0.1` | Host de escuta (nao exponha fora do loopback) |
| `--port` / `PORT` | `18081` | Porta HTTP |
| `--api-key` / `MUSE_API_KEY` | gerada, persistida em `gateway-api-key.txt` | API key do gateway |
| `MUSE_MAX_CONNS` | `6` | Maximo de conexoes simultaneas no pool |
| `MUSE_DEVICE_NAME` | `muse-gateway` | Nome de exibicao do device nas configuracoes do Muse |
| `MUSE_IDLE_CLOSE` | `900` | Segundos antes de fechar conexoes idle do pool (o node fica offline quando sem uso; a conexao standby pre-aquecida fica isenta) |
| `MUSE_PREWARM` | `1` | Mantem conexoes standby pre-aquecidas (TLS + Noise + sessao vazia feitos em background); as conversas que chegam herdam — remove ~3-5s do TTFT do 1o turno. `0` desliga |
| `MUSE_PREWARM_N` | `2` | Quantidade de conexoes standby. `2` cobre o padrao do OpenCode: o 1o run de uma sessao dispara geracao de titulo (sem tools) e o request principal juntos — cada um herda uma |
| `MUSE_AGENT_DISCIPLINE` | `1` | Injeta bloco de disciplina de agente no system de todo prompt (impede turnos de preambulo sem acao; use `0` para desativar) |
| `MUSE_KEEPALIVE_S` | `600` | Segundos entre renovacoes da sessao de cookies (`GET /api/session`, cookies rotacionados mergeados de volta no arquivo atomicamente). `0` desliga |
| `MUSE_SSE_KEEPALIVE_S` | `15` | Segundos entre comentarios SSE `: keepalive` enquanto espera o primeiro token. `0` desliga |
| `MUSE_PRESENCE` | `0` | Node pareado de presenca persistente (acesso read-only a arquivos para chats do muse.ai web/app) — `1` ativa. Veja "Presenca persistente" abaixo |
| `MUSE_PRESENCE_ROOTS` | seu `Downloads` | Allowlist de raizes (separadas por `;`) para os comandos de arquivo do node de presenca |
| `MUSE_WATCHDOG_S` | `120` | Segundos entre probes `identity` do watchdog interno e snapshots de metricas. `0` desliga |
| `MUSE_WATCHDOG_FAILS` | `3` | Falhas consecutivas do watchdog interno antes de emitir `watchdog_alerta` |
| `MUSE_RATE_LIMIT_RPM` | `60` | Rate limit por chave API (token bucket, requests/min) nas rotas pesadas de geracao (`/v1/chat/completions`, `/v1/responses`, `/v1/messages`, `/v1/images/generations`); excesso recebe `429` + `Retry-After`. `/healthz`, `/metrics` e `/live` nunca sao limitados. In-memory, reseta no restart. `0` desliga |
| `MUSE_RATE_LIMIT_BURST` | = RPM | Capacidade do token bucket (burst maximo) por chave API |
| `MUSE_API_KEYS` | (vazia) | Chaves API extras validas, separadas por virgula, alem da principal (`gateway-api-key.txt`); cada chave tem bucket proprio. Vazia = so a principal. `GET /metrics` tambem expoe contadores `rate_limit` e o consumo estimado de tokens `consumption` in-memory (totais, buckets por dia UTC de 7 dias, top 5 sessoes; reseta no restart) |
| `MUSE_STATE_DIR` | raiz do repo | Diretorio dos arquivos de estado persistente (`gateway-api-key.txt`, `sessions.json`, `gateway-nodes.json`, `turns_journal.jsonl`, `responses_store.db`) |
| `MUSE_RESPONSES_DB` | `<MUSE_STATE_DIR>/responses_store.db` | Caminho do SQLite que persiste o historico da Responses API |
| `MUSE_TURNS_JOURNAL` | ligado | Use `0`, `off` ou `false` para desativar o append em `turns_journal.jsonl` |
| `MUSE_DEBUG_ROUTES` | (vazia / desligada) | Use `1` para ligar `GET /debug/tasks` (expoe caminhos absolutos; desligada por padrao) |
| `MUSE_TOOLS_LIST` | `0` | Experimental: injeta lista de tools registradas no system prompt (`1` liga; desligado por padrao) |
| `MUSE_REVIEW_BUFFER` | ligado | Modo de revisao do plugin `goal` do OpenCode (marcador `You are now the reviewer`): turno com stream sai bufferizado em UM delta, o CONTRATO do veredito (`verdict`/`reason`/`next_step`) e validado antes da entrega, invokes sao bloqueados e REJEITADOS ao backend (`review_forbidden`) e o orcamento e de 2 geracoes por request (GOAL-REVIEW v3). `0`, `false`, `no`, `off` ou `disabled` desliga O MODO INTEIRO (deteccao, bufferizacao, bloqueio de invoke e validacao do veredito) — o gateway volta ao comportamento pre-GOAL-REVIEW (deltas ao vivo, invokes legitimados, sem validacao); espacos em volta sao ignorados |
| `MUSE_CHAT_TIMEOUT` | `300.0` | Timeout total em segundos para um turno de chat do Muse |
| `MUSE_CHAT_IDLE` | `90.0` | Timeout de inatividade em segundos aguardando o proximo evento do Muse |
| `MUSE_INVOKE_TTL` | `110` | Segundos antes de notificar invoke sem resposta como expirado (fase 1) |
| `MUSE_INVOKE_TTL_FULL` | `360` | Segundos antes de remover o registro do invoke sem resposta (fase 2) |

`GET /healthz` (exige a API key) devolve status da VM, estado do Noise e
estatisticas do pool. Sempre responde HTTP 200 com `ok=true/false`; o campo
`status` separa o QUE esta acontecendo: `ready` (backend respondeu),
`busy` (pool saturado por turnos legitimos — `ok=false`, mas NAO e doenca
de sessao nem "auth invalida") e `unavailable`. `build_sha` aparece so com
fonte confiavel (`MUSE_BUILD_SHA` no ambiente do servico; nunca inferido
pelo diretorio do repo, pois o processo rodando pode ser mais velho).
**Readiness** para deploy/monitor: `GET /readyz` (mesma API key) responde
200 somente com backend utilizavel e 503 com `status` `busy`/
`unavailable` — HTTP 200 sozinho prova apenas que o PROCESSO responde.
Toda resposta traz header `x-request-id` (id curto aleatorio) para
correlacionar logs do cliente e do gateway. `GET /debug/tasks` (mesma API
key, desligada por padrao;
ligar com `MUSE_DEBUG_ROUTES=1`) despeja as stacks das tasks asyncio suspensas
e o estado de cada entrada do pool — use para diagnosticar handlers travados.

### Contrato de parametros (inventario P08)

O backend expoe exatamente um modelo; knobs de amostragem sao dele, nao do
gateway. Inventario honesto dos parametros de request:

| Parametro | O que o gateway faz |
|---|---|
| `model` | Aceito e normalizado para rotulagem (backend unico) |
| `messages` / `input` | Mapeado (validado; ausente/invalido → 400 no shape de erro OpenAI) |
| `stream` | Mapeado (SSE; turnos de revisao/JSON saem bufferizados em UM delta por design) |
| `tools`, `tool_choice` | Mapeado com validacao: `required` sem tools, nome forcado inexistente e tipos nao suportados recebem 400; turnos do juiz tem tools bloqueadas |
| `response_format` (`json_object` / JSON Schema) | Mapeado; keywords de schema nao suportadas recebem rejeicao explicita (nunca validacao fingida) |
| `user` / `metadata.user_id` | Mapeado para identidade de conversa (chave `conv:` estavel) |
| `metadata` (envelope de tarefa `gateway_task`) | Mapeado para o contrato opt-in de tarefas (sinais `gateway_turn`) |
| imagem `size` | Aceito e ignorado — o modelo escolhe o tamanho (documentado no endpoint de Images) |
| imagem `response_format` | Mapeado (`url` via proxy por padrao / `b64_json`) |
| `temperature`, `top_p`, `max_tokens`, `n`, `seed`, `logprobs`, `frequency_penalty`, `presence_penalty` | Ignorados silenciosamente — o backend nao os expoe; o gateway nunca finge o contrario |
| `stop` / `stop_sequences` | Nao suportado: o backend nao expoe stop sequences (limitacao registrada, nao recurso do gateway) |

Contrato de erro: toda negacao/falha de validacao responde no shape do SDK
do proprio protocolo (`/v1/messages` → Anthropic `{"type":"error","error":{...}}`,
demais → `{"error":{"message","type","code"}}`), traz `x-request-id`, e apos
os headers de SSE enviados os adaptadores emitem evento terminal em vez de
tentar trocar o status HTTP.

## Presenca persistente (node pareado read-only)

Com `MUSE_PRESENCE=1` o gateway mantem um node pareado dedicado sempre
online (`muse-gateway-presence`, fora do pool de conexoes) registrado com
comandos somente-leitura: `list_dir`, `stat`, `read_text`, `zip_list`,
`zip_read_text` (zips sao processados em memoria — nunca extraidos para
disco). Conversas no muse.ai (web/app) passam a ler pastas permitidas do
seu PC via roteamento de dispositivos pareados da Meta — nenhuma conversa
precisa passar pelo gateway, e o node fica online mesmo idle
(reconexao automatica com backoff).

Modelo de seguranca — a contencao mora no executor: allowlist de raizes
(`MUSE_PRESENCE_ROOTS`, separadas por `;`; default: seu `Downloads`),
denylist de segredos (`.env*`, cookies, `.ssh`, perfis de browser...
rejeitados inclusive via symlink), caps de bytes e protecao anti
zip-bomb, rate-limit de 30 invokes/min, timeout de 10s, uma linha de
auditoria por invoke e contadores `presence_invokes` /
`presence_denied` no `/healthz`. Shell e escrita nunca sao registrados
nesse node — se escrita algum dia entrar, sera outro node, outra flag,
outra decisao. `MUSE_PRESENCE=0` (default) desliga tudo.

## Tool-calling nativo

O Muse tem um protocolo nativo de client-side tools (o mesmo canal que a
extensao Chrome oficial usa):

1. O cliente registra schemas de comandos em
   `POST /client/register-capabilities` -> `capabilities.device_commands`,
   com um UUID persistente de node (o daemon pareia isso como um "device" da
   sua conta, visivel em Settings como `muse-gateway #N`).
2. As tools registradas entram no catalogo de ferramentas do modelo — sem
   prompt injection, sem conflito com a persona.
3. Quando o modelo quer uma tool, o daemon emite `client.invoke` no stream:
   `{"command_id": "read_file", "invoke_id": "<uuid>", "params_json": "{...}"}`.
4. O gateway traduz para `tool_calls` (OpenAI) / `tool_use` (Anthropic) e
   devolve pro cliente.
5. O cliente executa a tool na maquina local e devolve o resultado.
6. O gateway responde o daemon com `POST /client/invoke-result` pela MESMA
   conexao — o modelo continua o turno ate a resposta final (podendo chamar
   mais tools).

O `invoke_id` vira o `tool_call_id` — loops de agente multi-passo funcionam
de forma natural.

## Isolamento de sessoes

O reverse-engineering comprovou que os eventos `client.invoke` roteiam **por
conexao, nao por sessao**: com turnos paralelos numa unica conexao, um
listener pode "roubar" o invoke do outro. A solucao (validada
experimentalmente):

- Cada conversa (chave estavel `conv_key` derivada de system + primeira
  mensagem user, persistida em `sessions.json`) ganha sua sessao Muse,
  materializada em ~1s via `chat/stream` descartavel + `chat/cancel`, e uma
  conexao dedicada do pool com node UUID proprio (`gateway-nodes.json`,
  eviction LRU de entradas idle).
- O `invoke-result` sempre sai pela conexao que recebeu o invoke; se essa
  conexao caiu, o gateway faz fallback para uma rodada nova com o historico
  achatado.
- Invokes pendentes expiram apos 360s.

Subagents paralelos do OpenCode foram validados com segredos distintos em
memoria e resultados de tools distintos — zero cross-bleed.

## Confiabilidade de turno (defesa anti-preambulo)

Um modo de falha recorrente em loops de agente: apos receber os resultados
das tools, o modelo encerra o turno com um anuncio curto ("Vou ler o
arquivo...") em vez da resposta final, ou com silencio. O harness ve uma
mensagem de assistente completa e o loop morre. O gateway se defende com
tres camadas:

1. **Disciplina de agente** (ativa por padrao, `MUSE_AGENT_DISCIPLINE=0`
   desativa): bloco injetado no system de todo prompt afirmando que o turno
   deve terminar com o entregavel em si, nunca com a intencao.
2. **Lembrete de turno**: diretriz curta apendada ao final de todo prompt
   achatado — o modelo pondera o fim do contexto mais que o inicio.
3. **Nudge de recuperacao** (automatizado): quando um turno pos-tool-results
   termina sem tool calls e com texto vazio, com menos de 250 chars, ou com
   menos de 400 chars casando um padrao de preambulo, o gateway emite ate 2
   turnos extras na MESMA sessao Muse pedindo o resultado final (o prompt e
   idempotente — "se ja entregou, repita integralmente" — entao um
   falso-positivo numa resposta legitimamente curta so a repete). O texto
   recuperado e entregue cru, substituindo o anuncio velho, e pings de
   keep-alive SSE seguram a conexao do cliente durante os turnos extras.

O texto do turno de recuperacao e entregue deliberadamente SEM o filtro de
marker de tool-call: turno completado + texto = entregavel. Filtrar
relatorios recuperados inteiros causou um bug em que um relatorio que
apenas mencionasse o protocolo de tools (`toolcall:`) em qualquer ponto do
corpo era engolido integralmente e em silencio — o stream do cliente
terminava limpo com so o anuncio, sem erro em lugar nenhum.

## Visao

O `chat/stream` aceita `items` multimodais junto com o `message`:

```json
{"type": "image", "mime_type": "image/png", "data_base64": "<base64>", "filename": "foto.png"}
```

Os anexos sao enviados como items nativos. Aceitacao e leitura pelo backend
dependem do formato; validacao local sozinha nao comprova nenhuma das duas. O gateway
extrai dos formatos OpenAI (`image_url`/`input_image` com data URL ou URL
remota, `file`/`input_file` com `file_data` em data URL ou base64 cru, ou
`file_url` -- shapes do Chat Completions e do Responses) e Anthropic (blocks
`image` e `document` base64/url/text); os anexos da ultima mensagem user
viram items nativos, os antigos viram placeholders no historico achatado (a
sessao Muse ja lembra deles). URLs remotas sao baixadas no server (so IP
publico, portas 80/443, conectando no IP validado). Limites: ~10 MB por
anexo, 10 anexos e 25 MB no total por turno, e allowlist de MIME
(png/jpeg/webp/gif/bmp/heic/avif/tiff, pdf, txt/md/csv/json, docx/xlsx/pptx, mp4;
svg/zip fora) validada por magic bytes -- o
que ficar fora, e `file_id` de outro provedor que o gateway nao resolve,
vira placeholder visivel `[file unavailable: ...]` em vez de sumir em
silencio.

O que o gateway **nao** tem: rota `/fs/upload` (nem armazenamento local de
arquivo) — anexo vai sempre inline na propria mensagem (`file_data`/
`file_url`). Do mesmo modo, `file_ref` (referencia pos-upload ainda nao verificada)
nao e produzido nem aceito pelo gateway; envie `file_data` ou `file_url`.
Turnos de continuacao (apos `tool_use`/`client.invoke`) carregam resultados
so como texto — o protocolo de continuacao nao tem canal de anexo; envie o
anexo novo na proxima mensagem de turno novo e ele entra numa rodada nova.

Probe manual: `python scripts/probe_attachment_acceptance.py --only txt`
(ou `--only all`). Cria sessoes isoladas com arquivos sinteticos e verifica
um marcador presente apenas no anexo. `ACCEPTED_INGESTED` comprova recuperacao
do marcador; `ACCEPTED_IGNORED` indica leitura nao comprovada, nao descarte
comprovado. `file_ref` fica `NOT_TESTED`. `--json-out probe-results.json`
cria arquivo JSONL novo; arquivos existentes nunca sao sobrescritos.

Status do probe: `ACCEPTED_INGESTED`/`ACCEPTED_IGNORED`, `REJECTED_HTTP`/
`REJECTED_EVENT`, `INCONCLUSIVE_*` (429/5xx e `INCONCLUSIVE_HTTP`, exceto
5xx no malformed = `REJECTED_HTTP`), `AUTH`/`NETWORK`/`TIMEOUT`, `NOT_TESTED`.
Exit `0` = rodada conclusiva (rejeicoes incluidas); exit `2` = inconclusivo/
erro: `AUTH`/`NETWORK`/`TIMEOUT`/`INCONCLUSIVE_HTTP`/`INCONCLUSIVE_PARTIAL`
abortam os cenarios seguintes, `INCONCLUSIVE_TOOL`/`INCONCLUSIVE` deixam
rodar mas ainda saem `2`.

Probe do backend (2026-12-17): TXT e PDF valido de uma pagina recuperaram
os marcadores ocultos. ZIP enviado diretamente pelo client de diagnostico
tambem; ZIP continua fora da allowlist do gateway. Base64 malformado
retornou HTTP 500. O controle PNG concluiu sem marcador; `file_ref` nao foi
testado. Essas observacoes nao comprovam suporte a todos os MIME permitidos.

Probe do backend (2026-12-18, fixtures so com stdlib): DOCX, XLSX e PPTX
minimos validos mais Markdown, CSV e JSON tiveram marcadores presentes
somente no conteudo recuperados (`ACCEPTED_INGESTED`). Um PNG 666x66 com o
marcador desenhado **apenas como pixels** (sem chunk de texto) tambem teve
o marcador recuperado pelo modelo — leitura visual comprovada. Base64
malformado segue HTTP 500 e nao aborta mais os cenarios seguintes.
`file_ref` permanece `NOT_TESTED`.

## Ditado ao vivo (experimental, 0.10.0)

[Protocolo WebSocket e exemplo](docs/realtime.md): `ws://127.0.0.1:18081/v1/realtime`
aceita PCM16 ou Ogg Opus e retorna transcrições parciais e finais via Voyager.
Aceita clientes locais sem `Origin` e envia o áudio à Meta. Use `--reply` em
`scripts/dictation.py` para ouvir uma resposta por turno. O protocolo próprio
não implementa a API OpenAI Realtime nem chamadas contínuas simultâneas.
Para reduzir a espera, use `--reply-local` com uma voz pt-BR do Windows.
Escolha `--enter` para enviar ao pressionar Enter ou `--pause-ms 480` para
encerrar automaticamente por pausa.

## Entrada de MP4 e consultas web (experimental, 0.10.0)

Em `POST /v1/responses`, use `model: "muse"` para analisar um MP4:

```json
{"model":"muse","input":[{"role":"user","content":[
  {"type":"input_text","text":"Descreva a sequência visual."},
  {"type":"input_video","video_url":"https://example.org/clipe.mp4"}
]}]}
```

Substitua a URL pela do vídeo público ou por `data:video/mp4;base64,...`.
No Chat, use `{"type":"video_url","video_url":{"url":"..."}}`.
No Messages, use `document` com `source.type: "base64"`, `media_type: "video/mp4"`
e `data`. Também funciona como `file`/`input_file`. Limite de 10 MiB por vídeo.
O Gateway verifica o contêiner e a presença de trilha de vídeo. O ensaio real
cobriu leitura, corte e reordenação de cenas de um MP4 H.264 curto e silencioso.
Para edição, peça explicitamente a devolução do MP4 como anexo na conversa.
Áudio, outros codecs e vídeos longos
dependem do provedor. Anexos inválidos geram aviso no contexto do modelo.

Para uma consulta independente, envie uma única pergunta de texto com
`model: "muse-web"` nos três protocolos. Exemplo em `/v1/responses`:

```json
{"model":"muse-web","input":"Qual é o número da rodada?","web_url":"https://api.drand.sh/public/6776197","web_quote":true}
```

- Com `web_url`, o Gateway lê uma página HTTPS pública e envia ao Muse até
  32.000 caracteres do texto extraído. Aceita HTML estático, texto simples,
  Markdown e JSON de até 1 MiB. Até três redirecionamentos HTTPS com nova
  validação de endereço em cada salto. Sem cookies, login ou JavaScript.
  O texto cita a URL solicitada. Use apenas URLs públicas sem segredos.
- `web_offset` escolhe o caractere inicial (padrão 0). `gateway_web` indica o
  host final, redirecionamentos, charset, tamanho, hashes e `truncated`.
  Para ler o próximo trecho, some `offset` e `excerpt_chars`. Cada consulta
  baixa a página novamente; confira `sha256` para detectar mudanças.
- `web_quote: true` exige uma linha `QUOTE: ` com 12 a 500 caracteres
  encontrados em uma linha do trecho, tolerando diferenças de espaços.
  Se não houver correspondência, retorna 502. `quote_verified` confirma
  a presença do trecho. A interpretação dos fatos ainda precisa de revisão.
- Sem `web_url`, o Gateway pede pesquisa ao Muse e exige uma resposta com
  link HTTPS. A pesquisa ao vivo e o conteúdo dos links não são verificados.
  `tools: [{"type":"web_search"}]` é opcional nesse alias. O Gateway não
  emite `web_search_call`. `gateway_web.citations` guarda até oito links
  HTTPS distintos de citações do Muse, com `via` igual a `resource` ou
  `presentation`. Se faltar link no texto, até três são anexados ao final.
  Cartões comuns podem priorizar uma citação existente. Sozinhos não
  contam como fonte. `presented_links` separa até três links exibidos sem
  citação correspondente. A filtragem exclui URLs com parâmetros ou fragmentos
  e alguns caminhos privados. `retrieval_verified` continua `false`: o
  Gateway não abriu essas URLs para conferir o conteúdo.
- Cada consulta abre uma sessão nova que pode ficar no histórico do Muse.
  O Gateway não registra comandos locais. A sessão usa a mesma conta e
  mantém as permissões nativas do provedor. Use apenas conteúdo público.
  Sem anexos, histórico, `previous_response_id`, ferramentas locais ou
  formato JSON obrigatório. SSE aguarda a validação e entrega o texto de uma vez.
  Resposta vazia, interrompida ou sem fonte gera HTTP 502.

## Geracao de midia (imagem e video)

Quando o modelo gera uma imagem ou video, o daemon emite um
`delta.presentation` apontando pro host de media da VM
(`<vm-id>.metaaivm.com`) — host que so resolve **dentro** do tunel Noise,
entao a URL crua do evento nao serve pro cliente da API. O gateway
reescreve pra URL do proxy e entrega o anexo no conteudo do chat como
markdown:

```text
![uma biblioteca antiga](http://127.0.0.1:18081/media/<token>)
```

O token e uma capability de 144 bits (rota sem API key — renderers de
imagem nao mandam header de auth; a allowlist de Host continua valendo).
No primeiro `GET /media/<token>` o gateway puxa os bytes pelo tunel (por
qualquer conexao do pool — o anexo NAO e privado da conexao que gerou, e
fica baixavel por minutos), cacheia em disco content-addressed e serve com
`Cache-Control: immutable`. O request de chat em si nunca espera o
download.

- `MUSE_MEDIA_PROXY=0` — entrega a URL original da VM (debug)
- `MUSE_MEDIA_CACHE_DIR` — onde fica o cache (default
  `%LOCALAPPDATA%\muse-gateway\media`)
- `MUSE_MEDIA_TTL_S` — retencao do mapa/cache (default 30 dias, podado no
  boot e conferido por request; `0` desliga a poda)
- `MUSE_MEDIA_PUBLIC_BASE` — sobrescreve a base da URL embutida no markdown
  (o hostname dele entra no allowlist de Host do guard)
- `MUSE_MEDIA_MAX_BYTES` — teto de bytes por anexo no fetch (default 256MB)

Notas: o gateway assume **instancia unica por diretorio de state** (o
`media_map.json` e o cache sao por processo); `MUSE_MEDIA_PROXY=0`
para a reescrita de URL, mas `/media/<token>` continua servindo tokens
ja emitidos ate expirar (amigavel pra debug); o navegador pode manter
um anexo no cache privado por ate 1 ano (`immutable`) mesmo apos o
token expirar em 30d no servidor — anexos sao unicos por geracao, entao
isso e intencional.

`POST /v1/images/generations` (Images API da OpenAI) encapsula um turno de
chat inteiro: `prompt`, `n` (geracoes sequenciais, max 10),
`response_format` `url` (default) ou `b64_json`. `size` e aceito e
ignorado — o modelo escolhe a resolucao. A midia vem SOMENTE dos eventos
estruturados do turno (`delta.presentation` e, como fallback, o
`resources[]` do `message_done` final), nunca do texto Markdown — URL
`/media/` que aparece apenas no texto do modelo (token ecoado, citacao
externa) ou anexo `video` nao e tratado como imagem gerada. URLs sao
deduplicadas entre fontes e rounds — as fontes nunca duplicam entrega.

## Observabilidade

Metricas, deteccao de drift de protocolo e watchdogs sao best-effort: falhas
de I/O ou registro nunca derrubam o turno nem o probe.

**Diretorio de state:** `metrics_history.jsonl` (e `turns_journal.jsonl`)
ficam ao lado do `server.py` por default — ou em `MUSE_STATE_DIR` se
definida — e sao ignorados pelo git. O watchdog **externo** grava em
`%LOCALAPPDATA%\muse-gateway` (junto do `gateway.log`).

- **Historico rotativo (`metrics_history.jsonl`, rotaciona para `.old` em
  5 MB, duas geracoes em disco ~12 dias em idle):**
  JSONL append-only com dois tipos de registro; os ultimos 1000 registros
  ficam tambem em memoria, entao o `GET /metrics` nunca le o arquivo no
  caminho quente:
  - `turn` — gravado no fim de cada turno: `dur_ms`, `ok`, `protocol`,
    `session`, `pck`, `turn_id`, agregado em best-effort a partir do
    `/live` (`ttft_ms` do PRIMEIRO segmento do turno, `chunks`/`chars`
    somados de todos — turnos com tool/nudge registram as metricas reais
    do turno; duracao/outcome continuam precisos mesmo se turnos paralelos
    tirarem os recs do `/live`).
  - `snapshot` — gravado a cada probe do watchdog: `probe_ok`, `probe_ms`,
    `erro` e `stats` contendo `pool`, `rescue`, `keepalive`, `media`,
    `protocol`, `watchdog`, `sessions` e `mapa_media`.
- **Tripwire de drift de protocolo:** `PROTOCOL_STATS`/`note_event` conta todo
  evento parseado pelo client (teto de 64 nomes, nome truncado a 64 chars;
  cap cheio ejeta o menos contado — evento NOVO sempre fica visivel).
  Eventos fora dos prefixos conhecidos (`delta.`, `task.`, `client.`,
  `media.`, `presence.`, `command.`, `session.`) vao para `desconhecidos`
  (visivel no `/healthz` → `protocol`). Cobertura: nomes novos/desconhecidos
  e deslocamentos de frequencia via `top_eventos` — rename DENTRO de um
  prefixo conhecido aparece so pela lista de top.
- **Novas chaves no `GET /healthz`:** inclui `media` (`fetches`, `falhas`,
  `bytes`, `serves`, `serve_404`, `serve_502`), `protocol` (`total`,
  `desconhecidos`, `ultimo_desconhecido`, `top_eventos`) e `watchdog`
  (`probes`, `falhas_consecutivas`, `alertas`, `ultimo_ok_ts`,
  `ultimo_erro`).
- **Variaveis de ambiente:** `MUSE_WATCHDOG_S` (default `120`, `0` desliga),
  `MUSE_WATCHDOG_FAILS` (default `3`) e `MUSE_WATCHDOG_TIMEOUT_S`
  (default `30`, `0` desliga — teto rigido por probe, pool congestionado
  nao pendura o loop do watchdog). Pool ocupado com turnos legitimos
  (`PoolBusyError`) nao conta como falha de probe.

### Watchdog interno vs. externo

| Watchdog | Onde roda | O que cobre | Alerta apos | Saida |
|---|---|---|---|---|
| Interno (`muse/metrics.py`) | Loop no lifespan do processo | Sessao ou protocolo doente (probe barato `GET /identity` via pool, sem geracao) | `MUSE_WATCHDOG_FAILS` falhas consecutivas (default `3`), uma vez por rajada | Print alto no log + `watchdog_alerta` no `metrics_history.jsonl` |
| Externo (`scripts/watchdog.py`) | Fora do processo via Scheduled Task (a cada 5 min) | Processo morto, porta nao escuta, event loop travado (`GET /healthz` com Bearer key; `--chat` opcional faz geracao real de 1 frase, ~2–5s, so para diagnostico) | `3` falhas consecutivas (estado em `watchdog_state.json`) | Alerta em `watchdog.jsonl` + exit code `0` (ok) / `1` (falha) |

Como registrar o watchdog externo no Windows (ajuste os caminhos para a sua
instalacao):

```powershell
$action   = New-ScheduledTaskAction -Execute "<venv>\Scripts\pythonw.exe" `
                                      -Argument '"<repo>\scripts\watchdog.py"' `
                                      -WorkingDirectory "<repo>"
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date) `
                                       -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "muse-gateway-watchdog" -Action $action `
                       -Trigger $trigger -Settings $settings -Force
```

Execucao manual: `python scripts\watchdog.py [--chat] [--verbose]`.

**Variaveis de ambiente do watchdog externo** (defina na acao da Scheduled
Task se sair do default — a task roda fora do seu shell): `MUSE_GW_BASE`
(URL base completa, sobrescreve a porta), `MUSE_GW_PORT` (default `18081`),
`MUSE_STATE_DIR` (onde ficam `watchdog_state.json` / `watchdog.jsonl`;
default `%LOCALAPPDATA%\muse-gateway`). O script nunca usa proxy do
sistema nas chamadas de loopback. Com `MultipleInstances IgnoreNew`
(acima), execucao manual e task podem ate sobrepor, mas a escrita de
estado e atomica (tmp com PID + replace).

### `GET /metrics`

Protegido pela API key. Devolve os ultimos `tail` registros (default `100`,
cap `500`) — lidos da janela em memoria, pre-carregada do disco no boot
(`to_thread` se precisar cair no arquivo) — e agregados de `5min` e `1h`
sobre os turnos retornados (`truncado: true` quando a janela em memoria
esta cheia e registros mais antigos ficam fora do calculo):

```json
{
  "now": 1765936800.12,
  "tail": 100,
  "agregados": {
    "5min": {"turnos": 4, "erros": 0, "dur_ms_mediana": 6420, "dur_ms_max": 11850, "ttft_ms_mediana": 2310},
    "1h":   {"turnos": 18, "erros": 1, "dur_ms_mediana": 5900, "dur_ms_max": 19400, "ttft_ms_mediana": 2180}
  },
  "registros": [
    {"ev": "turn", "ts": 1765936790.4, "dur_ms": 6420, "ok": true, "protocol": "openai", "session": "a1b2c3d4", "turn_id": "...", "ttft_ms": 2310, "chunks": 14, "chars": 512, "phase": "done"},
    {"ev": "snapshot", "ts": 1765936740.1, "probe_ok": true, "probe_ms": 185, "erro": null, "stats": {"pool": {}, "media": {}, "protocol": {}, "watchdog": {}}}
  ]
}
```

## Seguranca

O gateway expoe sua sessao Muse inteira, entao ele vem travado por padrao:

1. **Bind em loopback** — escuta apenas em `127.0.0.1`.
2. **API key obrigatoria** — `Authorization: Bearer` / `x-api-key`, segredo
   aleatorio de 24 bytes persistido localmente, comparacao timing-safe.
3. **Sem CORS** — um site malicioso aberto no seu browser nao consegue ler
   respostas do gateway via `fetch`.
4. **Allowlist de Host** — requests com `Host` estranho (DNS rebinding) sao
   rejeitados com 403.
5. **Rejeicao de invokes cross-app** — o daemon pareia os nodes do gateway
   como "devices" da conta visiveis a outros clientes da mesma conta (ex.: o
   agente web do Muse). Se um evento `client.invoke` trouxer um `session_id`
   proprio que nao bate com a sessao do turno atual, o invoke e rejeitado e
   logado. Invokes legitimos do turno batem, barrando apenas invokes de fora.
6. **Fechamento de conexoes idle** — conexoes do pool sem uso por
   `MUSE_IDLE_CLOSE` segundos (default 900) sao fechadas por um sweeper que
   roda a cada 60s (nao fecha conexoes com invoke pendente ou turno em voo,
   nem a standby pre-aquecida).
   Sem conexao viva, o node fica offline na conta, diminuindo a janela de
   execucao cross-app. A conexao reabre on-demand na proxima conversa com
   re-registro automatico das tools.
7. **Guarda contra dump de memoria** — o backend do Muse cura uma memoria
   persistente sobre a conta (~400 KB observados: identidade, infraestrutura,
   estado de projetos) e a injeta em **toda sessao autenticada**, independente
   do cliente ou conversa que a originou. A disciplina obrigatoria injetada em
   todo prompt classifica essa memoria como estado interno e proibe o modelo
   de despeja-la, enumera-la ou resumi-la — mesmo sob pedido direto,
   "auditoria" ou insistencia (continua permitido usa-la para contextualizar
   a tarefa atual). **Importante:** essa defesa e a nivel de prompt, nao uma
   garantia absoluta — a Meta guarda essa memoria no servidor deles e o
   gateway nao consegue apaga-la. Se privacidade importa, use uma conta
   dedicada sem historico pessoal pro gateway, e gerencie as memorias salvas
   pelo proprio app web do Muse.
8. **Sem acumulacao de sensibles na memoria** — a mesma disciplina instrui o
   modelo a nao salvar na memoria dados financeiros, credenciais, numeros de
   documentos/cartoes, dados de saude ou identificadores completos, a menos
   que voce peca explicitamente para lembrar daquele item.

Veja [docs/SECURITY.md](docs/SECURITY.md) para o modelo de ameacas do
operador, a superficie de prompt injection, os controles existentes e
as recomendacoes operacionais. Em resumo: a protecao de memoria acima e
baseada em instrucao e **nao e garantia absoluta** — trate a API key
local como credencial da sessao Muse inteira.

`/docs`, `/redoc` e `/openapi.json` estao desativados.

## Estrutura do projeto

| Arquivo | Papel |
|---|---|
| `server.py` | App FastAPI: ConnPool, endpoints OpenAI + Anthropic, auth, health, visao |
| `muse/noise.py` | Noise XX (AESGCM/SHA256) — porta fiel da implementacao da extensao |
| `muse/proto.py` | Protobuf minimo dos frames `hatch.noise` + chunking |
| `muse/transport.py` | RPC sobre Noise: request/response, body chunks, reassembly |
| `muse/client.py` | Token, wake, WebSocket, handshake, dispatcher, materializacao de sessao, chat/continue_turn, registro de tools por conexao, invoke-result |
| `muse/bridge.py` | Conversao de schemas OpenAI/Anthropic, normalizacao/achatamento de historico, extracao de imagens |
| `muse/metrics.py` | Historico JSONL rotativo, tripwire de drift de protocolo, loop do watchdog interno |
| `scripts/watchdog.py` | Probe do watchdog externo fora do processo (para Scheduled Task) |
| `opencode.example.json` | Exemplo de configuracao de provider do OpenCode |
| `sessions.json` | Mapa persistido `conv_key -> sessao` (runtime, local) |
| `gateway-nodes.json` | UUIDs fixos dos slots do pool (runtime, local) |
| `gateway-api-key.txt` | API key local (runtime, local) |

Arquivos runtime com dados da conta ficam fora do versionamento
(.gitignore) — mantenha-os fora do controle de versao.

## Notas de protocolo (reverse engineering)

- **Handshake**: `Noise_XX_25519_AESGCM_SHA256` com idiossincrasias: `h`
  inicia com `SHA256(pad32(nome) || "")`; `mixKey` recria o CipherState
  (nonce reseta); nonce AESGCM = 4 bytes zero + contador big-endian; payload
  da mensagem 1 em plaintext; mensagem 3 = chave estatica cifrada + payload
  vazio.
- **Framing**: `ServiceFrame{stream_id, request}` ->
  `ServiceRequest{service: 0, payload}` -> chunks de 65489 bytes como
  `NoiseTransportFrame` -> 1 mensagem WS cifrada cada.
- **Chat**: `POST /chat/subscribe` (global p/ tools + por sessao, SEM os
  campos `after_*_seq`) -> `POST /chat/stream` -> deltas NDJSON
  (`delta.text_append`, `delta.message_done`).
- **Materializacao de sessao**: `chat/stream` com UUID inedito cria a sessao
  na hora; `chat/cancel` logo depois encerra o turno descartavel de forma
  limpa (~1s).
- **Tool-calls**: `device_commands` (canal do modelo) — NAO
  `hatch_app_commands` (so UI do web app). O registro exige subscribe global
  previo na MESMA conexao; capabilities sao amarradas ao conn_id no daemon,
  entao reconexao exige re-registro. O `client.invoke` roteia por
  conexao/node, nao por sessao — a razao do pool de conexoes. Timeout do
  invoke: ~125s (lado daemon).
- **Continuacao pos-invoke**: `delta.message_done` INTERMEDIARIO (texto ==
  pre-invoke) -> `message_start` -> deltas finais -> `message_done` final cujo
  `transcript` e o fallback autoritativo de texto.
- **VM dorminhoca**: VM idle devolve WS 502; `POST /api/hatch/vm/wake` acorda
  (o client faz sozinho; acordar pode demorar minutos).
- **zstd**: evitado enviando `Accept-Encoding: identity`.
- **Headers**: `x-app-id`, `x-request-id` injetados por request;
  `Authorization`/`Cookie` sao proibidos dentro do tunel Noise.
- **Dedupe**: as subscriptions global e de sessao entregam linhas NDJSON
  byte-identicas; o client deduplica por linha.
- **Gotchas do ai-sdk**: `asyncio.wait_for(agen.__anext__(), ...)` CANCELA o
  generator no timeout — use `asyncio.wait` com task reutilizada. Tool-result
  no ai-sdk v7 precisa de `output: {type: "text", value}` — string crua faz o
  SDK omitir `content`.

## Performance

O backend da Muse domina a latencia: o time-to-first-token observado variou de
~1 s a ~16 s entre sessoes (o proprio think time do modelo; varia bastante). O
gateway em si adiciona overhead de streaming na casa das dezenas de
milissegundos. Meça na sua instancia:

```bash
python scripts/bench_latency.py --rounds 5
```

O script reporta TTFT, tempo total e contagem de chunks SSE por round, com
min/mediana/p95/max e um overhead estimado do gateway relativo a um baseline
configuravel do backend.

Para testes de campo usando o muse **como subagente** (missoes longas
multi-etapa, subagents paralelos, canarios de contaminacao cruzada, probes de
memoria do backend), veja [docs/agent-battery.md](docs/agent-battery.md) —
inclui os resultados medidos em 15/12/2026 (3/3 agentes paralelos, zero
contaminacao, um resgate de turno transparente).

## Limitacoes conhecidas

- Saturacao do pool: acima de `MUSE_MAX_CONNS` turnos ativos simultaneos (ou
  invokes pendentes), novas conversas recebem erro ate liberar um slot.
- Reconexao no meio de um turno de tool invalida o invoke pendente no daemon;
  o gateway cai em fallback para uma rodada nova com historico achatado.
- Invokes sem resposta expiram apos 360s (o daemon tem timeout proprio de
  ~125s).
- Campos de uso de tokens reportam valores estimados (`ceil(chars/4)`, marcados com `estimated: true` e margem documentada) quando o backend nao retorna uso; input real e usado quando disponivel.
- Imagens de mensagens antigas do historico nao sao re-enviadas (a sessao
  Muse ja lembra delas; viram placeholders no prompt achatado).
- Nome do modelo: `muse` (qualquer outro nome e aceito e mapeado).

## Legal / uso responsavel

Projeto pessoal **nao oficial e experimental**. Nao tem afiliacao, apoio ou
endosso da Meta. Autentica com a sua propria sessao logada e pode conflitar
com os termos de uso do servico; use por sua conta e risco, apenas com sua
conta, e nao use para sobrecarregar ou abusar do servico. Arquivos locais
sensiveis (`cookies-muse.txt`, `gateway-api-key.txt`) jamais devem ser
compartilhados ou commitados.

## Licenca

[MIT](LICENSE)
