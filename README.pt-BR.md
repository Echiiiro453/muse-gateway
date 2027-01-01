# ![Muse Gateway](docs/assets/muse-gateway.svg)

[English](README.md) · **Português do Brasil** · [Documentação](docs/README.md) · [Histórico de versões](CHANGELOG.md) · [Como contribuir](CONTRIBUTING.md)

[![CI](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml)
[![Última versão](https://img.shields.io/github/v/release/Echiiiro453/muse-gateway?color=087c70)](https://github.com/Echiiiro453/muse-gateway/releases/latest)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998)](docs/pt-BR/setup.md)
[![Licença MIT](https://img.shields.io/badge/License-MIT-6552ad)](LICENSE)

Conecte o **OpenCode, Claude Code, Codex ou seu próprio aplicativo** à sua sessão do [Muse](https://muse.ai). O Muse Gateway traduz requisições nos formatos OpenAI e Anthropic, transmite as respostas em tempo real e devolve as chamadas de ferramentas ao cliente.

O Gateway roda em `127.0.0.1:18081`, sem navegador. **O Muse processa os pedidos remotamente.** Este projeto experimental é independente da Meta. Use apenas sua própria conta e confira os termos do serviço antes de conectar.

## Início rápido

Você precisa de uma sessão ativa do Muse e de um **arquivo privado de cookies no formato Netscape** dessa sessão. Guarde-o fora do repositório. Tanto o arquivo quanto a chave do Gateway dão acesso à conta. [Guia de segurança](docs/SECURITY.md)

| Ambiente | Por onde começar |
| --- | --- |
| Windows | Abra [Muse.cmd](Muse.cmd) na pasta extraída. Clique em **Procurar** → selecione os cookies → **Iniciar**. [Guia do Windows](docs/muse-facil.md) |
| Linux | [Instalação rápida](docs/pt-BR/setup.md#linux): `bash install.sh --cookies "$HOME/cookies-muse.txt" --start` |
| macOS | Siga os comandos abaixo com Python 3.11+ e pip. |
| Docker Compose | [Monte o arquivo de cookies, inicie o serviço e confira a conexão](docs/pt-BR/setup.md#docker-compose). |

```bash
git clone https://github.com/Echiiiro453/muse-gateway.git
cd muse-gateway
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --cookies "$HOME/.config/muse-gateway/cookies-muse.txt"
```

Ajuste o caminho dos cookies antes de iniciar. Em outro terminal, execute `python3 scripts/watchdog.py --verbose` na raiz do projeto. Procure por `[watchdog] ok`. Essa verificação consulta o serviço sem gerar uma resposta de chat.

**Próximo passo:** [Enviar a primeira mensagem](docs/pt-BR/clients.md) · [Configurar o OpenCode](docs/pt-BR/clients.md#opencode) · [Resolver problemas de inicialização](docs/pt-BR/setup.md#diagnóstico)

## Escolha a interface

| Objetivo | Interface | Guia |
| --- | --- | --- |
| Conversar, receber respostas em streaming e usar ferramentas | `POST /v1/chat/completions` · `POST /v1/responses` · `POST /v1/messages` | [Clientes e SDKs](docs/pt-BR/clients.md) |
| Analisar imagens, documentos, áudio ou MP4 | Anexos na última mensagem do usuário | [Formatos e limites](docs/pt-BR/media.md) |
| Gerar ou baixar mídia | `POST /v1/images/generations` · `GET /media/{token}` | [Mídia gerada](docs/pt-BR/media.md#mídia-gerada) |
| Transcrever ou sintetizar voz | `POST /v1/audio/transcriptions` · `POST /v1/audio/speech` | [Áudio](docs/pt-BR/media.md#áudio) |
| Ditar ou conversar por voz | `WS /v1/realtime` · `WS /v1/realtime/native` (opcional) | [Voz ao vivo](docs/realtime.md) |
| Ler uma página pública ou consultar fontes | `muse-web` em uma consulta de texto independente | [Consultas web](docs/pt-BR/media.md#consultas-web) |
| Acompanhar o serviço | `GET /readyz` · `GET /healthz` · `GET /metrics` | [Operação](docs/pt-BR/operations.md) |

Cada cliente decide quais anexos pode enviar e quando executar uma ferramenta. Use o modelo `muse` para conversar e reserve `muse-compaction` para [resumos](docs/COMPACTION.md).

<details>
<summary><strong>Demonstração: o OpenCode corrige um arquivo e roda os testes</strong></summary>

![O OpenCode lê o arquivo, edita o código e verifica a correção com testes](docs/assets/opencode-demo.gif)

</details>

<details>
<summary><strong>Demonstração: conexão, streaming e chamada nativa de ferramenta</strong></summary>

![Terminal com uma verificação autenticada, uma resposta em streaming e uma chamada de ferramenta](docs/assets/demo.gif)

</details>

## Recursos do projeto

[Configuração](docs/pt-BR/configuration.md) · [Arquitetura](docs/pt-BR/architecture.md) · [Relatar um erro](https://github.com/Echiiiro453/muse-gateway/issues/new/choose) · [Relatar uma falha de segurança em privado](SECURITY.md#reporting-a-vulnerability) · [Licença MIT](LICENSE)
