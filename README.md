# Outline Admin

Web UI for Outline Server access keys. Create, copy, sync, and update the public host without SSH.

## One-click install (server)

Requires Docker. After this repo is public on GitHub:

```bash
curl -fsSL https://raw.githubusercontent.com/jackan1/outline-admin/main/install.sh | bash
```

The script installs **Outline Server** (if it is not already present), clones this repo, writes `OUTLINE_API_URL` from `/opt/outline/access.txt` into `.env`, and starts the admin UI on port **8090**. The login password is printed once (also stored in `.env` on the server; do not commit that file).

Override defaults if needed:

```bash
REPO_URL=https://github.com/jackan1/outline-admin.git \
INSTALL_DIR=/opt/outline-admin \
bash install.sh
```

Admin UI only (you already have an Outline Server elsewhere):

```bash
SKIP_OUTLINE_SERVER=1 bash install.sh
```

Then open `http://<server-ip>:8090`. Open the ports printed at the end on the cloud security group (admin UI, Outline API, and the VPN access-key port).

## Manual (Docker)

```bash
git clone https://github.com/jackan1/outline-admin.git
cd outline-admin
cp .env.example .env
# set ADMIN_PASSWORD, JWT_SECRET, APP_MASTER_KEY (32-byte base64)
docker compose up -d --build
```

## Local development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
cp .env.example .env   # fill credentials
mkdir -p data
uvicorn app.main:app --host 127.0.0.1 --port 8090
```

```bash
cd frontend && npm install && npm run dev
```

Dev UI: http://localhost:5174 (proxies `/api` to port 8090).

## License

MIT
