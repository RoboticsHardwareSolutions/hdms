# Caddy + собранный SPA (Vue) в одном образе. Контекст — корень репозитория (deploy/caddy/Dockerfile.dockerignore).
FROM node:22-alpine AS spa
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM caddy:2-alpine
COPY deploy/caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=spa /app/dist /srv
EXPOSE 80 443 443/udp
