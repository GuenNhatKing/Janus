FROM node:26-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM nginx:alpine AS runtime

ENV DOMAIN_NAME=_

COPY nginx/http.conf.template /etc/nginx/nginx-templates/http.conf.template
COPY nginx/https.conf.template /etc/nginx/nginx-templates/https.conf.template
COPY nginx/15-select-nginx-template.sh /docker-entrypoint.d/15-select-nginx-template.sh
RUN chmod +x /docker-entrypoint.d/15-select-nginx-template.sh
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80 443

CMD ["nginx", "-g", "daemon off;"]