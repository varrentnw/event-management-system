import datetime as dt  # noqa: F401
from datetime import timedelta

import pytest
from django.utils import timezone

from events.exceptions import (  # noqa: F401
    CAPACITY_BELOW_REGISTRATIONS,
    EVENT_OVER_VENUE,
    SESSIONS_OUTSIDE_EVENT,
    VENUE_BELOW_EVENTS,
)
from events.models import Event, EventStatus, Registration, Venue  # noqa: F401

pytestmark = pytest.mark.django_db

VENUES = "/api/v1/venues/"


def venue_url(venue):
    return f"{VENUES}{venue.id}/"


def new_venue(**fields):
    return {"name": "Hall B", "location": "Bandung", "capacity": 120} | fields


# Reading


def test_anyone_can_list_venues(api, venue):
    response = api.get(VENUES)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["name"] == "Main Hall"
    assert body["results"][0]["created_by"] == "alice"


def test_listing_venues_takes_two_queries_however_many_there_are(
    api, venue, user, django_assert_num_queries
):
    Venue.objects.create(name="B", location="x", capacity=1, created_by=user)
    Venue.objects.create(name="C", location="x", capacity=1, created_by=user)

    # One COUNT for the page, one SELECT that joins the owners. Without
    # select_related it's 5: each venue would look up its owner separately.
    with django_assert_num_queries(2):
        api.get(VENUES)


# Creating


def test_anonymous_users_cannot_create(api):
    response = api.post(VENUES, new_venue())

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_a_real_jwt_lets_a_user_create_a_venue(api, user):
    tokens = api.post("/api/v1/auth/token/", {"username": "alice", "password": "pw"})
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens.json()['access']}")

    response = api.post(VENUES, new_venue())

    assert response.status_code == 201


def test_owner_comes_from_the_login_not_the_body(api_as, user, other_user):
    response = api_as(user).post(VENUES, new_venue(created_by="bob"))

    assert response.status_code == 201
    assert response.json()["created_by"] == "alice"
    assert Venue.objects.get(id=response.json()["id"]).created_by == user


def test_capacity_must_be_at_least_one(api_as, user):
    response = api_as(user).post(VENUES, new_venue(capacity=0))

    assert response.status_code == 400
    assert response.json()["errors"] == {
        "capacity": ["Ensure this value is greater than or equal to 1."]
    }


# Changing


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_capacity"),
    [("user", 200, 250), ("other_user", 403, 300), ("staff_user", 200, 250)],
)
def test_only_the_owner_or_staff_can_update(
    request, api_as, venue, who, expected_status, expected_capacity
):
    # request.getfixturevalue() turns a fixture's name into its value, so one
    # test can run as each user. `venue` belongs to `user` (alice).
    client = api_as(request.getfixturevalue(who))

    response = client.patch(venue_url(venue), {"capacity": 250})

    assert response.status_code == expected_status
    venue.refresh_from_db()
    assert venue.capacity == expected_capacity


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_capacity"),
    [("user", 403, 300), ("other_user", 403, 300), ("staff_user", 200, 250)],
)
def test_only_staff_can_update_an_ownerless_venue(
    request, api_as, venue, who, expected_status, expected_capacity
):
    Venue.objects.filter(id=venue.id).update(created_by=None)
    client = api_as(request.getfixturevalue(who))

    response = client.patch(venue_url(venue), {"capacity": 250})

    assert response.status_code == expected_status
    venue.refresh_from_db()
    assert venue.capacity == expected_capacity


# Deleting


def test_owner_can_delete_an_unused_venue(api_as, user, venue):
    response = api_as(user).delete(venue_url(venue))

    assert response.status_code == 204
    assert not Venue.objects.filter(id=venue.id).exists()


def test_venue_with_events_cannot_be_deleted(api_as, user, venue, event):
    response = api_as(user).delete(venue_url(venue))

    assert response.status_code == 409
    assert response.json()["code"] == "protected"
    assert Venue.objects.filter(id=venue.id).exists()


# Sevice rules (see `service.py/update_venue()`)


def test_a_venue_cannot_shrink_below_an_upcoming_events_capacity(
    api_as, user, venue, event
):
    client = api_as(user)

    at_event = client.patch(venue_url(venue), {"capacity": 100})
    below_event = client.patch(venue_url(venue), {"capacity": 99})

    assert at_event.status_code == 200
    assert below_event.status_code == 400
    assert below_event.json()["errors"] == {"capacity": [VENUE_BELOW_EVENTS]}
    venue.refresh_from_db()
    assert venue.capacity == 100


def test_past_and_cancelled_events_dont_hold_a_venue_back(
    api_as, user, venue, make_event
):
    now = timezone.now()
    make_event(start=now - timedelta(days=2), end=now - timedelta(days=1), capacity=250)
    make_event(status=EventStatus.CANCELLED, capacity=200)

    response = api_as(user).patch(venue_url(venue), {"capacity": 50})

    assert response.status_code == 200
