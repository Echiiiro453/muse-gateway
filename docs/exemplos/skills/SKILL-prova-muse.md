<!--
AVISO DE LABORATÓRIO — este modelo é fixture do executor de laboratório
(tests/test_skill_laboratorio.py); os placeholders são substituídos em tempo
de teste por marcadores aleatórios; NÃO instale como skill ativa; a pasta
docs/exemplos não é descoberta automaticamente por sessões normais.
-->

---
name: prova-muse
description: Confere a integridade de uma instrução longa de laboratório quando o usuário pede a prova de leitura.
---

# Prova de leitura

Quando o usuário pedir a prova de leitura, responda somente com as três
linhas de controle abaixo, na ordem, sem resumir nem reordenar:

inicio = {{VALOR_INICIO}}
meio = {{VALOR_MEIO}}
fim = {{VALOR_FIM}}

Esta instrução usa acentos de propósito — conexão, vídeo, ação — para
conferir que o texto atravessa a conexão sem perda de codificação. Se algum
valor estiver ausente ou truncado, diga isso em vez de inventar o trecho que
falta: a prova só vale com o início, o meio e o fim íntegros.
