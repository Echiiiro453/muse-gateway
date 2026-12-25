<!--
AVISO DE LABORATÓRIO — este modelo é fixture do executor de laboratório
(tests/test_skill_laboratorio.py); a ferramenta quadro_teste é do executor
falso de laboratório, não recurso nativo da Muse; NÃO instale como skill
ativa; a pasta docs/exemplos não é descoberta automaticamente por sessões
normais.
-->

---
name: quadro-muse
description: Gera um quadro de teste com quadrado e círculo usando a ferramenta local quadro_teste e entrega a referência da imagem obtida.
---

# Quadro de teste

1. Use a cor e a proporção pedidas pelo usuário; se ele não pedir, não
   invente preferência — use o padrão da ferramenta.
2. Peça à ferramenta LOCAL `quadro_teste` um único quadro com um quadrado e
   um círculo, na cor e na proporção do pedido.
3. Confira no retorno a largura, a altura, o tipo e a referência da imagem
   antes de entregar qualquer coisa.
4. Se o retorno for texto ou vídeo, informe que falta a imagem — texto ou
   vídeo não completam esta tarefa.
5. Entregue só a referência obtida e uma descrição curta do quadro. Nunca
   invente URL, nome de arquivo ou dimensões que o retorno não trouxe.
