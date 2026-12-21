FROM node:26-alpine AS builder

WORKDIR /app

RUN apk add --no-cache libc6-compat \
    && npm install --global pnpm@10.33.0

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm build && pnpm prune --prod

FROM node:26-alpine AS runtime

WORKDIR /app

RUN apk add --no-cache libc6-compat \
    && addgroup -S appuser \
    && adduser -S -G appuser appuser

ENV NODE_ENV=production

COPY --from=builder --chown=appuser:appuser /app/node_modules ./node_modules
COPY --from=builder --chown=appuser:appuser /app/.next ./.next
COPY --from=builder --chown=appuser:appuser /app/package.json ./package.json
COPY --from=builder --chown=appuser:appuser /app/next.config.ts ./next.config.ts

USER appuser

EXPOSE 3000

CMD ["node", "node_modules/next/dist/bin/next", "start", "--hostname", "0.0.0.0"]
