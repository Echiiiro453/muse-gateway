# muse-gateway — imagem de runtime.
#
# IMPORTANTE: cookies da conta Muse NUNCA entram na imagem. Monte o arquivo
# Netscape em runtime (compose: bind mount read-only) e aponte MUSE_COOKIES
# para o caminho dentro do container (default abaixo: /app/cookies-muse.txt).

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MUSE_COOKIES=/app/cookies-muse.txt \
    MUSE_STATE_DIR=/app/state

WORKDIR /app

# Camada de dependencias primeiro (cache de build).
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Codigo do gateway. scripts/ nao e necessario em runtime.
COPY server.py ./
COPY muse/ ./muse/

# Usuario nao-root; /app/state precisa ser gravavel para sessions.json,
# gateway-nodes.json e gateway-api-key.txt gerados em runtime (volume
# persistente no compose; veja MUSE_STATE_DIR).
RUN useradd --uid 10001 --create-home --home-dir /home/gateway \
        --shell /usr/sbin/nologin gateway \
 && mkdir -p /app/state \
 && chown -R gateway:gateway /app /app/state

USER gateway

EXPOSE 18081

# server.py e o entrypoint suportado: ele inicializa o state do app (cookies,
# port, API key no GatewayGuard) e chama uvicorn em 0.0.0.0:18081.
# Rodar "uvicorn server:app" direto NAO funciona (state vazio -> lifespan
# KeyError em cookies_file e middleware fail-closed 503 sem api key).
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "18081"]
