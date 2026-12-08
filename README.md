# Event Management API

[![CI](https://github.com/varrentnw/event-management-system/actions/workflows/ci.yml/badge.svg)](https://github.com/varrentnw/event-management-system/actions/workflows/ci.yml)

A REST API for technical conferences: venues, events, tracks, sessions, speakers and attendee registration. It's built with Django 5.2, Django REST Framework, PostgreSQL and JWT authentication, as a technical assessment.

Every business rule is checked in Python, so the client gets a clear message, and the most important ones are also enforced by the database. Writes that depend on other rows, such as taking an event's last seat or booking a speaker, run under row locks, so two requests at the same moment can't both break a rule.

## Contents

- [Quick start with Docker](#quick-start-with-docker)
- [Local development](#local-development)
- [Creating users](#creating-users)
- [API documentation](#api-documentation)
- [Business rules](#business-rules)
- [Database schema](#database-schema)
- [Testing](#testing)
- [Beyond the core requirements](#beyond-the-core-requirements)
- [Assumptions and decisions](#assumptions-and-decisions)
- [Third-party libraries](#third-party-libraries)
- [Project layout](#project-layout)
- [How AI was used](#how-ai-was-used)

## Quick start with Docker

You need Docker with Compose v2.

```bash
git clone https://github.com/varrentnw/event-management-system.git
cd event-management-system
cp .env.example .env    # then set DJANGO_SECRET_KEY and POSTGRES_PASSWORD, as the file explains
docker compose up --build
```

Compose starts three services:

| Service | Image | What it does |
| --- | --- | --- |
| `db` | `postgres:17` | The database. Its data lives in the `pgdata` volume. |
| `redis` | `redis:8` | Holds the rate-limit counts, shared by the app's workers. |
| `app` | built from `Dockerfile` | Applies migrations, then serves the API with gunicorn (3 workers) on port 8000, with DEBUG off. |

The app starts once `db` and `redis` pass their healthchecks. Then:

- open Swagger UI at http://localhost:8000/api/v1/docs/
- create the first user with `docker compose exec app python manage.py createsuperuser`
- open the admin at http://localhost:8000/admin/

`docker compose down` stops everything; the data stays until `docker compose down -v`. If port 5432 is already taken on your machine, set `POSTGRES_PORT` in `.env` to a free port: the app container still reaches the database on 5432 inside Compose's network.

## Local development

For day-to-day work, run Django on your machine with `runserver`, which reloads on every change, and only PostgreSQL in Docker. You need Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                     # .venv from uv.lock, dev tools included
cp .env.example .env                        # if you haven't yet
docker compose up -d db                     # PostgreSQL only
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver           # http://localhost:8000/api/v1/docs/
```

### Environment variables

`config/settings.py` reads these from the environment, filling gaps from `.env` (python-dotenv). It refuses to start without the four marked "required".

| Variable | Default | Meaning |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | required | Signs sessions and JWTs. `.env.example` shows how to generate one. |
| `DJANGO_DEBUG` | `False` | Debug pages and tracebacks in the browser. `.env.example` turns it on for local runs; the Docker app always runs with it off. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated host names the app answers to. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | required | Read by both the `db` container and Django, so they can't disagree. |
| `POSTGRES_HOST`, `POSTGRES_PORT` | `localhost`, `5432` | Where Django finds PostgreSQL on a local run. Compose's app service uses `db` and `5432`. |
| `REDIS_URL` | unset | Set by Compose's app service. Unset, each process keeps its own rate-limit counts in memory. |

## Creating users

There is no sign-up endpoint: accounts are created by an administrator.

- The first user: `uv run python manage.py createsuperuser` (or `docker compose exec app python manage.py createsuperuser` in Docker).
- More users: in the admin at `/admin/` (Users, then "Add user"), or in `manage.py shell` with `User.objects.create_user()`.
- Ticking "Staff status" lets a user change anyone's records through the API.

## API documentation

The full, interactive reference is Swagger UI at `/api/v1/docs/`, generated from the code by drf-spectacular; the raw OpenAPI 3 schema is at `/api/v1/schema/`. To try the endpoints that need a login, get a token as shown below, click **Authorize**, and paste the access token alone.

### Authentication

The API uses JWTs: an access token lasts 5 minutes, a refresh token 1 day.

```bash
# Log in: returns {"refresh": "...", "access": "..."}
curl -X POST -d 'username=alice&password=...' http://localhost:8000/api/v1/auth/token/

# Send the access token with each request
curl -H "Authorization: Bearer <access>" http://localhost:8000/api/v1/registrations/

# Get a new access token before the old one expires: returns {"access": "..."}
curl -X POST -d 'refresh=<refresh>' http://localhost:8000/api/v1/auth/token/refresh/
```

### Endpoints

Every route is under `/api/v1/`. Anyone can read venues, speakers, events, tracks and sessions; writing needs a token.

| Route | Who can write | Notes |
| --- | --- | --- |
| `venues/` | Any user creates; the creator or staff change and delete | A venue's capacity can't drop below that of a scheduled event there that hasn't ended. A venue with events can't be deleted (409). |
| `speakers/` | The same | A speaker who is in a session can't be deleted (409). |
| `events/` | The same; the creator becomes the `organizer` | Cancel with `PATCH {"status": "cancelled"}`. An event with registrations can't be deleted (409). Filter, search and sort: [below](#filtering-searching-and-sorting). |
| `events/{id}/attendees/` | Read only, by the organizer or staff | The event's registrations. |
| `tracks/` | The event's organizer or staff | Filter with `?event=`. A track can't move to another event. |
| `sessions/` | The event's organizer or staff | Filter with `?event=`, `?track=` and `?speakers=`. |
| `registrations/` | Any user, for themselves | `POST {"event": <id>}` registers, `DELETE` cancels. You only see your own; anyone else's is a 404. No `PUT` or `PATCH` (405). |
| `auth/token/`, `auth/token/refresh/` | Anyone | Login and refresh, above. |
| `schema/`, `docs/` | Anyone | The OpenAPI schema and Swagger UI. |

Lists are paginated, 20 per page: `?page=2`, with the body `{"count", "next", "previous", "results"}`.

### Filtering, searching and sorting

`GET /api/v1/events/` takes these query parameters, alone or together:

| Parameter | Example | Returns |
| --- | --- | --- |
| `status` | `?status=cancelled` | Events with that status: `scheduled` or `cancelled`. |
| `venue` | `?venue=3` | Events at that venue. |
| `date_from`, `date_to` | `?date_from=2027-03-01&date_to=2027-03-07` | Events on at any time in the range, both days included (UTC). Either bound works alone. |
| `search` | `?search=django` | Events whose name or description contains every word, in any case. |
| `ordering` | `?ordering=-start` | Events sorted by `start`, `name` or `capacity`; `-` means descending. The default is `start`. |

Sessions filter by `?event=`, `?track=` and `?speakers=`, and tracks by `?event=`. A filter value that can't be read, such as a malformed date or an unknown status, is a 400; an unknown sort field is ignored.

### Errors

Every API error has one JSON shape, [RFC 9457 Problem Details](https://www.rfc-editor.org/rfc/rfc9457), sent as `application/problem+json`. `code` is stable, for programs; `detail` is for people.

```json
{"status": 409, "title": "Conflict", "detail": "This event has been cancelled.", "code": "event_cancelled"}
```

A 400 adds `errors`, which maps each field to a list of messages:

```json
{"status": 400, "title": "Bad Request", "detail": "Invalid input.", "code": "invalid",
 "errors": {"capacity": ["An event can't have more seats than its venue."]}}
```

| Status | Meaning |
| --- | --- |
| 400 | The client can fix the request: an invalid field, an end before the start, an overlapping session, a double-booked speaker. |
| 401 | No token, an expired one, or a wrong login (`no_active_account`). |
| 403 | Logged in, but not the owner of the record, nor staff. |
| 404 | No such record, including someone else's registration. |
| 405 | The method isn't allowed, such as editing a registration. |
| 409 | The request is valid, but the current data blocks it: the event is full, cancelled or already started; you're already registered; other records depend on the one being deleted. |
| 429 | Over a rate limit. `Retry-After` gives the seconds to wait. |

With `DJANGO_DEBUG=True`, Django shows its own debug page for an unknown URL or a crash instead of this JSON; the Docker app runs with it off.

### Rate limits

| Who | Limit | Counted per |
| --- | --- | --- |
| Anonymous clients | 60 requests a minute | IP address |
| Logged-in users | 120 requests a minute | user |
| `POST /api/v1/auth/token/` | 5 attempts a minute, right or wrong | IP address |

The client's address is the connection's own (`NUM_PROXIES = 0`), so a faked `X-Forwarded-For` header can't reset a count.

### Versioning

The version is part of the URL: `/api/v1/`. Changes that don't break clients, such as a new field or filter, go into v1. A breaking change would get `/api/v2/`, with its own router and serializers, while v1 keeps working for existing clients.

## Business rules

| Rule | Checked by | Refusal |
| --- | --- | --- |
| An event or session ends after it starts | Serializers, and `CHECK` constraints | 400 |
| Capacities are at least 1 | Field validators, and `CHECK` constraints | 400 |
| An event has no more seats than its venue (scheduled events that haven't ended) | `save_event()` and `update_venue()`, under locks | 400 |
| An event has at least as many seats as registrations | `save_event()`, under a lock | 400 |
| An event's times contain all its sessions | `save_event()` and `save_session()`, under locks | 400 |
| Track names are unique within an event | The serializer, and a `UNIQUE` constraint | 400 |
| Sessions in one track don't overlap | The serializer, and an exclusion constraint (`btree_gist`) | 400 |
| A speaker isn't in two overlapping sessions, in any event | `save_session()`, under the speakers' locks | 400, naming each busy speaker |
| A registration needs a scheduled event that hasn't started, a user not yet registered, and a free seat, checked in that order | `register()`, under the event's lock, and a `UNIQUE` constraint | 409: `event_cancelled`, `event_started`, `already_registered`, `event_full` |
| A record others depend on can't be deleted | `PROTECT` foreign keys, and `delete_speaker()` under a lock | 409: `protected` |

The rules that compare rows in different tables live in `events/services.py`. Each service opens a transaction, locks the rows its decision depends on with `SELECT … FOR UPDATE`, checks the locked copies, and writes. Every service takes its locks in the same order (session, then event, then venue or speakers), so two requests can't each hold a lock the other waits for. A test races two registrations for the last seat.

## Database schema

```mermaid
erDiagram
    USER |o--o{ VENUE : "created_by"
    USER |o--o{ SPEAKER : "created_by"
    USER |o--o{ EVENT : "organizer"
    USER ||--o{ REGISTRATION : "attendee"
    VENUE ||--o{ EVENT : "venue"
    EVENT ||--o{ TRACK : "event"
    TRACK ||--o{ SESSION : "track"
    SESSION }o--o{ SPEAKER : "speakers"
    EVENT ||--o{ REGISTRATION : "event"

    USER {
        bigint id PK
        varchar username "unique"
        boolean is_staff "may change any record"
    }
    VENUE {
        bigint id PK
        varchar name
        varchar location
        int capacity "CHECK > 0"
        bigint created_by_id FK "SET_NULL"
    }
    SPEAKER {
        bigint id PK
        varchar name
        varchar organization
        bigint created_by_id FK "SET_NULL"
    }
    EVENT {
        bigint id PK
        varchar name
        text description
        varchar status "scheduled or cancelled"
        timestamptz start
        timestamptz end "CHECK end > start"
        int capacity "CHECK > 0"
        bigint venue_id FK "PROTECT"
        bigint organizer_id FK "SET_NULL"
    }
    TRACK {
        bigint id PK
        varchar name "UNIQUE with event_id"
        bigint event_id FK "CASCADE"
    }
    SESSION {
        bigint id PK
        varchar title
        text description
        timestamptz start
        timestamptz end "no overlap within a track"
        bigint track_id FK "CASCADE"
    }
    REGISTRATION {
        bigint id PK
        timestamptz registered_at
        bigint attendee_id FK "CASCADE"
        bigint event_id FK "PROTECT"
    }
```

- Each foreign key shows what happens when its target is deleted. `PROTECT` refuses (a 409 in the API); `SET_NULL` keeps the record without an owner, which only staff can then edit.
- Sessions and speakers are many-to-many, through Django's join table `events_session_speakers`.
- `(attendee, event)` is unique in `REGISTRATION`, so nobody registers twice.
- Every table except `USER` and `REGISTRATION` also has `created_at` and `updated_at`. Times are stored in UTC.

## Testing

The tests need PostgreSQL (the exclusion constraint is PostgreSQL-only); pytest-django creates and drops its own test database.

```bash
docker compose up -d db
uv run pytest                                      # the whole suite
uv run pytest --cov                                # with coverage; fails below 95%
uv run ruff check && uv run ruff format --check    # lint and formatting
```

- **API tests** go through DRF's test client for every endpoint: permissions, validation, status codes and the error body.
- **Boundary tests** send the last allowed value, then the first refused one, such as a capacity equal to the venue's, then one above.
- **Constraint tests** write straight to the models, to show the database refuses bad rows even when the Python checks are skipped.
- **Both-ways tests** cover rules checked in Python and by a constraint. They run the Python check on its own (the serializer or service) and compare it with the database's answer, which the error handler turns into the same response.
- **Query-count tests** show each list takes the same number of queries however many rows it returns.
- **A concurrency test** races two registrations for the last seat.
- **Rate-limit and request-log tests** cover the limits, the 429, and the log lines.

Every rule was also broken on purpose once, to check that a test fails. Branch coverage is about 98%; CI fails below 95%.

## Beyond the core requirements

| Extra | Where |
| --- | --- |
| Docker setup | `Dockerfile`, `compose.yaml`, `docker/entrypoint.sh`: gunicorn, WhiteNoise for static files, Redis, a non-root user, migrations at start. |
| API documentation | drf-spectacular: Swagger UI at `/api/v1/docs/`. |
| Test suite with coverage | pytest; about 98% branch coverage, with a 95% floor in CI. |
| Rate limiting | DRF throttles, with counts in Redis ([above](#rate-limits)). |
| CI pipeline | GitHub Actions on every pull request and push to `main`: `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest --cov` against PostgreSQL 17. No deployment step. |
| Logging | One key=value line per request on standard error, never with headers or bodies (example below). Crash tracebacks are logged with DEBUG off. |
| API versioning | `/api/v1/` ([above](#versioning)). |
| Advanced filtering and search | Events by status, venue and date range, with `?search=` and `?ordering=` ([above](#filtering-searching-and-sorting)). |
| Performance | `select_related` and `prefetch_related` on every list, pinned by the query-count tests; paginated lists. |
| Database schema documentation | [Above](#database-schema). |

```text
time=2026-12-07T09:45:00+0000 level=WARNING logger=config.middleware method=POST path=/api/v1/registrations/ status=409 duration_ms=11.6 user=1 code=event_cancelled
```

In Docker, `docker compose logs -f app` shows the log.

## Assumptions and decisions

`DECISIONS.md` records every design decision, each with its reason and its trade-off. The main ones:

- **No roles.** Any logged-in user can register, and can organize events and create venues and speakers. Staff (`is_staff`) can change anyone's records.
- **Owners come from the login.** The creator of a venue, speaker or event becomes its owner, set by the server from the logged-in user and never taken from the request body. Tracks and sessions belong to their event's organizer.
- **Speakers are not user accounts.** They don't log in; whoever creates a speaker manages it.
- **Events are cancelled, not deleted.** Cancelling blocks new registrations, and an event with registrations can't be deleted.
- **Registrations are private.** Cancelling one deletes it, and to switch events you cancel and register again. Someone else's registration answers 404, not 403, so its existence doesn't leak.
- **400 or 409.** 400 means "change what you sent"; 409 means "the data has to change first". A rule answers the same whether Python or the database catches it.
- **Moving an event never moves its sessions.** New event times that would leave a session outside are refused.
- **Only scheduled events that haven't ended count against their venue's capacity.**
- **Times are in UTC.** The API reads and writes ISO 8601 timestamps.
- **JWTs use simplejwt's defaults**: no token rotation or blacklist, so a stolen refresh token works until it expires, within a day.

Known limits, also in `DECISIONS.md`:

- Writes outside the API, in the admin or the shell, skip the Python checks; the database constraints still hold.
- A delete that cascades to a session, racing an edit that removes one of its speakers, can deadlock. PostgreSQL cancels one of the two, which gets a 500.
- A record deleted between the view loading it and the service locking it gives a 500 instead of a 404.
- Rate-limit counts are approximate under load, and everyone behind one IP address shares the anonymous and login limits.

**Left out on purpose:** the frontend, an optional bonus. The time went into the rules, the tests and the documentation, and Swagger UI already gives an interactive client.

## Third-party libraries

| Package | Version | Why |
| --- | --- | --- |
| Django | 5.2.20 | LTS, with security fixes until April 2028; the newest version every dependency supports. |
| djangorestframework | 3.18.3 | Required by the spec: serializers, viewsets, permissions. |
| djangorestframework-simplejwt | 5.5.1 | JWT authentication for DRF; the most widely used option. |
| drf-spectacular | 0.30.0 | The OpenAPI 3 schema and Swagger UI, generated from the code. |
| django-filter | 26.2 | Query-parameter filters, documented in the schema automatically. |
| psycopg[binary] | 3.3.9 | Django's recommended PostgreSQL driver. |
| python-dotenv | 1.2.4 | Fills environment variables from `.env` on a local run. |
| gunicorn | 27.0.1 | A production WSGI server with several worker processes, used in Docker. |
| whitenoise | 6.12.0 | Serves the admin's static files from the app, since gunicorn serves none. |
| redis | 8.2.0 | The client for Django's Redis cache, which holds the rate-limit counts in Docker. |
| pytest, pytest-django | 9.2.0, 4.14.0 | Plain-function tests, fixtures and `parametrize`, with Django's test database. (Development only.) |
| pytest-cov | 7.1.0 | Coverage measurement and CI's floor. (Development only.) |
| ruff | 0.17.6 | Linting and formatting in one tool. (Development only.) |

uv manages the Python version, the virtualenv and `uv.lock`; the Docker image and CI install exactly what `uv.lock` lists.

## Project layout

```text
config/                 settings, URLs, WSGI, and the request-log middleware
accounts/               the custom user model, and the login view with its stricter rate limit
events/                 the domain
  models.py             venues, speakers, events, tracks, sessions, registrations, with their constraints
  serializers.py        input validation within one record
  services.py           writes that check other rows, under row locks
  views.py              viewsets: querysets, permissions, filters
  permissions.py        owner-or-staff
  filters.py            the session and event filters
  exceptions.py         the error handler and every refusal message
  admin.py              the admin pages
  tests/                the test suite
docker/entrypoint.sh    migrate, then hand over to gunicorn
Dockerfile, compose.yaml
.github/workflows/ci.yml
DECISIONS.md            every design decision, with its reason and trade-off
```

## How AI was used


I used Claude Opus 5.5, Anthropic's AI assistant, throughout: as a tutor and as a pair programmer.
- I wrote the code that carries the business logic: serializer validation, permissions, the services in `events/services.py` and the filters. I also wrote the business-rule tests, before the code they test.
- Claude wrote the plumbing, such as settings, the error handler, Docker, CI, logging, test fixtures and a first draft of this README. I read and annotated each piece before committing it.
- Claude reviewed my code like a pull request, and checked its claims in its own copy of the project: for example, it read PostgreSQL's lock log to show the order of statements in a race, and broke each rule on purpose to confirm that a test fails.
- Claude drafted the `DECISIONS.md` entries and commit messages; I edited them.

My rule throughout working on this project: I should be able to explain not just the design of the API, but also how it's implemented in code. As someone unfamiliar with the stack required for this project, and web development in general, this is my best attempt at balancing learning a new framework, producing deliverables, and most importantly establishing ownership over the work.
