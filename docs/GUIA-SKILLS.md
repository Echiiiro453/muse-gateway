# Guia de skills e mídia no muse-gateway

Exemplos com valores fictícios. Nunca use credenciais ou tokens reais aqui.
Os modelos em `docs/exemplos/skills/` são fixtures de laboratório, não
skills ativas.

## Como uma skill atravessa o gateway

1. O cliente OpenCode descobre a skill e a oferece ao modelo.
2. O modelo chama a ferramenta `skill` com nome, argumentos e ID da chamada.
3. O gateway transporta esse invoke até a sessão e, depois, transporta a
   continuação com o resultado da ferramenta.
4. O executor do cliente aplica o conteúdo da skill e segue a conversa.

O gateway faz transporte: leva o invoke e o resultado sem reescrever a
skill. Ele NÃO faz descoberta de skills, NÃO concede permissão e NÃO
seleciona skill espontaneamente — descoberta, permissão e seleção são do
cliente e do modelo.

## Como rodar o laboratório

```powershell
.venv\Scripts\python.exe -B -m pytest -q tests/test_skill_laboratorio.py
```

Cada prova mostra um contrato:

- marcadores aleatórios recebidos no início, meio e fim da instrução;
- controle negativo de truncamento (instrução cortada é detectada);
- isolamento entre conversas (uma conversa não vaza para outra);
- tamanhos de 1 a 96 KiB atravessando sem perda;
- UTF-8, CRLF, emoji e CJK preservados;
- URL Markdown na skill não ativa mídia por si só;
- nome de skill inexistente falha de forma explícita;
- resultado vazio é tratado como vazio, não como sucesso inventado.

## Imagem por URL e Base64 (exemplo fictício)

Pedido com `response_format` `"url"` em Bash, com a [chave local no ambiente](pt-BR/setup.md#verificar-o-acesso):

```bash
curl --noproxy '*' -X POST http://127.0.0.1:18081/v1/images/generations \
  -H "Authorization: Bearer $MUSE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"prompt":"um quadrado azul","size":"1024x1024","response_format":"url"}'
```

Resposta de exemplo:

```json
{"created": 1760000000, "data": [{"url": "/media/token-ficticio-123"}]}
```

Baixe os bytes com `GET /media/<token>` (aqui, `/media/token-ficticio-123`).
Com `"response_format": "b64_json"`, a resposta traz `data[0].b64_json`;
decodifique o Base64 para obter os bytes da imagem, sem baixar nada.

O campo `size` é aceito e ignorado: quem decide as dimensões é a geração.
Só imagem gerada na tentativa é entregue; se a tentativa devolver vídeo ou
citação em vez de imagem, a resposta é 502, não uma imagem substituta.

## Vídeo por chat (exemplo fictício)

Num pedido de chat que gera vídeo, a resposta chega com uma referência
Markdown para `/media/<token>`, por exemplo:

```markdown
[clipe.mp4](/media/token-ficticio-456)
```

Baixe `GET /media/token-ficticio-456` para obter os bytes do MP4. Markdown
de vídeo não é imagem: clientes devem tratar a referência como link de
abertura ou de salvar arquivo, não como `<img>` nem como miniatura.

## Diagnóstico de erro parcial

- **502 "não gerou media"**: a tentativa terminou sem mídia entregável.
  Confira o pedido e tente de novo; não há arquivo para baixar.
- **Resultado parcial após tool call inesperado**: a parte legítima já
  gerada é entregue, e o log marca
  `tool call inesperado após N anexo(s)`. Entregue o que veio e leia o log
  antes de repetir a geração.
- **Cancelamento do cliente**: se o cliente cancela, a geração para e não
  queima tentativas à toa. Recomece com um pedido novo quando quiser.

## Limites e expiração

- `MUSE_MEDIA_PROXY` liga o proxy de mídia que serve `/media/<token>`;
  sem ele, a referência pode não ser baixável pelo cliente.
- O token de mídia tem TTL e expira; anexos são únicos por geração, então
  baixe logo e não reutilize token de outra geração.
- `MUSE_MEDIA_MAX_BYTES` limita o tamanho do arquivo servido; mídia acima
  do limite não é entregue.
- Receber a referência não é baixar o arquivo: a referência só aponta para
  os bytes enquanto o token vale. Quem precisa do arquivo deve fazer o
  `GET /media/<token>` (ou decodificar o Base64) e guardar os bytes.
