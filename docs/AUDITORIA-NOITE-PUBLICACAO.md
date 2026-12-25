# Auditoria da rodada Noite Muse — publicação

Data: 2026-12-25. Base: `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387`.

## Resultado

Rodada validada localmente para publicação no GitHub. Revisão do export
`autopilot-099469b5-4c68-4efa-a303-c0046090eb20 (5).md`, do diff e dos
artefatos contra os arquivos presentes no disco.

Principais mudanças conferidas:

- Images usa a origem estruturada dos anexos da tentativa, com rejeição
  de vídeos, tipos contraditórios e referências presentes apenas no texto.
- Expiração trata timestamps inteiros fora do intervalo de float.
- Replay do journal preserva a ordem dos turnos reabertos e distingue
  IDs explícitos de entradas anônimas.
- Detector de promessa distingue substantivos, passado e condicionais.
- Testes adicionais cobrem transporte de skills, mídia via ASGI/SDK,
  concorrência e retomada de estado entre processos.

## Evidências desta auditoria

- `scripts/validar_noite.py`, com Python 3.12.10 e Node 24.24.0:
  **2004 passed, 4 skipped em 188,49 s**, seguido de carga offline
  com **1000 pedidos e zero erros**. Validador concluído com sucesso.
- Skips: três casos dependem de symlink e um de permissões POSIX
  indisponíveis neste ambiente Windows.
- Fingerprint antes e depois da validação:
  `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
- Manifesto histórico: **24 entradas, zero divergências** de tamanho/hash.
- Reconstrução independente: archive da base, aplicação de
  `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e comparação byte a byte dos
  **31 alvos, zero divergências**; fingerprint reconstruído igual ao disco.
- Relatório histórico de carga cadenciada: modo offline, 1000 pedidos,
  zero erros, `runtime.real_elapsed_s = 1813.156`. A reexecução desta
  auditoria usou tempo virtual, conforme o validador.
- Stage seletivo conferido contra chave e valores de cookies locais, além
  de padrões de credenciais: nenhuma ocorrência detectada.
- PNG do usuário preservado fora do stage; SHA-256 conferido:
  `f7017d602408aa5c8d97678d4bc5d6b3e51f1d3f9c1bb38545eeb1bfad641489`.
- `git diff --cached --check` limpo para fontes e documentação corrente.
  Os avisos restantes são espaços de contexto dos dois patches históricos
  e do diff incorporado em `Autopilot-Muse-Gateway-Noite.md`, preservados
  como artefatos da rodada.

## Limites da evidência

O backend Muse é simulado nos ensaios. Os resultados comprovam os contratos
locais exercitados, mas não capacidade da conta real, throughput remoto,
consumo faturado ou o ciclo completo no cliente OpenCode instalado.
Os 1.009.888 tokens da carga são estimados.

Esta auditoria acompanha o pedido de análise e publicação no GitHub.
Deploy e release continuam sujeitos à decisão explícita do usuário.
