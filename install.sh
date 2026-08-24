#!/usr/bin/env bash
# One-click install: clone, generate credentials, start with Docker.
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/jackan1/outline-admin-/main/install.sh | bash
#   REPO_URL=... INSTALL_DIR=... bash install.sh
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/jackan1/outline-admin-.git}"
BRANCH="${BRANCH:-main}"
if [ "$(id -u)" -eq 0 ]; then
  INSTALL_DIR="${INSTALL_DIR:-/opt/outline-admin}"
else
  INSTALL_DIR="${INSTALL_DIR:-$HOME/outline-admin}"
fi

log() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

need() {
  command -v "$1" >/dev/null 2>&1 || die "missing $1"
}

need git
need openssl
if ! command -v docker >/dev/null 2>&1; then
  die "Docker is required. Install: curl -fsSL https://get.docker.com | sh"
fi
if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  die "docker compose plugin is required"
fi

mkdir -p "$(dirname "$INSTALL_DIR")"
if [ -d "$INSTALL_DIR/.git" ]; then
  log "updating $INSTALL_DIR"
  git -C "$INSTALL_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$INSTALL_DIR" checkout -q "$BRANCH"
  git -C "$INSTALL_DIR" pull --ff-only origin "$BRANCH"
else
  log "cloning $REPO_URL -> $INSTALL_DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
fi

cd "$INSTALL_DIR"
mkdir -p data
chmod 700 data

NEW_PASSWORD=""
if [ ! -f .env ]; then
  NEW_PASSWORD="$(openssl rand -base64 18 | tr -d '/+=' | head -c 20)"
  jwt="$(openssl rand -base64 48 | tr -d '\n')"
  master="$(openssl rand -base64 32 | tr -d '\n')"
  umask 077
  cat > .env <<EOF
ADMIN_PASSWORD=${NEW_PASSWORD}
JWT_SECRET=${jwt}
APP_MASTER_KEY=${master}
DATABASE_URL=sqlite+aiosqlite:////data/outline.db
OUTLINE_API_URL=
EOF
  chmod 600 .env
  log "wrote $INSTALL_DIR/.env"
else
  log "keeping existing $INSTALL_DIR/.env"
fi

log "starting..."
"${COMPOSE[@]}" up -d --build

ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
[ -n "$ip" ] || ip="127.0.0.1"

log ""
log "running at http://${ip}:8090"
if [ -n "$NEW_PASSWORD" ]; then
  log "login password: ${NEW_PASSWORD}"
  log "(also in $INSTALL_DIR/.env — keep that file private)"
else
  log "login password is the existing ADMIN_PASSWORD in $INSTALL_DIR/.env"
fi
