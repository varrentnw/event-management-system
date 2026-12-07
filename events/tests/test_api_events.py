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
from events.models import (
    Event,
    EventStatus,
    Registration,
    Venue,
)

pytestmark = pytest.mark.django_db

EVENTS = "/api/v1/events/"


def event_url(event):
    return f"{EVENTS}{event.id}/"


def attendees_url(event):
    return f"{EVENTS}{event.id}/attendees/"


@pytest.fixture
def new_event(venue, at):
    """Return a function that builds a valid request body; keyword arguments
    override fields. A fixture rather than a plain function, because the body
    needs `venue` and `at`."""

    def make(**fields):
        return {
            "name": "DjangoCon",
            "description": "Three days of Django",
            "start": at("09:00").isoformat(),
            "end": at("17:00").isoformat(),
            "capacity": 50,
            "venue": venue.id,
        } | fields

    return make


# Reading


def test_anyone_can_list_events(api, event):
    response = api.get(EVENTS)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["name"] == "PyCon"
    assert body["results"][0]["organizer"] == "alice"


def test_listing_events_takes_two_queries_however_many_there_are(
    api, make_event, django_assert_num_queries
):
    make_event(name="A")
    make_event(name="B")
    make_event(name="C")

    with django_assert_num_queries(2):
        api.get(EVENTS)


# Creating


def test_anonymous_users_cannot_create(api, new_event):
    response = api.post(EVENTS, new_event())

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_organizer_comes_from_the_login_not_the_body(
    api_as, user, other_user, new_event
):
    response = api_as(user).post(EVENTS, new_event(organizer="bob"))

    assert response.status_code == 201
    assert response.json()["organizer"] == "alice"
    assert Event.objects.get(id=response.json()["id"]).organizer == user


def test_new_events_are_scheduled(api_as, user, new_event):
    response = api_as(user).post(EVENTS, new_event())

    assert response.status_code == 201
    assert response.json()["status"] == EventStatus.SCHEDULED


def test_capacity_must_be_at_least_one(api_as, user, new_event):
    response = api_as(user).post(EVENTS, new_event(capacity=0))

    assert response.status_code == 400
    assert response.json()["errors"] == {
        "capacity": ["Ensure this value is greater than or equal to 1."]
    }


def test_status_must_be_a_known_value(api_as, user, new_event):
    response = api_as(user).post(EVENTS, new_event(status="postponed"))

    assert response.status_code == 400
    assert response.json()["errors"] == {
        "status": ['"postponed" is not a valid choice.']
    }


# End after start


def test_end_must_be_after_start(api_as, user, new_event, at):
    response = api_as(user).post(EVENTS, new_event(start=at("10:00"), end=at("09:00")))

    assert response.status_code == 400
    assert response.json()["errors"] == {"end": ["An event must end after it starts."]}


def test_end_equal_to_start_is_rejected(api_as, user, new_event, at):
    response = api_as(user).post(EVENTS, new_event(start=at("09:00"), end=at("09:00")))

    assert response.status_code == 400
    assert response.json()["errors"] == {"end": ["An event must end after it starts."]}


def test_patching_only_the_end_checks_it_against_the_saved_start(
    api_as, user, event, at
):
    response = api_as(user).patch(event_url(event), {"end": at("08:00")})

    assert response.status_code == 400
    event.refresh_from_db()
    assert event.end == at("18:00")


# Changing


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_capacity"),
    [("user", 200, 80), ("other_user", 403, 100), ("staff_user", 200, 80)],
)
def test_only_the_organizer_or_staff_can_update(
    request, api_as, event, who, expected_status, expected_capacity
):
    client = api_as(request.getfixturevalue(who))

    response = client.patch(event_url(event), {"capacity": 80})

    assert response.status_code == expected_status
    event.refresh_from_db()
    assert event.capacity == expected_capacity


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_capacity"),
    [("user", 403, 100), ("staff_user", 200, 80)],
)
def test_only_staff_can_update_an_ownerless_event(
    request, api_as, event, who, expected_status, expected_capacity
):
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.patch(event_url(event), {"capacity": 80})

    assert response.status_code == expected_status
    event.refresh_from_db()
    assert event.capacity == expected_capacity


def test_organizer_can_cancel_an_event(api_as, user, event):
    response = api_as(user).patch(event_url(event), {"status": "cancelled"})

    assert response.status_code == 200
    event.refresh_from_db()
    assert event.status == EventStatus.CANCELLED


# Deleting


def test_organizer_can_delete_an_event_nobody_registered_for(api_as, user, event):
    response = api_as(user).delete(event_url(event))

    assert response.status_code == 204
    assert not Event.objects.filter(id=event.id).exists()


def test_event_with_registrations_cannot_be_deleted(api_as, user, other_user, event):
    Registration.objects.create(attendee=other_user, event=event)

    response = api_as(user).delete(event_url(event))

    assert response.status_code == 409
    assert response.json()["code"] == "protected"
    assert Event.objects.filter(id=event.id).exists()


# Attendees


