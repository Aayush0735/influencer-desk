#!/usr/bin/env sh
# Create backend/.env with fresh secrets, and .env for docker compose. Existing files are kept.
set -eu
cd "$(dirname "$0")/.."
secret() { openssl rand -base64 "$1" | tr '+/' '-_' | tr -d '\n'; }
if [ ! -f backend/.env ]; then
  pg=$(secret 18)
  sed -e "s#influencer:change-me@#influencer:$pg@#" -e "s#^SECRET_KEY=change-me#SECRET_KEY=$(secret 48)#" \
      -e "s#^PII_ENCRYPTION_KEY=change-me#PII_ENCRYPTION_KEY=$(secret 32)#" \
      -e "s#^SEED_PASSWORD=change-me#SEED_PASSWORD=$(secret 12)#" backend/.env.example > backend/.env
  echo "Created backend/.env with generated secrets"
fi
[ -f .env ] || { echo "POSTGRES_PASSWORD=$(secret 18)" > .env; echo "Created .env for docker compose"; }
