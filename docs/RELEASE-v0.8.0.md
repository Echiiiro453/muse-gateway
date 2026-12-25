# v0.8.0 — estabilidade, revisão de goals e mídia

Consolida as melhorias desde a v0.7.0, incluindo as rodadas auditadas de
revisão, backup/restore, sessões longas e a rodada Noite Muse.

## Destaques

- **Revisão de goals:** veredito único validado, evidências vinculadas à
  sessão, orçamento limitado e bloqueio de ferramentas do revisor.
  JSON ambíguo ou inválido não vira conclusão válida; respostas com e sem
  stream seguem o mesmo contrato.
- **Sessões e continuidade:** compactação isolada, preservação de sessões
  ativas, correções de TTL/locks e journal de continuações/resultados
  incertos. O detector de promessa reduz recuperações desnecessárias.
- **Backup e restore:** manifesto, snapshots de SQLite vivo, bancos
  externos e rollback da publicação de arquivos após falha.
- **Imagens:** `/v1/images/generations` usa anexos estruturados do turno;
  citações em Markdown, vídeos e tipos contraditórios são rejeitados como
  origem de imagem.
- **Operação:** assistente Windows, workflow manual para pacote portátil,
  readiness, diagnóstico de expiração e versão interna alinhada à release.
- **Cobertura:** laboratório de skills, bytes de mídia, contratos ASGI/SDK,
  rajada de 32 consumidores e retomada de estado entre processos.

## Validação

Base de funcionalidades `1fa2523`: **2004 testes passaram, 4 skips**
por limitações de symlink/permissões POSIX no Windows. Carga offline de
**1000 pedidos, zero erros**; CI aprovado nos oito jobs (Ubuntu/Windows,
Python 3.11–3.13, contratos SDK e Docker).

Auditoria: [`docs/AUDITORIA-NOITE-PUBLICACAO.md`](https://github.com/Echiiiro453/muse-gateway/blob/v0.8.0/docs/AUDITORIA-NOITE-PUBLICACAO.md).
Changelog: [`CHANGELOG.md`](https://github.com/Echiiiro453/muse-gateway/blob/v0.8.0/CHANGELOG.md).

## Docker

```sh
docker pull ghcr.io/echiiiro453/muse-gateway:v0.8.0
```

O workflow da tag publica a imagem versionada e atualiza `latest`.

## Limites conhecidos

- Os ensaios desta rodada usam backend Muse simulado; não medem capacidade
  da conta real, cobrança nem o ciclo completo do OpenCode instalado.
- O journal de restore não implementa recuperação automática após perda
  de energia ou encerramento forçado.
- O parser JSON genérico fora da revisão ainda pode aceitar constantes
  não JSON; o endurecimento descrito acima se aplica à revisão.
