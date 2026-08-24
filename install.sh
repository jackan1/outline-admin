#!/usr/bin/env bash
# One-click install: Outline Server + this admin UI.
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/jackan1/outline-admin/main/install.sh | bash
#   REPO_URL=... INSTALL_DIR=... bash install.sh
#   SKIP_OUTLINE_SERVER=1 bash install.sh   # admin UI only
set -euo pipefail
OUTLINE_INSTALL_URL="${OUTLINE_INSTALL_URL:-https://raw.githubusercontent.com/Jigsaw-Code/outline-server/master/src/server_manager/install_scripts/install_server.sh}"
SHADOWBOX_DIR="${SHADOWBOX_DIR:-/opt/outline}"
SKIP_OUTLINE_SERVER="${SKIP_OUTLINE_SERVER:-0}"

REPO_URL="${REPO_URL:-https://github.com/jackan1/outline-admin.git}"
BRANCH="${BRANCH:-main}"
if [ "$(id -u)" -eq 0 ]; then
  INSTALL_DIR="${INSTALL_DIR:-/opt/outline-admin}"
else
  INSTALL_DIR="${INSTALL_DIR:-$HOME/outline-admin}"
fi

log() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

sudo_if_needed() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1; then
    sudo "$@"
  else
    die "need root (or sudo) to install packages"
  fi
}

pkg_install() {
  if command -v dnf >/dev/null 2>&1; then
    sudo_if_needed dnf install -y "$@"
  elif command -v yum >/dev/null 2>&1; then
    sudo_if_needed yum install -y "$@"
  elif command -v apt-get >/dev/null 2>&1; then
    sudo_if_needed apt-get update -y
    sudo_if_needed apt-get install -y "$@"
  else
    die "no dnf/yum/apt; install $* manually"
  fi
}

install_docker() {
  if command -v docker >/dev/null 2>&1; then
    return
  fi
  log "installing docker (Amazon Linux uses yum/dnf, not get.docker.com)"
  if command -v amazon-linux-extras >/dev/null 2>&1; then
    sudo_if_needed amazon-linux-extras install -y docker
  elif command -v dnf >/dev/null 2>&1; then
    sudo_if_needed dnf install -y docker
  elif command -v yum >/dev/null 2>&1; then
    sudo_if_needed yum install -y docker
  elif command -v apt-get >/dev/null 2>&1; then
    sudo_if_needed apt-get update -y
    sudo_if_needed apt-get install -y docker.io
  else
    die "cannot install docker: no dnf/yum/apt"
  fi
  command -v docker >/dev/null 2>&1 || die "docker package installed but docker binary not found"
}

start_docker() {
  if command -v systemctl >/dev/null 2>&1; then
    sudo_if_needed systemctl enable --now docker 2>/dev/null || true
  fi
  if command -v service >/dev/null 2>&1; then
    sudo_if_needed service docker start 2>/dev/null || true
  fi
}

install_compose_plugin() {
  if docker_bin compose version >/dev/null 2>&1; then
    return
  fi
  if command -v docker-compose >/dev/null 2>&1; then
    return
  fi
  log "installing docker compose"
  pkg_install docker-compose-plugin 2>/dev/null || true
  if docker_bin compose version >/dev/null 2>&1; then
    return
  fi
  local arch os dest
  os="$(uname -s | tr '[:upper:]' '[:lower:]')"
  arch="$(uname -m)"
  case "$arch" in
    x86_64|amd64) arch="x86_64" ;;
    aarch64|arm64) arch="aarch64" ;;
  esac
  dest="/usr/local/lib/docker/cli-plugins"
  sudo_if_needed mkdir -p "$dest"
  sudo_if_needed curl -fsSL \
    "https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-${os}-${arch}" \
    -o "$dest/docker-compose"
  sudo_if_needed chmod +x "$dest/docker-compose"
}

if ! command -v git >/dev/null 2>&1; then
  log "installing git"
  pkg_install git
fi
if ! command -v openssl >/dev/null 2>&1; then
  log "installing openssl"
  pkg_install openssl
fi
if ! command -v curl >/dev/null 2>&1; then
  log "installing curl"
  pkg_install curl
