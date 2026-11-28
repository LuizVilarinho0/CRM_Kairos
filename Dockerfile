# Kairos web: site (React) + API (FastAPI) num contêiner só. Usado pelo Render (render.yaml).
# Segredos NÃO entram aqui: DATABASE_URL, MFA_CHAVE, ORIGENS e HOSTS vêm das variáveis de ambiente do serviço.

# 1) compila o site
FROM node:22-slim AS site
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# 2) API servindo o site compilado
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=America/Sao_Paulo
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app/api
COPY api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY api/ ./
COPY --from=site /web/dist /app/web/dist
RUN useradd --create-home kairos && chown -R kairos /app
USER kairos
# o Render passa a porta em $PORT; --proxy-headers para o IP real do usuário (limites de tentativas, horário de acesso)
CMD ["sh", "-c", "uvicorn kairos.principal:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
