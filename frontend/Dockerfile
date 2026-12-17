# syntax=docker/dockerfile:1.7
# Build context is the REPO ROOT: `docker build -f frontend/Dockerfile .`
# Stage 1 builds the SPA, stage 2 is a tiny carrier that copies dist/ into /out (a named volume
# mounted by compose). See deploy/caddy/Dockerfile for the single-image alternative.
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM alpine:3.22
COPY --from=build /app/dist /dist
# A named volume is not emptied on rebuild, so stale hashed assets are removed explicitly.
CMD ["sh", "-c", "rm -rf /out/* && cp -r /dist/. /out/"]