def test_anonymous_users_cannot_see_attendees(api, event):
    response = api.get(attendees_url(event))

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("who", "expected"),
    [("user", 200), ("other_user", 403), ("staff_user", 200)],
)
def test_only_the_organizer_or_staff_can_see_attendees(
    request, api_as, event, who, expected
):
    client = api_as(request.getfixturevalue(who))

    response = client.get(attendees_url(event))

    assert response.status_code == expected


@pytest.mark.parametrize(("who", "expected"), [("user", 403), ("staff_user", 200)])
def test_only_staff_can_see_an_ownerless_events_attendees(
    request, api_as, event, who, expected
):
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.get(attendees_url(event))

    assert response.status_code == expected


def test_attendee_list_shows_only_this_events_registrations(
    api_as, user, other_user, staff_user, event, make_event
):
    Registration.objects.create(attendee=other_user, event=event)
    Registration.objects.create(attendee=staff_user, event=event)
    elsewhere = make_event(name="Elsewhere")
    Registration.objects.create(attendee=user, event=elsewhere)

    response = api_as(user).get(attendees_url(event))

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert [row["attendee"] for row in body["results"]] == ["bob", "sam"]


# Service rules (see `service.py/save_event()`)


def test_an_event_can_have_as_many_seats_as_its_venue_but_not_more(
    api_as, user, venue, at
):
    client = api_as(user)
    data = {
        "name": "DjangoCon",
        "description": "Talks",
        "start": at("08:00"),
        "end": at("18:00"),
        "venue": venue.id,
    }

    at_limit = client.post(EVENTS, data | {"capacity": 300}, format="json")
    over = client.post(EVENTS, data | {"capacity": 301}, format="json")

    assert at_limit.status_code == 201
    assert at_limit.json()["organizer"] == "alice"
    assert over.status_code == 400
    assert over.json()["errors"] == {"capacity": [EVENT_OVER_VENUE]}
    assert Event.objects.count() == 1


def test_raising_capacity_above_the_venue_is_a_400(api_as, user, event):
    client = api_as(user)

    at_limit = client.patch(event_url(event), {"capacity": 300})
    over = client.patch(event_url(event), {"capacity": 301})

    assert at_limit.status_code == 200
    assert over.status_code == 400
    event.refresh_from_db()
    assert event.capacity == 300


def test_moving_to_a_smaller_venue_is_a_400(api_as, user, venue, event):
    # Proves the check reads the venue the event moves to, not the one it leaves.
    small = Venue.objects.create(
        name="Room 1", location="Jakarta", capacity=99, created_by=user
    )

    response = api_as(user).patch(event_url(event), {"venue": small.id})

    assert response.status_code == 400
    assert response.json()["errors"] == {"capacity": [EVENT_OVER_VENUE]}
    event.refresh_from_db()
    assert event.venue == venue


def test_capacity_cannot_drop_below_registrations(api_as, user, other_user, event):
    Registration.objects.create(attendee=user, event=event)
    Registration.objects.create(attendee=other_user, event=event)
    client = api_as(user)

    at_count = client.patch(event_url(event), {"capacity": 2})
    below = client.patch(event_url(event), {"capacity": 1})

    assert at_count.status_code == 200
    assert below.status_code == 400
    assert below.json()["errors"] == {"capacity": [CAPACITY_BELOW_REGISTRATIONS]}
    event.refresh_from_db()
    assert event.capacity == 2


def test_new_times_must_still_contain_every_session(
    api_as, user, event, make_session, at
):
    make_session(at("09:00"), at("10:00"))
    client = api_as(user)
    url = event_url(event)

    # Shrink the event until it touches the session: allowed. Then one minute
    # further on either side: refused. Each side catches a different half of
    # the check.
    touching = client.patch(
        url, {"start": at("09:00"), "end": at("10:00")}, format="json"
    )
    late_start = client.patch(url, {"start": at("09:01")}, format="json")
    early_end = client.patch(url, {"end": at("09:59")}, format="json")

    assert touching.status_code == 200
    for refused in (late_start, early_end):
        assert refused.status_code == 400
        assert refused.json()["errors"] == {
            "non_field_errors": [SESSIONS_OUTSIDE_EVENT]
        }


def test_an_old_event_stays_editable_after_its_venue_shrinks(
    api_as, user, make_event, venue
):
    now = timezone.now()
    old = make_event(
        start=now - timedelta(days=2), end=now - timedelta(days=1), capacity=250
    )
    # update() skips the API: this is the state a venue edit is allowed to leave.
    Venue.objects.filter(pk=venue.pk).update(capacity=100)

    response = api_as(user).patch(event_url(old), {"name": "PyCon 2026"})

    assert response.status_code == 200


def test_a_cancelled_event_stays_editable_after_its_venue_shrinks(
    api_as, user, make_event, venue
):
    cancelled = make_event(status=EventStatus.CANCELLED, capacity=250)
    Venue.objects.filter(pk=venue.pk).update(capacity=100)

    response = api_as(user).patch(event_url(cancelled), {"name": "PyCon 2026"})

    assert response.status_code == 200
