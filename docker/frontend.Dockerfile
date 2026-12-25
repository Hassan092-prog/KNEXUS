# KNEXUS React frontend: static build served by unprivileged nginx on :8080.
#   docker compose build frontend
# VITE_* values are baked into the public bundle: never put secrets in them.

FROM node:22.23.5-alpine3.25 AS build
WORKDIR /src
COPY frontend/app/package.json frontend/app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/app/ ./
ARG VITE_API_BASE_URL=http://localhost:8002
ARG VITE_API_TIMEOUT_MS=90000
ARG VITE_DATA_MODE=live
ARG VITE_AUTH_MODE=demo
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_API_TIMEOUT_MS=$VITE_API_TIMEOUT_MS \
    VITE_DATA_MODE=$VITE_DATA_MODE \
    VITE_AUTH_MODE=$VITE_AUTH_MODE
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30.6-alpine
COPY docker/frontend-nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080
