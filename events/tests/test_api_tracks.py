from types import SimpleNamespace

import pytest
from django.db import IntegrityError, transaction

from events.exceptions import TRACK_NAME_TAKEN, api_exception_handler
from events.models import Event, Session, Track
from events.serializers import TrackSerializer

pytestmark = pytest.mark.django_db

TRACKS = "/api/v1/tracks/"


def track_url(track):
    return f"{TRACKS}{track.id}/"


# Reading


def test_anyone_can_list_tracks(api, track, event):
    response = api.get(TRACKS)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["name"] == "Main"
    assert body["results"][0]["event"] == event.id


def test_tracks_can_be_filtered_by_event(api, track, make_event):
    other = make_event(name="Other")
    Track.objects.create(name="Web", event=other)

    response = api.get(TRACKS, {"event": other.id})

    assert [row["name"] for row in response.json()["results"]] == ["Web"]


def test_filtering_by_a_non_numeric_event_is_a_400(api, track):
    response = api.get(TRACKS, {"event": "abc"})

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"event"}


# Creating


def test_anonymous_users_cannot_create(api, event):
    response = api.post(TRACKS, {"name": "Web", "event": event.id})

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_track_names_are_unique_within_an_event(api_as, user, track, event):
    response = api_as(user).post(TRACKS, {"name": track.name, "event": event.id})

    assert response.status_code == 400
    assert response.json()["errors"] == {"non_field_errors": [TRACK_NAME_TAKEN]}


def test_the_same_name_is_fine_in_another_event(api_as, user, track, make_event):
    other = make_event(name="Other")

    response = api_as(user).post(TRACKS, {"name": track.name, "event": other.id})

    assert response.status_code == 201


def test_duplicate_track_name_gets_the_same_answer_both_ways(
    api_as, user, event, track
):
    # The Python check: the serializer's UniqueTogetherValidator.
    by_python = api_as(user).post(TRACKS, {"name": track.name, "event": event.id})

    serializer = TrackSerializer(
        data={"name": track.name, "event": event.id},
        context={"request": SimpleNamespace(user=user)},
    )
    assert not serializer.is_valid()
    assert serializer.errors == {"non_field_errors": [TRACK_NAME_TAKEN]}

    # The database: the same duplicate, written straight past the serializer.
    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        Track.objects.create(name=track.name, event=event)
    by_database = api_exception_handler(excinfo.value, context={})

    assert by_database.status_code == by_python.status_code == 400
    assert by_database.data == by_python.json()


# Creating: who may add a track to an event (yours to write, test-first).
# These test your validate_event(). Delete each skip mark as you go.


@pytest.mark.parametrize(
    ("who", "expected"),
    [("user", 201), ("other_user", 403), ("staff_user", 201)],
)
def test_only_the_organizer_or_staff_can_add_a_track(
    request, api_as, event, who, expected
):

    client = api_as(request.getfixturevalue(who))
    request = client.post(TRACKS, {"name": "Web", "event": event.id})

    assert request.status_code == expected

    if request.status_code == 403:
        assert not Track.objects.filter(name="Web").exists()


@pytest.mark.parametrize(("who", "expected"), [("user", 403), ("staff_user", 201)])
def test_only_staff_can_add_a_track_to_an_ownerless_event(
    request, api_as, event, who, expected
):
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.post(TRACKS, {"name": "Web", "event": event.id})

    assert response.status_code == expected
    event.refresh_from_db()

    if response.status_code == 403:
        assert not Track.objects.filter(name="Web").exists()


def test_a_track_cannot_move_to_another_event(api_as, user, track, make_event):
    other = make_event(name="Other")
    original = track.event
    response = api_as(user).patch(track_url(track), {"event": other.id})

    assert response.status_code == 400
    assert response.json()["errors"] == {
        "event": ["A track must stay within its original event."]
    }
    track.refresh_from_db()
    assert track.event == original


def test_sending_the_same_event_again_is_allowed(api_as, user, track):
    response = api_as(user).patch(
        track_url(track), {"name": "Renamed", "event": track.event.id}
    )

    assert response.status_code == 200
    track.refresh_from_db()
    assert track.name == "Renamed"


# Changing


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_name"),
    [
        ("user", 200, "Renamed"),
        ("other_user", 403, "Main"),
        ("staff_user", 200, "Renamed"),
    ],
)
def test_only_the_organizer_or_staff_can_update(
    request, api_as, track, who, expected_status, expected_name
):
    client = api_as(request.getfixturevalue(who))

    response = client.patch(track_url(track), {"name": "Renamed"})

    assert response.status_code == expected_status
    track.refresh_from_db()
    assert track.name == expected_name


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_name"),
    [("user", 403, "Main"), ("staff_user", 200, "Renamed")],
)
def test_only_staff_can_update_a_track_of_an_ownerless_event(
    request, api_as, track, event, who, expected_status, expected_name
):
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.patch(track_url(track), {"name": "Renamed"})

    assert response.status_code == expected_status
    track.refresh_from_db()
    assert track.name == expected_name


def test_renaming_to_a_taken_name_is_rejected(api_as, user, track, event):
    sibling = Track.objects.create(name="Web", event=event)

    response = api_as(user).patch(track_url(sibling), {"name": track.name})

    assert response.status_code == 400
    assert response.json()["errors"] == {"non_field_errors": [TRACK_NAME_TAKEN]}
    sibling.refresh_from_db()
    assert sibling.name == "Web"


def test_checking_who_owns_a_track_takes_one_query(
    api_as, other_user, track, django_assert_num_queries
):
    # select_related("event__organizer") joins the track, its event and the
    # organizer. Without it, refusing bob takes 3 queries.
    with django_assert_num_queries(1):
        response = api_as(other_user).patch(track_url(track), {"name": "x"})

    assert response.status_code == 403


# Deleting


def test_organizer_can_delete_a_track_and_its_sessions(
    api_as, user, track, make_session, at
):
    session = make_session(at("09:00"), at("10:00"))

    response = api_as(user).delete(track_url(track))

    assert response.status_code == 204
    assert not Track.objects.filter(id=track.id).exists()
    assert not Session.objects.filter(id=session.id).exists()
