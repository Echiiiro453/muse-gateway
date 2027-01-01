# Instalar e verificar o Muse Gateway

[Documentação](../README.md) · [English](../en/setup.md) · [Conectar um cliente](clients.md)

## Antes de começar

1. Extraia o código-fonte da [última versão](https://github.com/Echiiiro453/muse-gateway/releases/latest) ou clone o repositório. Execute os comandos na raiz do projeto.
2. Exporte os cookies **da sua própria sessão do Muse** no formato Netscape cookies.txt. Inclua apenas os domínios relevantes do `muse.ai` e do Hatch. Guarde o arquivo em uma pasta privada, fora do projeto e de pastas sincronizadas. O Gateway não automatiza o login.
3. Escolha **uma** forma de iniciar. A porta padrão é `18081`. Cada instância precisa de porta, cookies e diretório de estado próprios. Proteja logs, estado e backups como credenciais.

## Windows

Instale o Python 3.11+ com pip e Tcl/Tk. Abra `Muse.cmd`, selecione o arquivo em **Procurar** e clique em **Iniciar**. Aguarde **Conectado ao Muse** e mantenha a janela aberta. **Configurar OpenCode** é opcional. Veja o [guia do assistente](../muse-facil.md).

Se preferir o PowerShell, ajuste o caminho do arquivo:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --cookies "$HOME\.config\muse-gateway\cookies-muse.txt"
```

Troque `-3.11` pela versão instalada, se necessário. Em outro terminal, execute `.\.venv\Scripts\python.exe scripts\watchdog.py --verbose`. O resultado esperado começa com `[watchdog] ok`.

## Linux

Com Bash, GNU coreutils e Python 3.11+ com `venv`, execute na pasta extraída como usuário comum. No Debian/Ubuntu, se necessário, instale `sudo apt install python3 python3-venv`. Ajuste o caminho para seu arquivo Netscape:

```bash
bash install.sh --cookies "$HOME/cookies-muse.txt" --start
```

O instalador restringe o arquivo a `600` e salva apenas seu caminho em `~/.config/muse-gateway/cookies.path`. Mantenha o arquivo e a pasta do código no lugar. Sem `--start`, instala sem iniciar. Use `--rtc` para incluir as dependências opcionais de voz. Para iniciar novamente, use `~/.local/bin/muse-gateway`. Pare com Ctrl+C. O servidor escuta em `127.0.0.1:18081`; para trocar a porta use `PORT=18082 ~/.local/bin/muse-gateway`.

Em outro terminal, com as configurações padrão, confira a prontidão:

```bash
export MUSE_STATE_DIR="$HOME/.local/state/muse-gateway"
"$HOME/.local/share/muse-gateway/venv/bin/python" scripts/watchdog.py --verbose
```

A chave fica em `~/.local/state/muse-gateway/gateway-api-key.txt`. `MUSE_COOKIES`, `MUSE_STATE_DIR` e `MUSE_API_KEY` têm prioridade sobre os padrões. Para atualizar, pare o processo e rode `bash install.sh` na nova pasta. O ambiente virtual em `~/.local/share/muse-gateway/venv` é reutilizado e a chave e o caminho dos cookies são preservados. Se já usa a instalação manual, indique o diretório de estado anterior em `MUSE_STATE_DIR` antes de iniciar.

## Linux e macOS

Use Python 3.11+ com pip e `venv`. Ajuste o caminho e restrinja o acesso ao arquivo antes de iniciar:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
chmod 600 "$HOME/.config/muse-gateway/cookies-muse.txt"
.venv/bin/python server.py --cookies "$HOME/.config/muse-gateway/cookies-muse.txt"
```

Em outro terminal na raiz do projeto, rode `.venv/bin/python scripts/watchdog.py --verbose`. Procure por `[watchdog] ok`. Encerre o servidor com Ctrl+C após concluir as tarefas ativas.

## Docker Compose

O [arquivo do Compose](../../docker-compose.yml) usa Compose v2 e constrói a imagem a partir do código-fonte. Em Bash:

```bash
export MUSE_COOKIES="$HOME/.config/muse-gateway/cookies-muse.txt"
test -f "$MUSE_COOKIES" && docker compose up -d --build
docker compose ps
```

O serviço publica apenas `127.0.0.1:18081` no host. O usuário do contêiner (UID `10001`) precisa de leitura dos cookies. Conceda acesso específico, sem tornar o arquivo público. A montagem é somente leitura. Quando precisar renovar os cookies, troque o arquivo no host e execute `docker compose up -d --force-recreate`. O volume `gateway-state` sobrevive a `docker compose down`; `down -v` apaga os dados.

Para usar a chave gerada em um cliente local, desative o rastreamento de comandos e capture o valor no Bash sem exibi-lo:

```bash
export MUSE_API_KEY="$(docker compose exec -T gateway cat /app/state/gateway-api-key.txt)"
```

O teste de saúde do contêiner verifica se o HTTP responde. Consulte `/readyz` no host para confirmar a conexão com o Muse. A imagem padrão não inclui as dependências opcionais de WebRTC.

## Verificar o acesso

Na instalação por código-fonte, o arquivo `gateway-api-key.txt` fica na raiz do projeto por padrão. `MUSE_STATE_DIR` muda esse diretório e `MUSE_API_KEY` tem prioridade sobre o arquivo. Uma chave recém-gerada pode aparecer em terminal interativo. Evite gravar a tela ou o terminal.

Em PowerShell, use a chave da instância ativa. Para o Docker, defina antes `$env:MUSE_API_KEY = (docker compose exec -T gateway cat /app/state/gateway-api-key.txt).Trim()`.

```powershell
if (-not $env:MUSE_API_KEY) {
    $dir = if ($env:MUSE_STATE_DIR) { $env:MUSE_STATE_DIR } else { "." }
    $env:MUSE_API_KEY = (Get-Content -Raw (Join-Path $dir 'gateway-api-key.txt')).Trim()
}
$headers = @{ Authorization = "Bearer $env:MUSE_API_KEY" }
Invoke-RestMethod http://127.0.0.1:18081/readyz -Headers $headers |
    Select-Object status, version, ok
```

Confira `ready`, a versão e `ok=True`. Em Bash, veja o [exemplo equivalente](../en/setup.md#verify-access). [Conecte o cliente](clients.md) no mesmo terminal. Feche o terminal ao terminar. A consulta de prontidão dispensa gerar uma mensagem e não testa a execução de ferramentas.

## Diagnóstico

| Sintoma | O que conferir |
| --- | --- |
| Conexão recusada | Inicie pelo assistente ou `server.py`. Confira a porta e evite duas instâncias. Rodar `uvicorn server:app` diretamente pula a inicialização necessária. |
| `401` ou `403` | Use a chave da instância ativa e `127.0.0.1`. Confira o cabeçalho Host. Nunca cole cookies no campo da chave. |
| `429` ou `503 busy` | Verifique quantos turnos estão ativos e aguarde uma vaga. Respeite `Retry-After` quando disponível. |
| `503 unavailable` | Confira formato, permissão de leitura e validade dos cookies, além da conexão com o Muse. |
| O anexo não chegou | Confira se o cliente envia o formato pela rota escolhida. Veja os [limites de mídia](media.md). |

Mais detalhes: [configuração](configuration.md), [operação](operations.md) e [segurança](../SECURITY.md).
