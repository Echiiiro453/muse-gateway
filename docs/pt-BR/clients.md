# Conectar um cliente

[Documentação](../README.md) · [English](../en/clients.md) · [Instalação](setup.md)

Primeiro, [confira a conexão](setup.md#verificar-o-acesso). Os exemplos usam `MUSE_API_KEY` no processo do cliente. Compartilhe essa chave apenas com aplicativos confiáveis. Mantenha o Gateway em loopback e exclua o endereço local dos proxies HTTP.

| Cliente | URL base | Modelo |
| --- | --- | --- |
| SDK OpenAI, Codex | `http://127.0.0.1:18081/v1` | `muse` |
| SDK Anthropic, Claude Code | `http://127.0.0.1:18081` | `muse` |
| OpenCode | `http://127.0.0.1:18081/v1` | `muse/muse` |

## Primeira mensagem

Instale o SDK com `python -m pip install openai` no ambiente do **cliente**. O exemplo envia uma mensagem real ao Muse. Para apenas consultar os modelos, use `GET /v1/models`.

```python
import os
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:18081/v1",
                api_key=os.environ["MUSE_API_KEY"], max_retries=0)
reply = client.chat.completions.create(
    model="muse", messages=[{"role": "user", "content": "Diga olá em português."}]
)
print(reply.choices[0].message.content)
```

Para Responses, use `client.responses.create(model="muse", input="Olá")`. Para receber eventos, passe `stream=True` e percorra a resposta. Veja quais [parâmetros são suportados](configuration.md#parâmetros-do-pedido).

## OpenCode

Faça backup da configuração. Copie **apenas** o provedor `muse` do [exemplo V2](../../opencode-v2.example.jsonc) para `providers` ou use o [exemplo V1](../../opencode.example.json) com `provider`. Preserve os outros provedores. Inicie o OpenCode com a chave disponível e selecione `muse/muse`.

O campo `agents.compaction` é opcional. Alterá-lo pode enviar o histórico de outros projetos a esse provedor. Veja [compactação e reversão](../COMPACTION.md#opencode-v2) antes de escolher `muse/muse-compaction`. O [provedor de voz do desktop](../realtime.md#opencode-v2) é separado. O transporte OpenAI Compatible do OpenCode 2.6.7 pode filtrar áudio e vídeo antes do envio ao Gateway.

## Claude Code

Em um PowerShell dedicado, com a chave local disponível:

```powershell
$env:ANTHROPIC_BASE_URL = 'http://127.0.0.1:18081'
$env:ANTHROPIC_API_KEY = $env:MUSE_API_KEY
claude --model muse
```

Ao usar HTTP diretamente, envie `x-api-key` para `POST /v1/messages`. O Gateway respeita a grafia declarada pelo cliente. Se a única opção for `Bash`, a chamada `bash` volta como `Bash`. Se existirem `bash` e `Bash`, o Gateway rejeita `BASH` por ambiguidade.

## Codex

Adicione estes blocos a `~/.codex/config.toml` sem substituir os perfis e provedores existentes:

```toml
[model_providers.muse]
name = "Muse Gateway"
base_url = "http://127.0.0.1:18081/v1"
wire_api = "responses"
env_key = "MUSE_API_KEY"

[profiles.muse]
model_provider = "muse"
model = "muse"
model_context_window = 128000
model_max_output_tokens = 16384
```

Execute `codex --profile muse`. Os limites de contexto e de saída acima são escolhas do cliente. Para acompanhar a execução, consulte o [contrato de tarefas](../TASK_STATE.md).

## Ferramentas

O [exemplo com catálogo fictício](../exemplos/tool_call.py) usa o SDK OpenAI. Ele aceita apenas um código de produto, devolve um preço fixo e limita a conversa a duas requisições. Rode `python docs/exemplos/tool_call.py` na raiz. As requisições feitas pelo exemplo usam sua conta Muse.

O cliente valida os argumentos, pede aprovação e executa a ferramenta. Limite as permissões à tarefa. Nunca passe um caminho ou comando sugerido pelo modelo diretamente ao sistema de arquivos ou shell. Se houver dúvida após um timeout, confira o destino antes de repetir uma gravação.