fi

install_docker
start_docker

docker_bin() {
  if docker info >/dev/null 2>&1; then
    docker "$@"
  else
    sudo_if_needed docker "$@"
  fi
}

install_compose_plugin

if docker_bin compose version >/dev/null 2>&1; then
  compose() { docker_bin compose "$@"; }
elif command -v docker-compose >/dev/null 2>&1; then
  compose() { sudo_if_needed docker-compose "$@"; }
else
  die "docker compose is required"
fi

container_named() {
  docker_bin ps -a --format '{{.Names}}' | grep -qx "$1"
}

container_running() {
  docker_bin ps --format '{{.Names}}' | grep -qx "$1"
}

read_outline_api_url() {
  local f="${SHADOWBOX_DIR}/access.txt"
  if sudo_if_needed test -s "$f"; then
    sudo_if_needed grep '^apiUrl:' "$f" | sed 's/^apiUrl://' | tr -d '\r\n'
  fi
}

host_from_url() {
  printf '%s' "$1" | sed -e 's#^[a-zA-Z][a-zA-Z0-9+.-]*://##' -e 's#[/:].*##'
}

port_from_url() {
  printf '%s' "$1" | sed -n 's#^.*://[^/:]*:\([0-9][0-9]*\).*#\1#p'
}

detect_public_hostname() {
  if [ -n "${OUTLINE_HOSTNAME:-}" ]; then
    printf '%s' "$OUTLINE_HOSTNAME"
    return
  fi
  local token="" ip=""
  token="$(curl -fsS --max-time 2 -X PUT "http://169.254.169.254/latest/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60" 2>/dev/null || true)"
  if [ -n "$token" ]; then
    ip="$(curl -fsS --max-time 2 -H "X-aws-ec2-metadata-token: $token" \
      http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true)"
    ip="$(printf '%s' "$ip" | tr -d ' \n')"
    if [ -n "$ip" ]; then
      printf '%s' "$ip"
      return
    fi
  fi
  curl -fsS --max-time 5 --ipv4 https://icanhazip.com/ 2>/dev/null | tr -d ' \n' || true
}

set_env_value() {
  local key="$1" val="$2" file="$3" tmp
  tmp="$(mktemp)"
  awk -v key="$key" -v val="$val" '
    BEGIN { found = 0 }
    $0 ~ ("^" key "=") { print key "=" val; found = 1; next }
    { print }
    END { if (!found) print key "=" val }
  ' "$file" > "$tmp"
  mv "$tmp" "$file"
  chmod 600 "$file"
}

write_compose_override() {
  local host="$1"
  [ -n "$host" ] || return 0
  cat > docker-compose.override.yml <<EOF
# generated by install.sh — app container reaches local Outline via the public IP
services:
  app:
    extra_hosts:
      - "${host}:host-gateway"
EOF
}

install_outline_server() {
  local api_url hostname tmp script_args=()
  if [ "$SKIP_OUTLINE_SERVER" = "1" ]; then
    log "SKIP_OUTLINE_SERVER=1, not installing Outline Server" >&2
    return 0
  fi

  api_url="$(read_outline_api_url || true)"
  if [ -n "$api_url" ]; then
    log "Outline Server already installed ($SHADOWBOX_DIR/access.txt)" >&2
    if ! container_running shadowbox; then
      if sudo_if_needed test -x "${SHADOWBOX_DIR}/persisted-state/start_container.sh"; then
        log "starting existing Outline Server" >&2
        sudo_if_needed bash "${SHADOWBOX_DIR}/persisted-state/start_container.sh" >&2
      fi
    fi
    printf '%s' "$api_url"
    return 0
  fi

  if container_named shadowbox; then
    die "docker container 'shadowbox' exists but $SHADOWBOX_DIR/access.txt is missing. Restore access.txt or: docker rm -f shadowbox"
  fi

  hostname="$(detect_public_hostname || true)"
  tmp="$(mktemp)"
  log "downloading Outline Server installer" >&2
  curl -fsSL "$OUTLINE_INSTALL_URL" -o "$tmp"
  [ -s "$tmp" ] || die "failed to download Outline installer"

  log "installing Outline Server" >&2
  if [ -n "$hostname" ]; then
    script_args+=(--hostname "$hostname")
    log "Outline hostname: $hostname" >&2
  fi
  if [ -n "${OUTLINE_API_PORT:-}" ]; then
    script_args+=(--api-port "$OUTLINE_API_PORT")
  fi
  if [ -n "${OUTLINE_KEYS_PORT:-}" ]; then
    script_args+=(--keys-port "$OUTLINE_KEYS_PORT")
  fi
  if [ "${#script_args[@]}" -gt 0 ]; then
    sudo_if_needed env SHADOWBOX_DIR="$SHADOWBOX_DIR" bash "$tmp" "${script_args[@]}" >&2
  else
    sudo_if_needed env SHADOWBOX_DIR="$SHADOWBOX_DIR" bash "$tmp" >&2
  fi
  rm -f "$tmp"

  api_url="$(read_outline_api_url || true)"
  [ -n "$api_url" ] || die "Outline Server installed but could not read apiUrl from $SHADOWBOX_DIR/access.txt"
  printf '%s' "$api_url"
}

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

