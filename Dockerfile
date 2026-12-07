# The app image: Python 3.13, the locked runtime dependencies, then the code.
# compose.yaml builds it and runs it next to the database.
FROM python:3.13-slim

# uv, copied out of its official image: a single program, no pip needed.
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

# PYTHONUNBUFFERED: print() output reaches `docker compose logs` at once.
# UV_COMPILE_BYTECODE: compile the packages to .pyc once, here, not at each start.
# PATH: the virtualenv's python and gunicorn are found first.
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies before code: Docker reuses this layer until one of these three
# files changes, so editing code doesn't reinstall every package.
# --locked: install exactly uv.lock; --no-dev: no pytest or ruff in the image;
# --no-cache: keep no downloaded wheels in the image.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-cache

COPY . .

# Copy every app's static files into STATIC_ROOT, for WhiteNoise to serve.
# settings.py refuses to load without these variables, but collectstatic uses
# neither the secret key nor the database, so throwaway values are enough.
# They exist only while this one command runs.
RUN DJANGO_SECRET_KEY=collectstatic-only POSTGRES_DB=- POSTGRES_USER=- POSTGRES_PASSWORD=- \
    python manage.py collectstatic --noinput

# Run as an ordinary user, not root.
RUN useradd --system app
USER app

EXPOSE 8000

# The entrypoint migrates the database, then runs CMD in its own place.
# --bind 0.0.0.0: accept connections from outside the container, not only its own.
# --no-control-socket: gunicorn would open an admin socket in the user's home
# folder; this user has none, so every start would log a permission error.
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", "--no-control-socket"]
