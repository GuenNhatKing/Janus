FROM node:26-alpine

WORKDIR /app

RUN addgroup -S appuser && adduser -S -G appuser appuser
RUN npm install --global pnpm@10.33.0

COPY . .

RUN pnpm install --frozen-lockfile \
    && pnpm build \
    && chown -R appuser:appuser /app

ENV NODE_ENV=production

USER appuser

EXPOSE 3000

CMD ["pnpm", "start", "--hostname", "0.0.0.0"]