OUTLINE_API_URL="$(install_outline_server)"
OUTLINE_API_HOST="$(host_from_url "${OUTLINE_API_URL:-}")"
OUTLINE_API_PORT_OPEN="$(port_from_url "${OUTLINE_API_URL:-}")"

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
OUTLINE_API_URL=${OUTLINE_API_URL}
EOF
  chmod 600 .env
  log "wrote $INSTALL_DIR/.env"
else
  log "keeping existing $INSTALL_DIR/.env"
  if [ -n "${OUTLINE_API_URL}" ]; then
    current_url="$(grep '^OUTLINE_API_URL=' .env | sed 's/^OUTLINE_API_URL=//' | tr -d '\r\n' || true)"
    if [ -z "$current_url" ]; then
      set_env_value OUTLINE_API_URL "$OUTLINE_API_URL" .env
      log "wrote OUTLINE_API_URL into $INSTALL_DIR/.env"
    fi
  fi
fi

if [ -n "${OUTLINE_API_HOST}" ]; then
  write_compose_override "$OUTLINE_API_HOST"
fi

log "starting..."
if ! compose up -d --build --force-recreate; then
  log "compose failed; retrying without extra_hosts override"
  rm -f docker-compose.override.yml
  compose up -d --build --force-recreate
fi

ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
[ -n "$ip" ] || ip="127.0.0.1"

keys_port=""
if [ -n "${OUTLINE_API_URL}" ]; then
  local_api="$(printf '%s' "$OUTLINE_API_URL" | sed 's#https://[^/]*#https://127.0.0.1#')"
  keys_port="$(curl -sk --max-time 8 "${local_api}/access-keys" 2>/dev/null \
    | grep -o '"port":[0-9]*' | head -1 | cut -d: -f2 || true)"
fi

log ""
log "running at http://${ip}:8090"
if [ -n "$NEW_PASSWORD" ]; then
  log "login password: ${NEW_PASSWORD}"
  log "(also in $INSTALL_DIR/.env — keep that file private)"
else
  log "login password is the existing ADMIN_PASSWORD in $INSTALL_DIR/.env"
fi
if [ -n "${OUTLINE_API_URL}" ]; then
  log "Outline Server apiUrl is in $INSTALL_DIR/.env (OUTLINE_API_URL)"
  log "access.txt: $SHADOWBOX_DIR/access.txt"
  log ""
  log "open these ports on the cloud security group / firewall:"
  log "  TCP 8090 (this admin UI)"
  if [ -n "$OUTLINE_API_PORT_OPEN" ]; then
    log "  TCP ${OUTLINE_API_PORT_OPEN} (Outline API)"
  fi
  if [ -n "$keys_port" ]; then
    log "  TCP and UDP ${keys_port} (VPN access keys)"
  else
    log "  TCP and UDP for the Outline access-key port"
  fi
else
  log "Outline Server was not installed. Paste apiUrl in the web UI, or re-run without SKIP_OUTLINE_SERVER=1."
fi
