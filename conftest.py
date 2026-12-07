import datetime as dt

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import Event, Session, Speaker, Track, Venue


@pytest.fixture
def at():
    """Return a function that turns "09:30" into a datetime 30 days from now.

    All times in a test fall on the same future day, so they read like a
    schedule and stay in the future however long the suite lives.
    """
    day = (timezone.now() + dt.timedelta(days=30)).date()

    def make(hhmm):
        hour, minute = map(int, hhmm.split(":"))
        return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=dt.UTC)

    return make


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(username="alice", password="pw")


@pytest.fixture
def venue(user):
    return Venue.objects.create(
        name="Main Hall", location="Jakarta", capacity=300, created_by=user
    )


@pytest.fixture
def speaker(user):
    return Speaker.objects.create(
        name="John Doe", organization="Company LLC", created_by=user
    )


@pytest.fixture
def make_event(venue, user, at):
    """Return a function that creates a valid event; keyword arguments override fields."""

    def make(**fields):
        defaults = {
            "name": "PyCon",
            "description": "Talks and workshops",
            "start": at("08:00"),
            "end": at("18:00"),
            "capacity": 100,
            "venue": venue,
            "organizer": user,
        }
        return Event.objects.create(**(defaults | fields))

    return make


@pytest.fixture
def event(make_event):
    return make_event()


@pytest.fixture
def track(event):
    return Track.objects.create(name="Main", event=event)


@pytest.fixture
def make_session(track):
    """Return a function that creates a session, in `track` unless told otherwise."""

    def make(start, end, track=track, title="Talk"):
        return Session.objects.create(title=title, track=track, start=start, end=end)

    return make


@pytest.fixture
def api():
    """An API client with nobody logged in."""
    return APIClient()


@pytest.fixture
def other_user(django_user_model):
    return django_user_model.objects.create_user(username="bob", password="pw")


@pytest.fixture
def staff_user(django_user_model):
    return django_user_model.objects.create_user(
        username="sam", password="pw", is_staff=True
    )


@pytest.fixture
def api_as():
    """Return a function that gives an API client logged in as `user`.

    force_authenticate() skips the token step, so tests that use it are about
    permissions; test_api_auth.py and the venue tests cover real tokens.
    """

    def make(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return make


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """Hash test passwords with a fast hasher. Real hashers are slow on purpose."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """Start every test with no requests counted against the rate limits.

    DRF counts requests in Django's cache. The tests share one process, and so
    one in-memory cache: without this, earlier tests' requests would count.
    """
    cache.clear()
