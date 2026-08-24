# Outline Admin

Web UI for Outline Server access keys. Create, copy, sync, and update the public host without SSH.

## One-click install (server)

Requires Docker. After this repo is public on GitHub:

```bash
curl -fsSL https://raw.githubusercontent.com/jackan1/outline-admin-/main/install.sh | bash
```

The script clones the repo, generates local credentials, builds the image, and starts the app on port **8090**. The login password is printed once (also stored in `.env` on the server; do not commit that file).

Override defaults if needed:

```bash
REPO_URL=https://github.com/jackan1/outline-admin-.git \
INSTALL_DIR=/opt/outline-admin \
bash install.sh
```

Then open `http://<server-ip>:8090`. Use **Configure server** and paste `apiUrl` from the Outline Server `access.txt`.

## Manual (Docker)

```bash
git clone https://github.com/jackan1/outline-admin-.git
cd outline-admin-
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
