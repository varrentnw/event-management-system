#!/bin/sh
# Runs each time the app container starts: bring the database schema up to
# date, then start the server. The server command is the Dockerfile's CMD,
# which Docker passes to this script as its arguments, "$@".

# Stop at the first command that fails, so a failed migration never starts the server.
set -e

python manage.py migrate --noinput

# exec: the server replaces this shell as process 1, so it receives the stop
# signal from `docker compose stop` itself and shuts down cleanly.
exec "$@"
