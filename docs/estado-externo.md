# Estado externo por instância (Windows, opt-in)

Esta preparação não registra tarefas nem ativa a migração. A pasta do perfil
fica fora do código; não existe detecção automática pela presença da cópia.
Sem o novo comando, servidor, Docker e portátil mantêm os caminhos anteriores.

## Antes de escolher a origem

Nesta instalação, a inspeção somente leitura do processo que escutava em 18081
mostrou: raiz do projeto para `sessions.json`, chave, `cookies-muse.txt` e
`responses_store.db`; cache em `%LOCALAPPDATA%\muse-gateway\media`. Não havia
segundo estado em `%LOCALAPPDATA%\muse-gateway\state`. Isso é um retrato, não uma
suposição para outras instalações. A tarefa do serviço chama o VBS, que chama
`scripts\start_gateway.cmd`; o watchdog tem ação própria com `pythonw.exe`.

| Entrada | Sem perfil | Com perfil |
|---|---|---|
| Servidor direto / CMD agendado | estado na raiz; cookies relativos ao diretório de trabalho; DB em `MUSE_STATE_DIR` ou raiz; cache em `LOCALAPPDATA` | usar `run --role server`, que fixa os quatro caminhos antes do import |
| `Muse.cmd` / assistente | estado na raiz em desenvolvimento, `%LOCALAPPDATA%\muse-gateway\state` no portátil; cookies explícitos, padrão ou seleção salva | `run --role assistant`, com cookies e interpretador da instância |
| Gerenciador BAT | chave na raiz por padrão | `run --role manager`; a chave vem do estado. Operações globais de agendamento/configuração e regeneração ficam indisponíveis |
| Watchdog | chave na raiz e logs em `LOCALAPPDATA` sem override | `run --role watchdog`; chave, estado e logs no destino |

Confirme conta, porta, projeto, chave realmente usada e overrides do processo
ativo, inclusive `--cookies` e `--api-key`, antes de preparar. Não imprima os
valores nem exporte o ambiente inteiro. O utilitário resolve caminhos relativos
de origem contra a raiz deste projeto. Se o processo foi iniciado em outro
diretório, informe os caminhos absolutos efetivos. Se uma configuração
portátil/GUI selecionou outros cookies, explicite `MUSE_COOKIES`. Se há dois
históricos plausíveis, pare e identifique o ativo: não some diretórios.

## Prévia sem copiar ou inicializar o serviço

Exemplo em PowerShell **após a integração**, na raiz da instalação correta:

```powershell
$root = (Get-Location).Path
$py = (Resolve-Path '..\.venv\Scripts\python.exe').Path
$tool = Join-Path $root 'scripts\estado_externo.py'
$instance = Join-Path $env:LOCALAPPDATA 'muse-gateway\instances\principal'
$state = Join-Path $instance 'state'
```

O pai `$instance` deve existir e ser privado; o destino `$state` **não pode
existir**, mesmo vazio. Para provisionar um **novo** pai na manutenção:

```powershell
if (Test-Path -LiteralPath $instance) { throw 'Pasta já existe: verificar permissões sem modificá-la.' }
New-Item -ItemType Directory -Path $instance -ErrorAction Stop | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls $instance /inheritance:r /grant:r "*${sid}:(OI)(CI)F"
if ($LASTEXITCODE) { throw 'Falha ao restringir a pasta' }
```

Não use pasta compartilhada, sincronizada ou ancestral gravável por terceiros.
As variáveis de **origem** são as do operador neste terminal; não use `setx`.
Selecione `PORT` se diferente de 18081. A prévia verifica seleção, existência,
ACL do pai, espaço e separação das árvores; não abre o SQLite, cria temporários
ou gera chave:

```powershell
& $py -B $tool preview $state
```

## Aplicação offline e verificação

Em manutenção real: termine os turnos, bloqueie requisições novas, suspenda
reinício automático e pare o serviço, watchdog, renovadores e demais escritores
de cookies, logs, cache e banco. Anote ações e configurações originais para
reversão. Porta livre não prova ausência de escritores; sem controle de todos
eles, **não prossiga**.

```powershell
& $py -B $tool apply $state --writers-stopped
if ($LASTEXITCODE) { throw 'Preparação recusada; não iniciar' }
& $py -B $tool check $state
if ($LASTEXITCODE) { throw 'Perfil inválido; não iniciar' }
```

