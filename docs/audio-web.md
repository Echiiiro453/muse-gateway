# Áudio e extração de links

[Documentação](README.md) · [Anexos, MP4 e consultas web](pt-BR/media.md) · [Voz ao vivo](realtime.md)

Use a chave do Gateway no header `Authorization: Bearer …`. Os dados enviados
para síntese, chat e transcrição são processados pelo provedor. As conversas
podem permanecer no histórico da conta.

- `POST /v1/audio/speech`, JSON:
  `{"model":"muse","voice":"default","input":"Bom dia!","response_format":"mp3"}`.
  Até 4.096 caracteres. Formatos: MP3 (padrão, codificado no Gateway), WAV ou
  PCM16 little-endian, mono, 24 kHz. O Gateway recebe até 4 MiB de PCM.
- `POST /v1/audio/transcriptions`, multipart: `file` obrigatório,
  `model=muse`, `response_format=json` (`{"text":"..."}`) ou `text`.
  A transcrição usa o chat com uma instrução fixa. Pode errar, resumir ou
  rejeitar uma fala que pareça uma promessa de ação. Sem marcação temporal.
- Chat e Responses: `{"type":"input_audio","input_audio":{"format":"wav","data":"<base64>"}}`.
  Messages: `{"type":"document","source":{"type":"base64","media_type":"audio/wav","data":"<base64>"}}`.
  WAV, MP3, M4A, Ogg, Opus em Ogg, FLAC e AAC ADTS, até 10 MiB por arquivo.
  A validação examina a estrutura, sem decodificar cada amostra.
- [Ditado e conversa](realtime.md): protocolo próprio via WebSocket local.

Para extrair links de HTML, use o modelo `muse-web` com `web_url` HTTPS
pública e `web_links:true`. A resposta inclui `gateway_web.links`, lista
de até 100 objetos `{"text":"…","url":"…"}`. A base é a URL final após
redirecionamentos. A extração considera o documento recebido, inclusive fora
do trecho entregue ao modelo. Não segue os links e não executa JavaScript.
Filtros de visibilidade e caminhos sensíveis são heurísticos. URLs de outra
origem, com query ou fragmento, são descartadas.
