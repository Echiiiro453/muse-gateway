# Muse Gateway no Windows

**Para testar agora**, extraia o pacote do assistente na raiz de uma cópia do projeto. `Muse.cmd` deve ficar ao lado de `server.py`. O ZIP do assistente contém somente os arquivos novos. Nenhuma mudança no servidor é necessária.

**Para distribuir depois**, gere a versão portátil descrita abaixo. Essa é a opção planejada para quem quer abrir o gateway sem preparar Python ou dependências.

## Primeira execução

1. Instale [Python para Windows](https://www.python.org/downloads/windows/) com pip e Tcl/Tk se ainda não tiver. O assistente para o código-fonte requer Python 3.11 ou superior. Recomendo a série 3.13.
2. Abra **Muse.cmd**. Se extraiu o assistente separado, selecione a pasta confiável do Muse Gateway. O assistente usa o código e instala as dependências declaradas nessa pasta. Confira o caminho mostrado na janela.
3. Clique em **Procurar** e selecione o `.txt` de sessão da sua conta Muse em formato Netscape. Se o arquivo já estiver no caminho configurado, ele aparecerá selecionado. Guarde-o numa pasta privada e estável.
4. Clique em **Iniciar**. No primeiro uso você precisa de internet. Aguarde **Conectado ao Muse**. Mantenha a janela aberta enquanto usa o gateway.
5. Se usar o OpenCode, clique em **Configurar OpenCode** e escolha a versão. Veja `opencode --version` no terminal se tiver dúvida. Reabra o OpenCode e selecione `muse/muse`. Faça uma pergunta curta para validar a primeira geração.

**O que significa conectado?** O processo iniciado pela janela anunciou que abriu a porta e o endpoint autenticado `/healthz` devolveu `ok: true`. Isto verifica a conexão do gateway com o Muse. A primeira geração e a execução de ferramentas são verificações à parte.

Para abrir novamente, use o mesmo `Muse.cmd` e clique em **Iniciar**. Para encerrar, aguarde as tarefas terminarem e clique em **Parar**. Para trocar o arquivo de sessão, pare a instância, selecione outro arquivo e inicie novamente.

## O que muda na máquina

| Componente | Comportamento |
|---|---|
| Python | Prepara `.venv` na raiz. Confere as importações e instala `requirements.txt` no primeiro uso e quando o conteúdo muda. Usa o executável interno diretamente. |
| Ambiente personalizado | Com `MUSE_GW_PYTHON` definido, valida esse Python e usa as dependências existentes nele. O usuário mantém o controle sobre a instalação dos pacotes. |
| Gateway | Usa `server.main()`, `127.0.0.1` e a porta `18081` ou `PORT`. Não instala serviço, altera registro, abre firewall ou encerra outro programa na porta. |
| Sessão | Respeita `MUSE_COOKIES` e `cookies-muse.txt`. Fora desses caminhos, lembra a seleção por instalação em `%LOCALAPPDATA%\muse-gateway\inicializador-*.json`. Salva apenas o caminho. O servidor pode renovar o próprio arquivo durante a sessão. |
| Estado | Código-fonte mantém a raiz do projeto como padrão. Portátil usa `%LOCALAPPDATA%\muse-gateway\state` e `portatil.json` na pasta acima. `MUSE_STATE_DIR` tem prioridade. |
| Chave | A chave nova é gerada pelo gateway. O assistente usa `gateway-api-key.txt` ou `MUSE_API_KEY` e não exibe seu valor. O arquivo de configuração aponta para a fonte da chave. |
| OpenCode | Ação opcional. Usa `~/.config/opencode` ou `XDG_CONFIG_HOME/opencode`. Cria `opencode.json` somente se não detectar configuração anterior. Caso contrário, grava um exemplo separado: `.exemplo.json` na V1 e `.exemplo.jsonc` na V2. |

O arquivo de sessão e a chave dão acesso à sua conta e à API. Não os anexe a issues, commits ou pacotes. Confira também o [guia de segurança do repositório](https://github.com/Echiiiro453/muse-gateway/blob/main/SECURITY.md). A janela não coleta dados do navegador nem pede que a chave seja colada em um terminal.

## Se já houver OpenCode configurado

Na V2, confira também `agents.compaction.model`. Veja a [migração do alias de resumo e como desfazer](COMPACTION.md#opencode-v2). Se outro provedor já faz a compactação, mantenha a seleção existente.

No exemplo gerado, copie o bloco `"muse": { ... }` para dentro de `provider` na V1 ou `providers` na V2. Preserve os demais provedores e adicione a vírgula entre entradas quando necessário. Se já existir um `muse`, compare os campos antes de editar. A janela não troca seu modelo padrão.

Se a chave vier de `MUSE_API_KEY`, o processo do OpenCode precisa receber a mesma variável. Se vier de arquivo, mantenha o caminho da chave estável. Se mover a pasta do código-fonte, refaça o ambiente virtual e ajuste a referência no OpenCode. Consulte as configurações oficiais da [V1](https://opencode.ai/v1/docs/config/) e [V2](https://opencode.ai/docs/config/).

## Diagnóstico rápido

| Sintoma | Próxima ação |
|---|---|
| Janela fecha ou pede Python | Extraia todos os arquivos. Confira o Python com pip e Tcl/Tk. Se `MUSE_GW_PYTHON` está configurado, verifique o caminho. |
| Porta indisponível | Verifique se a tarefa agendada ou outra janela já mantém o gateway ativo. Use uma instância por vez na mesma porta. |
| Ambiente incompleto | Feche os programas que usam a pasta. Preserve a `.venv` antiga com outro nome e abra o assistente novamente. |
| pip não concluiu | Confira a internet, o espaço e as permissões. Rode os comandos abaixo se precisar ver o erro. |
| Servidor abriu, sessão sem confirmação | Confira internet e validade do arquivo. Tente **Verificar novamente**. Para trocar o arquivo, use **Parar** e depois **Procurar**. |
| Configuração criada mas modelo ausente | Reinicie o cliente, confira a versão e veja se o aplicativo criou somente um exemplo ou se outro projeto substitui o provedor. |

Comandos de diagnóstico na raiz, em PowerShell, para a instalação com ambiente local. O último comando mostra a ajuda do servidor.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe server.py --help
```

## Integração para o mantenedor

Integrado neste repositório sobre o commit `68a6a74` (19/12/2026): os arquivos novos estão em `Muse.cmd`, `COMECE-AQUI.txt`, `scripts/muse_facil.py`, `tests/test_muse_facil.py`, `docs/muse-facil.md`, `docs/muse-portatil.txt` e `.github/workflows/muse-windows-portatil.yml`, e o fluxo dos atalhos (`iniciar_gateway.bat`, `scripts/start_gateway.cmd`) e dos dois READMEs já foi aplicado.

Nesta integração, a detecção de "pronto" remove os códigos ANSI que o Uvicorn imprime no Windows (antes a janela esperava 90s e falhava mesmo com o gateway no ar), o arquivo de sessão é validado como Netscape/muse.ai antes de ser entregue ao servidor, o encerramento do processo filho é limitado e idempotente e a varredura do fluxo portátil cobre mais nomes de arquivos privados.

Para conferir em uma cópia antiga, use uma árvore de trabalho livre de mudanças concorrentes nesses arquivos e rode, na raiz do projeto, o comando de testes abaixo.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_muse_facil.py" -v
```

O patch dá prioridade a `MUSE_GW_PYTHON`, depois à `.venv` do projeto e por último à antiga pasta do diretório pai. O menu ganha **A** para o assistente. A opção 1 abre o assistente quando não encontra tarefa agendada. Se o código mudou e a checagem falhar, preserve as mudanças existentes e ajuste apenas esses trechos. `git diff --stat` mostra as modificações rastreadas. Use `git status --short` para ver os arquivos novos.

A tarefa agendada continua independente da janela. Para usá-la, faça a instalação na pasta do projeto e use `cookies-muse.txt` na raiz ou defina `MUSE_COOKIES` para a tarefa. O caminho escolhido na janela pertence ao assistente. Não mantenha a tarefa e a janela na mesma porta.

## Gerar o ZIP portátil para usuários

O fluxo `.github/workflows/muse-windows-portatil.yml` é opcional e manual. Depois de revisado e integrado na branch padrão, abra **Actions → Muse Gateway - Windows portatil → Run workflow**. O fluxo usa um executor Windows x64, roda os testes do assistente, abre e fecha a interface de teste, empacota Python e dependências com PyInstaller, verifica o carregamento do servidor e examina os nomes dos arquivos de saída. Ele gera o artefato `MuseGateway-Windows-x64` e não publica uma release.

Para distribuir, extraia o artefato em outra máquina Windows sem Python. Verifique que `MuseGateway.exe` abre com a pasta `_internal` ao lado. Faça o primeiro login com sua própria sessão em ambiente de teste, valide o OpenCode, feche e reabra. Publique apenas o artefato original limpo, depois de revisar licenças, assinatura e a lista de arquivos. A compilação não inclui assinatura de código.

### Critérios de aceitação

- Caminho com caracteres acentuados e espaços funciona. A primeira instalação cria a `.venv` no projeto e a segunda abertura reutiliza as dependências.
- Uma porta ocupada não recebe requisição autenticada do assistente e o processo existente permanece ativo.
- HTTP 200 com `ok: false` exibe falha de sessão. Um retorno de autenticação inválida não expõe o valor da chave.
- Um `opencode.jsonc` existente continua idêntico, incluindo comentários. O exemplo separado não contém a chave literal.
- A ação **Parar** encerra apenas o processo filho da janela e a porta volta a ficar disponível.
- O portátil funciona fora do projeto e sem Python instalado. Verifique também em uma máquina com uma configuração antiga do OpenCode.

### Escopo da validação local

Os testes usam sessões fictícias. A suíte cobre as decisões do assistente, HTTP e um processo Uvicorn real com backend substituto, validada também no Windows (Python 3.11 e 3.12, onde a saída colorida do Uvicorn quebrava a detecção de "pronto"). A criação e a reutilização da `.venv` foram exercitadas separadamente com pacotes de teste locais. A janela nativa, a compilação do executável (workflow manual) e a sessão Muse real ainda precisam da validação no ambiente de destino.