A aplicação exige chave, sessões, cookies e DB de respostas existentes: não
serve para provisionar instalação vazia. Seleciona arquivos de runtime por
nome, verifica os JSON e a cópia dos bytes, usa backup SQLite incluindo WAL,
`integrity_check` e contagens por tabela. O staging privado é publicado de uma
vez sem substituir destino. Repetição recusa destino existente. Logs rotacionados
e mapas conhecidos acompanham o estado; código, fixtures e PNG não entram.
O diário fica habilitado. Temporários de `_save_sessions()` são irmãos do
`sessions.json` externo. Cookies/banco no estado legado são copiados; caminhos
explícitos já externos são preservados, **não sobrescritos**. Cache padrão:
somente blobs referenciados pelo mapa vão ao cache por instância; cache externo
explícito continua no lugar. Não compartilhe cookies, DB nem um cache gravável
entre instalações ativas. Watchdog legado sem override tem logs no LOCALAPPDATA:
o histórico anterior permanece lá; os próximos registros usam o destino.

`backup_state.py` fornece backup/verify/restore gerais, mas a seleção de backup
da raiz é mais ampla que a migração e a verificação do ZIP sozinha não garante
um DB operacional. O teste restaura um backup sintético em pasta distinta.
Depois da migração, `run --role backup` grava o ZIP local em `$instance\backups`.
Não compartilhe ZIP, perfil, logs brutos nem backup de credenciais.

## Ativação futura, saúde e reinicialização

Escolha **uma** forma de subir o processo:

```powershell
& $py -B $tool run $state --role server
# Alternativa com interface:
& $py -B $tool run $state --role assistant
```

Em outro terminal com as mesmas variáveis locais, rode `run $state --role
watchdog` para `/healthz` ou `run $state --role manager` para status. Para
`/readyz`, sem exibir chave ou conteúdo da resposta:

```powershell
$port = if ($env:PORT) { $env:PORT } else { 18081 }
$headers = @{Authorization = 'Bearer ' + [IO.File]::ReadAllText((Join-Path $state 'gateway-api-key.txt')).Trim()}
(Invoke-WebRequest "http://127.0.0.1:$port/readyz" -Headers $headers -UseBasicParsing).StatusCode
Remove-Variable headers
```

Chave e endereço preservados dispensam alteração de clientes que já têm o
Bearer. Para clientes que leem a chave por arquivo, aponte a referência para
`$state\gateway-api-key.txt` antes de qualquer limpeza futura. Não altere o
arquivo de configuração de outros clientes. Para o benchmark use `--key-file`
com esse caminho; monitor avulso: `MUSE_MONITOR_KEY_PATH` no seu processo.

Para persistir após logoff/reboot, configure **somente na manutenção futura**
as ações das duas tarefas sob o mesmo usuário: executável `pythonw.exe` do venv,
diretório inicial `$root`, argumentos `-B "<tool absoluto>" run "<state absoluto>"
--role server` ou `--role watchdog`. O arquivo privado `instancia-muse.json`
vincula os caminhos ao projeto; a tarefa não precisa herdar o terminal. Use
nomes de tarefa e portas distintos por instalação. Se houver overrides adicionais
(porta não padrão, chave explícita, política do operador), preserve-os no
lançador privado **dessas tarefas**. Não deixe a ação antiga ativa em paralelo.

## Reversão

Antes de novas gravações, descarte a **adesão** (não os dados): volte às ações
e ao lançador anteriores e valide a saúde. Depois de qualquer gravação nova,
primeiro pare os escritores outra vez e faça um backup consistente do estado
**atual**, incluindo os caminhos externos; restaure em outra pasta privada e
verifique chave, integridade SQLite, contagens e continuidade. Não inicie a
cópia antiga como se fosse atual; decida a reconciliação em manutenção separada.
Não apague originais nem crie junctions. Sessões expiradas no provedor podem
continuar expiradas.

Integrar estas fontes na pasta supervisionada muda o inventário. Depois da
integração e ativação, confira o estado no Autopilot; repita **somente a
validação uma vez**. Com inventário estável e ação liberada, repita somente a
verificação. Não crie sessão nova do executor.
