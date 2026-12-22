# The production web image: the built frontend, served by Caddy.
# Build from the repo root (the frontend imports from design/; see .dockerignore):
#   docker build -f deploy/web.Dockerfile --build-arg GIT_SHA=<commit> .
FROM node:22-slim AS build
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY design ../design
COPY frontend ./
RUN npm run build

FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /repo/frontend/dist /srv/www
# Which commit is live: the deploy job checks this after deploying.
ARG GIT_SHA=unknown
RUN echo "$GIT_SHA" > /srv/www/version.txt
