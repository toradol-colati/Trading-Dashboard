# ── API Gateway Dockerfile ────────────────────────────────────
# Node.js 20 Alpine — Fastify + WebSocket + node-pg-migrate
# ──────────────────────────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --ignore-scripts
COPY tsconfig.json ./
COPY src/ ./src/
RUN npm run build

FROM node:20-alpine AS runner

RUN addgroup -S ugt && adduser -S ugt -G ugt
WORKDIR /app

COPY --from=builder /app/package.json /app/package-lock.json* ./
RUN npm ci --omit=dev --ignore-scripts

COPY --from=builder /app/dist/ ./dist/
COPY --from=builder /app/src/db/migrations/ ./dist/db/migrations/

# Exam projects: /exam-input holds the values typed in the UGT page (written here, read by the
# exam-networks service); /exam-net-data is the volume of that service, only read here. Both are
# prepared so that the volumes work whichever container creates them first.
RUN mkdir -p /exam-input /exam-net-data && chown ugt:ugt /exam-input && chmod 1777 /exam-net-data

USER ugt
EXPOSE 3001

HEALTHCHECK --interval=15s --timeout=5s --retries=3 \
  CMD wget --no-verbose --tries=1 --spider http://127.0.0.1:3001/health || exit 1

CMD ["node", "dist/server.js"]
