import pytest
from django.db import IntegrityError, transaction

from events.exceptions import api_exception_handler, server_error

pytestmark = pytest.mark.django_db

PROBLEM_JSON = "application/problem+json"


def test_unknown_api_url_returns_problem_json(api):
    response = api.get("/api/v1/no-such-thing/")

    assert response.status_code == 404
    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "status": 404,
        "title": "Not Found",
        "detail": "No API endpoint matches this URL.",
        "code": "not_found",
    }


def test_unknown_url_outside_the_api_keeps_django_html(client):
    response = client.get("/no-such-page/")

    assert response.status_code == 404
    assert response["Content-Type"].startswith("text/html")


def test_failed_login_returns_problem_json(api, user):
    response = api.post(
        "/api/v1/auth/token/", {"username": "alice", "password": "wrong"}
    )

    assert response["Content-Type"] == PROBLEM_JSON
    assert response.json() == {
        "status": 401,
        "title": "Unauthorized",
        "detail": "No active account found with the given credentials",
        "code": "no_active_account",
    }


def test_invalid_token_returns_problem_json(api):
    # simplejwt's InvalidToken carries a dict, not a string, as its detail.
    response = api.post("/api/v1/auth/token/refresh/", {"refresh": "not-a-token"})

    assert response.status_code == 401
    assert response.json() == {
        "status": 401,
        "title": "Unauthorized",
        "detail": "Token is invalid",
        "code": "token_not_valid",
    }


def test_validation_errors_are_listed_per_field(api):
    response = api.post("/api/v1/auth/token/", {})

    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "invalid"
    assert set(body["errors"]) == {"username", "password"}


def test_known_constraint_answers_like_the_python_check(make_session, at):
    make_session(at("09:00"), at("10:00"))
    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        make_session(at("09:30"), at("10:30"))

    response = api_exception_handler(excinfo.value, context={})

    assert response.status_code == 400
    assert response.data["errors"] == {
        "non_field_errors": ["This session overlaps another session in the same track."]
    }


def test_unknown_constraint_is_left_to_become_a_500(make_session, at):
    # session_end_after_start isn't in CONSTRAINT_ERRORS: reaching it means a
    # Python check is missing, which is a bug.
    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        make_session(at("10:00"), at("09:00"))

    assert api_exception_handler(excinfo.value, context={}) is None


def test_server_error_returns_problem_json_for_api_urls(rf):
    response = server_error(rf.get("/api/v1/venues/"))

    assert response.status_code == 500
    assert response["Content-Type"] == PROBLEM_JSON
