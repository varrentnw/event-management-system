"""The request log: one key=value line per request, and never a secret."""

import logging

import pytest

from events.models import EventStatus
from events.views import VenueViewSet

LOGGER = "config.middleware"
REGISTRATIONS = "/api/v1/registrations/"
TOKEN = "/api/v1/auth/token/"
VENUES = "/api/v1/venues/"


@pytest.fixture
def request_log(caplog):
    """Return a function that gives the request log's records so far."""
    caplog.set_level(logging.INFO)

    def records():
        return [record for record in caplog.records if record.name == LOGGER]

    return records


def test_each_request_logs_one_line(api, db, request_log):
    api.get(VENUES)

    (record,) = request_log()
    assert record.levelname == "INFO"
    assert record.getMessage().startswith(
        f"method=GET path={VENUES} status=200 duration_ms="
    )
    assert record.getMessage().endswith(" user=- code=-")


def test_a_refusal_logs_its_code_as_a_warning(api_as, user, make_event, request_log):
    event = make_event(status=EventStatus.CANCELLED)

    api_as(user).post(REGISTRATIONS, {"event": event.id})

    (record,) = request_log()
    assert record.levelname == "WARNING"
    assert "status=409" in record.getMessage()
    assert record.getMessage().endswith(f" user={user.pk} code=event_cancelled")


def test_django_adds_no_line_of_its_own_for_a_refusal(api_as, user, make_event, caplog):
    caplog.set_level(logging.INFO)
    event = make_event(status=EventStatus.CANCELLED)

    api_as(user).post(REGISTRATIONS, {"event": event.id})

    assert [record.name for record in caplog.records] == [LOGGER]


def test_the_log_names_the_user_but_never_the_password_or_token(
    api, django_user_model, request_log
):
    carol = django_user_model.objects.create_user(
        username="carol", password="s3cret-Passw0rd"
    )

    token = api.post(TOKEN, {"username": "carol", "password": "s3cret-Passw0rd"})
    access = token.json()["access"]
    api.get(REGISTRATIONS, HTTP_AUTHORIZATION=f"Bearer {access}")

    login, listing = (record.getMessage() for record in request_log())
    assert "path=/api/v1/auth/token/ status=200" in login
    assert listing.endswith(f" user={carol.pk} code=-")
    for line in (login, listing):
        assert "s3cret-Passw0rd" not in line
        assert access not in line


def test_a_crash_logs_an_error_line_and_its_traceback(
    api, db, monkeypatch, caplog, request_log
):
    def crash(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(VenueViewSet, "list", crash)
    api.raise_request_exception = False  # answer with the 500, as a server would

    response = api.get(VENUES)

    assert response.status_code == 500
    (record,) = request_log()
    assert record.levelname == "ERROR"
    assert "status=500" in record.getMessage()
    (django_error,) = [r for r in caplog.records if r.name == "django.request"]
    assert django_error.exc_info[0] is RuntimeError
