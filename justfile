export GRIP_DB_PORT := env("GRIP_DB_PORT", "54332")
export GRIP_BACKEND_PORT := env("GRIP_BACKEND_PORT", "8610")
export GRIP_FRONTEND_PORT := env("GRIP_FRONTEND_PORT", "5610")
export GRIP_DATABASE_URL := env("GRIP_DATABASE_URL", "postgresql://grip:grip-dev@127.0.0.1:" + GRIP_DB_PORT + "/grip")

# List the commands
default:
    @just --list

# Install dependencies and the commit hooks, once per clone
setup: install
    uv run --locked --project backend pre-commit install
    sh scripts/install_pre_push.sh

[private]
install:
    uv sync --locked --project backend
    cd frontend && npm ci

# Start database, server and screens
start: install database serve

[parallel]
[private]
serve: backend frontend

[private]
database:
    podman compose up --detach --wait database

[private]
backend:
    cd backend && uv run --locked uvicorn grip.app:create_app --factory --reload --reload-dir src --port "$GRIP_BACKEND_PORT"

[private]
frontend:
    cd frontend && npm run dev

# Stop the development database, its data stays
stop:
    podman compose down

# Run every check of a commit over the whole repository
check:
    uv run --locked --project backend pre-commit run --all-files

# Check the types of server and screens
types:
    cd backend && uv run --locked ty check src tests ../scripts
    cd frontend && npm run types

# Run all tests
test: database test-backend test-frontend

test-backend:
    cd backend && uv run --locked pytest

test-frontend:
    cd frontend && npm test

# Preview a pull request on this machine: just preview 12
[positional-arguments]
preview *args:
    uv run --locked --project backend python scripts/preview.py start "$@"

# Update the previews of all open pull requests and stop those of closed ones
preview-sync:
    uv run --locked --project backend python scripts/preview.py sync

preview-list:
    uv run --locked --project backend python scripts/preview.py list

preview-stop number:
    uv run --locked --project backend python scripts/preview.py stop {{quote(number)}}

