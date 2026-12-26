#!/bin/sh
set -eu

DOMAIN="${DOMAIN_NAME:-_}"
CERT_DIR="/etc/letsencrypt/live/${DOMAIN}"

mkdir -p /etc/nginx/templates

if [ "$DOMAIN" != "_" ] && [ -s "${CERT_DIR}/fullchain.pem" ] && [ -s "${CERT_DIR}/privkey.pem" ]; then
    echo "SSL certificate found for ${DOMAIN}. Enabling HTTPS (port 443) + HTTP redirect (port 80)."
    cp /etc/nginx/nginx-templates/https.conf.template /etc/nginx/templates/default.conf.template
else
    echo "No SSL certificate found for ${DOMAIN}. Starting in HTTP-only mode (port 80)."
    cp /etc/nginx/nginx-templates/http.conf.template /etc/nginx/templates/default.conf.template
fi
