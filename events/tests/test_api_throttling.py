"""Rate limits: a client over its limit gets a 429 in the problem format."""

import pytest
from rest_framework.throttling import SimpleRateThrottle

TOKEN = "/api/v1/auth/token/"
VENUES = "/api/v1/venues/"

# Every test here sends requests that read the database.
pytestmark = pytest.mark.django_db


@pytest.fixture
def rates(monkeypatch):
    """Return a function that sets small rate limits for one test.

    DRF copies DEFAULT_THROTTLE_RATES onto SimpleRateThrottle when it is first
    imported, so changing settings inside a test changes nothing. Patching the
    class attribute does, and monkeypatch puts it back after the test.
    """

    def set_rates(**overrides):
        monkeypatch.setattr(
            SimpleRateThrottle,
            "THROTTLE_RATES",
            SimpleRateThrottle.THROTTLE_RATES | overrides,
        )

    return set_rates


def test_the_login_limit_counts_every_attempt_right_or_wrong(api, user):
    wrong = [
        api.post(TOKEN, {"username": "alice", "password": "wrong"}) for _ in range(5)
    ]
    right = api.post(TOKEN, {"username": "alice", "password": "pw"})

    assert [r.status_code for r in wrong] == [401] * 5
    assert right.status_code == 429
    assert right["Content-Type"] == "application/problem+json"
    assert right.json()["code"] == "throttled"
    assert int(right["Retry-After"]) > 0


def test_anonymous_requests_are_counted_per_ip_address(api, rates):
    rates(anon="2/minute")

    codes = [api.get(VENUES).status_code for _ in range(3)]
    from_elsewhere = api.get(VENUES, REMOTE_ADDR="10.0.0.2")

    assert codes == [200, 200, 429]
    assert from_elsewhere.status_code == 200


def test_a_faked_forwarded_for_header_does_not_reset_a_count(api, user, rates):
    rates(anon="2/minute")

    reads = [
        api.get(VENUES, HTTP_X_FORWARDED_FOR=f"10.0.0.{i}").status_code
        for i in range(3)
    ]
    logins = [
        api.post(
            TOKEN,
            {"username": "alice", "password": "wrong"},
            HTTP_X_FORWARDED_FOR=f"10.0.1.{i}",
        ).status_code
        for i in range(6)
    ]

    assert reads == [200, 200, 429]
    assert logins == [401] * 5 + [429]


def test_logged_in_requests_are_counted_per_user(api_as, user, other_user, rates):
    rates(user="2/minute")

    codes = [api_as(user).get(VENUES).status_code for _ in range(3)]
    someone_else = api_as(other_user).get(VENUES)

    assert codes == [200, 200, 429]
    assert someone_else.status_code == 200
