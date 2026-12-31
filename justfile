# The pinned version of RegelRecht, for the build and for compose.
set dotenv-path := "regelhet/versie.env"

export GRIP_DB_PORT := env("GRIP_DB_PORT", "54332")
export GRIP_BACKEND_PORT := env("GRIP_BACKEND_PORT", "8610")
export GRIP_FRONTEND_PORT := env("GRIP_FRONTEND_PORT", "5610")
export GRIP_REGELHET_PORT := env("GRIP_REGELHET_PORT", "8611")
export GRIP_REGELHET_TEST_PORT := env("GRIP_REGELHET_TEST_PORT", "8612")
export GRIP_REGELHET_TEST_URL := "http://127.0.0.1:" + GRIP_REGELHET_TEST_PORT
# Whose administration the example is (GDR 0034). Another instance has its own.
export GRIP_INSTANCE_ID := env("GRIP_INSTANCE_ID", "moza")
export GRIP_INSTANCE_NAME := env("GRIP_INSTANCE_NAME", "MOZa")
export GRIP_GRANTER_ID := env("GRIP_GRANTER_ID", "bzk")
export GRIP_GRANTER_NAME := env("GRIP_GRANTER_NAME", "BZK")
# The tests export from the test RegelHet and import into this one. Each has a database of its own in one PostgreSQL.
export GRIP_REGELHET_IMPORT_TEST_PORT := env("GRIP_REGELHET_IMPORT_TEST_PORT", "8614")
export GRIP_REGELHET_IMPORT_TEST_URL := "http://127.0.0.1:" + GRIP_REGELHET_IMPORT_TEST_PORT
export GRIP_TEST_DB_PORT := env("GRIP_TEST_DB_PORT", "54334")
export GRIP_REGELHET_TEST_DATABASE_URL := "postgresql://grip:grip-dev@127.0.0.1:" + GRIP_TEST_DB_PORT + "/grip"
export GRIP_REGELHET_IMPORT_TEST_DATABASE_URL := "postgresql://grip:grip-dev@127.0.0.1:" + GRIP_TEST_DB_PORT + "/postgres"
export GRIP_REGELHET_URL := env("GRIP_REGELHET_URL", "http://127.0.0.1:" + GRIP_REGELHET_PORT)
development_database := "127.0.0.1:" + GRIP_DB_PORT + "/grip"
export GRIP_DATABASE_URL := env("GRIP_DATABASE_URL", "postgresql://grip:grip-dev@" + development_database)
# An account that only reads what an export holds (GDR 0030). Its known password is for the development database only.
export GRIP_EXPORT_DATABASE_URL := env("GRIP_EXPORT_DATABASE_URL", if GRIP_DATABASE_URL == "postgresql://grip:grip-dev@" + development_database { "postgresql://grip_export:grip-export-dev@" + development_database } else { "" })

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

# Start database, RegelHet, server and screens
start: install regelhet serve

[parallel]
[private]
serve: backend frontend

[private]
database:
    podman compose up --detach --wait database

# Bring the tables up to date
migrate: (alembic "upgrade" "head")

# Look at or change the version of the tables: just alembic downgrade -1
alembic +args: database
    cd backend && uv run --locked alembic {{args}}

# Build the pinned RegelHet server. The first time takes about ten minutes.
regelhet-image:
    podman build --tag "localhost/grip-regelhet:$REGELRECHT_COMMIT" --build-arg REGELRECHT_COMMIT regelhet

# Check that RegelHet can run our regulations
regelhet-check: regelhet-image
    podman run --rm --network none --volume ./regelhet:/regelhet:ro \
        --env GRIP_INSTANCE_ID --env GRIP_INSTANCE_NAME --env GRIP_GRANTER_ID --env GRIP_GRANTER_NAME \
        --entrypoint /bin/sh "localhost/grip-regelhet:$REGELRECHT_COMMIT" /regelhet/start.sh check

# Recreated on every start, because RegelHet reads the regulations when it starts.
[private]
regelhet: regelhet-image database
    podman compose up --detach --wait --force-recreate regelhet

[private]
regelhet-test: regelhet-check
    podman compose up --detach --wait --force-recreate database-test regelhet-test regelhet-import-test

# An example instance, so it brings the tables up to date itself. Over http, so without a secure cookie.
# Open screens keep a stream, which never ends by itself. Without a limit the server waits for them when it stops.
# Grip refuses a message over a WebSocket of more than 1 MB. Without a limit uvicorn takes in 16 MB before that.
[private]
backend:
    cd backend && GRIP_EXAMPLE_INSTANCE=true GRIP_SECURE_COOKIE=false uv run --locked uvicorn grip.app:create_app --factory --reload --reload-dir src --port "$GRIP_BACKEND_PORT" --timeout-graceful-shutdown 1 --ws-max-size 2097152

[private]
frontend:
    cd frontend && npm run dev

# Fill a running example instance with invented data, by default the one of just start
[positional-arguments]
voorbeeld *args:
    uv run --locked --project backend python scripts/example_data.py "$@"

# Check that the planning in a local file adds up to the budget: just laad-begroting <path>
[no-exit-message]
laad-begroting path:
    @podman image exists "localhost/grip-regelhet:$REGELRECHT_COMMIT" || just regelhet-image
    @uv run --quiet --locked --project backend python scripts/load_budget.py {{quote(join(invocation_directory(), path))}}

# Make the account of an export, or give it what it lacks: just export-account [--nieuw-wachtwoord]
[no-exit-message]
[positional-arguments]
export-account *args: database
    @uv run --quiet --locked --project backend python scripts/export_import.py account "$@"

# Write everything of this instance to a new directory outside the repository: just export <path>
[no-exit-message]
export path: export-account
    @uv run --quiet --locked --project backend python scripts/export_import.py export {{quote(join(invocation_directory(), path))}}

# Load an export into an empty instance, before its server starts: just import <path> <control number>
[no-exit-message]
[positional-arguments]
import path *args: regelhet
    @shift; uv run --quiet --locked --project backend python scripts/export_import.py import {{quote(join(invocation_directory(), path))}} "$@"

# Stop the development database and RegelHet, the data stays
stop:
    podman compose --profile test down

# Run every check of a commit over the whole repository
check:
    uv run --locked --project backend pre-commit run --all-files

# Check the types of server and screens
types:
    cd backend && uv run --locked ty check src tests ../scripts
    cd frontend && npm run types

# Run all tests
test: database regelhet-test test-backend test-frontend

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

