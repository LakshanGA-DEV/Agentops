# Installation

## On your computer (macOS or Linux)

1. Install Python 3.11 or newer and Node.js 20.9 or newer. On a Mac: `brew install python@3.12 node`.
2. Run `./scripts/setup.sh`. It creates `backend/.venv` and `frontend/node_modules`. Nothing is installed elsewhere. It uses `uv` when you have it, and `pip` otherwise.
3. Run `./scripts/dev.sh` and open http://127.0.0.1:3000. Ctrl+C stops both programs.

`./scripts/dev.sh --demo` first creates `demo@example.com` with a filled demo project and asks for a password.

Data is stored in `backend/data/` (or in `AGENTOPS_DATA_DIR`): the SQLite database, and `.secret_key`, which encrypts provider keys. Back up both together. Without the secret key, stored provider keys cannot be read. Both are ignored by Git.

Windows was not tested. Use WSL, or Docker.

## Docker Compose

```bash
cp .env.example .env
# fill in AGENTOPS_SECRET_KEY and POSTGRES_PASSWORD; .env.example shows how to create them
docker compose up --build
```

This starts PostgreSQL 17, the API and the web app. Only the web app is reachable, at http://127.0.0.1:3000, and only from this computer. The API's address is fixed when the web image is built. To change it, rebuild with `--build-arg AGENTOPS_API_URL=...`.

## Settings

Every setting is explained in [`.env.example`](../.env.example). The ones that matter most:

| Variable | Default | Meaning |
|---|---|---|
| `AGENTOPS_ENVIRONMENT` | `development` | `production` requires a secret key and marks cookies as secure |
| `AGENTOPS_SECRET_KEY` | created in development | Encrypts provider keys. At least 32 characters in production |
| `AGENTOPS_DATABASE_URL` | SQLite | For example `postgresql://user:password@host/agentops` |
| `AGENTOPS_ALLOW_SIGNUP` | `true` | `false`: only people with an invitation can join |
| `AGENTOPS_ALLOW_PRIVATE_ENDPOINTS` | `false` | Needed for Ollama, vLLM and other servers on your own network |
| `AGENTOPS_ENABLE_CODE_EVALUATORS` | `false` | Runs Python from owners and from evaluated models in a limited process |

## A local model with Ollama

1. Start AgentOps with `AGENTOPS_ALLOW_PRIVATE_ENDPOINTS=true ./scripts/dev.sh`.
2. In **Integrations**, connect **Open-weight model server** with the address `http://localhost:11434/v1`. Leave the key empty.
3. Use the model's exact Ollama name when you create an agent or register a model.

This path was tested with a local stand-in server, not with Ollama itself.

## Update

```bash
git pull && ./scripts/setup.sh && ./scripts/dev.sh
```

The server applies database migrations when it starts. Make a copy of your data first.

## Problems

| You see | Do this |
|---|---|
| `Address already in use` | Another program uses port 3000 or 8000. Stop it. `lsof -i :3000` shows which one. |
| "The API server did not answer" | The API is not running. Look at the terminal of `dev.sh`. |
| "This address is not allowed" when you connect a local model | Set `AGENTOPS_ALLOW_PRIVATE_ENDPOINTS=true`. |
| Signed out again and again in production | Cookies are marked secure there. Use HTTPS, or `AGENTOPS_COOKIE_SECURE=false` on a private machine. |
