import pytest
from django.db import IntegrityError, transaction

from events.exceptions import SESSION_OVERLAP, api_exception_handler
from events.models import Event, Session, Speaker, Track

pytestmark = pytest.mark.django_db

SESSIONS = "/api/v1/sessions/"


def session_url(session):
    return f"{SESSIONS}{session.id}/"


@pytest.fixture
def new_session(track, at):
    """Return a function that builds a valid request body for `track`;
    keyword arguments override fields. Times are "HH:MM" strings."""

    def make(start="09:00", end="10:00", **fields):
        return {
            "title": "New talk",
            "track": track.id,
            "start": at(start).isoformat(),
            "end": at(end).isoformat(),
        } | fields

    return make


# Every request that sends `speakers` uses format="json": the default
# (multipart, like an HTML form) can't send an empty list.


# Reading


def test_anyone_can_list_sessions(api, make_session, at, track):
    make_session(at("09:00"), at("10:00"))

    response = api.get(SESSIONS)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["title"] == "Talk"
    assert body["results"][0]["track"] == track.id


def test_listing_sessions_takes_three_queries_however_many_speakers(
    api, user, make_session, at, django_assert_num_queries
):
    speakers = [Speaker.objects.create(name=n, created_by=user) for n in "ABC"]
    for hour in ("09", "10", "11"):
        session = make_session(at(f"{hour}:00"), at(f"{hour}:30"))
        session.speakers.set(speakers)

    # A COUNT, the page of sessions, and one prefetch for all their speakers.
    with django_assert_num_queries(3):
        api.get(SESSIONS)


@pytest.mark.parametrize("by", ["event", "track"])
def test_sessions_can_be_filtered_by_event_or_track(
    api, by, make_session, make_event, at
):
    make_session(at("09:00"), at("10:00"), title="Here")
    elsewhere = Track.objects.create(name="Web", event=make_event(name="Other"))
    make_session(at("09:00"), at("10:00"), track=elsewhere, title="There")
    wanted = elsewhere.event_id if by == "event" else elsewhere.id

    response = api.get(SESSIONS, {by: wanted})

    assert [row["title"] for row in response.json()["results"]] == ["There"]


def test_sessions_can_be_filtered_by_speaker(api, user, make_session, at):
    ada = Speaker.objects.create(name="Ada", created_by=user)
    make_session(at("09:00"), at("10:00"), title="With Ada").speakers.add(ada)
    make_session(at("10:00"), at("11:00"), title="Without")

    response = api.get(SESSIONS, {"speakers": ada.id})

    assert [row["title"] for row in response.json()["results"]] == ["With Ada"]


def test_filtering_by_a_non_numeric_event_is_a_400(api):
    response = api.get(SESSIONS, {"event": "abc"})

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"event"}


# Creating


def test_anonymous_users_cannot_create(api, new_session):
    response = api.post(SESSIONS, new_session(), format="json")

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


@pytest.mark.parametrize(
    ("who", "expected"),
    [("user", 201), ("other_user", 403), ("staff_user", 201)],
)
def test_only_the_organizer_or_staff_can_add_a_session(
    request, api_as, new_session, who, expected
):
    client = api_as(request.getfixturevalue(who))

    response = client.post(SESSIONS, new_session(), format="json")

    assert response.status_code == expected
    assert Session.objects.exists() == (expected == 201)


@pytest.mark.parametrize(("who", "expected"), [("user", 403), ("staff_user", 201)])
def test_only_staff_can_add_a_session_to_an_ownerless_event(
    request, api_as, event, new_session, who, expected
):
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.post(SESSIONS, new_session(), format="json")

    assert response.status_code == expected


# Speakers


def test_a_session_can_be_created_with_speakers(api_as, user, new_session):
    ada = Speaker.objects.create(name="Ada", created_by=user)
    bea = Speaker.objects.create(name="Bea", created_by=user)

    response = api_as(user).post(
        SESSIONS, new_session(speakers=[ada.id, bea.id]), format="json"
    )

    assert response.status_code == 201
    assert sorted(response.json()["speakers"]) == sorted([ada.id, bea.id])
    session = Session.objects.get(id=response.json()["id"])
    assert set(session.speakers.all()) == {ada, bea}


def test_patching_speakers_replaces_the_whole_list(api_as, user, make_session, at):
    ada = Speaker.objects.create(name="Ada", created_by=user)
    bea = Speaker.objects.create(name="Bea", created_by=user)
    session = make_session(at("09:00"), at("10:00"))
    session.speakers.set([ada, bea])

    response = api_as(user).patch(
        session_url(session), {"speakers": [bea.id]}, format="json"
    )

    assert response.status_code == 200
    assert list(session.speakers.all()) == [bea]


def test_an_empty_list_removes_every_speaker(api_as, user, make_session, at):
    session = make_session(at("09:00"), at("10:00"))
    session.speakers.add(Speaker.objects.create(name="Ada", created_by=user))

    response = api_as(user).patch(session_url(session), {"speakers": []}, format="json")

    assert response.status_code == 200
    assert not session.speakers.exists()


def test_patching_other_fields_leaves_the_speakers_alone(
    api_as, user, make_session, at
):
    ada = Speaker.objects.create(name="Ada", created_by=user)
    session = make_session(at("09:00"), at("10:00"))
    session.speakers.add(ada)

    response = api_as(user).patch(
        session_url(session), {"title": "Renamed"}, format="json"
    )

    assert response.status_code == 200
    assert list(session.speakers.all()) == [ada]


def test_an_unknown_speaker_is_a_400(api_as, user, new_session):
    response = api_as(user).post(SESSIONS, new_session(speakers=[999]), format="json")

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"speakers"}


# End after start


@pytest.mark.parametrize(("start", "end"), [("10:00", "09:00"), ("10:00", "10:00")])
def test_a_session_must_end_after_it_starts(api_as, user, new_session, start, end):
    response = api_as(user).post(SESSIONS, new_session(start, end), format="json")

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"end"}


def test_patching_only_the_end_checks_it_against_the_saved_start(
    api_as, user, make_session, at
):
    session = make_session(at("09:00"), at("10:00"))

    response = api_as(user).patch(
        session_url(session), {"end": at("08:00").isoformat()}, format="json"
    )

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"end"}
    session.refresh_from_db()
    assert session.end == at("10:00")


# Overlaps within a track: tests validate() in the serializer


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("09:30", "10:30", 400),  # starts during it
        ("08:30", "09:30", 400),  # ends during it
        ("09:15", "09:45", 400),  # inside it
        ("08:00", "11:00", 400),  # contains it
        ("10:00", "11:00", 201),  # starts as it ends: back-to-back
        ("08:00", "09:00", 201),  # ends as it starts
    ],
)
def test_overlapping_sessions_in_a_track_are_rejected(
    api_as, user, make_session, new_session, at, start, end, expected
):
    make_session(start=at("09:00"), end=at("10:00"))
    response = api_as(user).post(
        SESSIONS, new_session(start=start, end=end), format="json"
    )

    assert response.status_code == expected

    if response.status_code == 400:
        assert response.json()["errors"] == {"non_field_errors": [SESSION_OVERLAP]}


def test_the_same_time_in_another_track_is_fine(
    api_as, user, event, make_session, new_session, at
):
    make_session(start=at("09:00"), end=at("10:00"))
    second = Track.objects.create(name="Web", event=event)

    response = api_as(user).post(SESSIONS, new_session(track=second.id))

    assert response.status_code == 201


def test_reversed_times_report_the_end_not_an_overlap(
    api_as, user, make_session, new_session, at
):
    make_session(start=at("09:00"), end=at("10:00"))

    response = api_as(user).post(
        SESSIONS, new_session(start="10:30", end="09:30"), format="json"
    )

    assert response.status_code == 400
    assert response.json()["errors"] == {"end": ["A session must end after it starts."]}


def test_editing_a_session_does_not_clash_with_itself(api_as, user, make_session, at):
    session = make_session(start=at("09:00"), end=at("10:00"))

    response = api_as(user).patch(
        session_url(session), {"title": "Renamed"}, format="json"
    )

    assert response.status_code == 200


def test_moving_a_session_into_a_clash_is_rejected(api_as, user, make_session, at):
    first = make_session(start=at("09:00"), end=at("10:00"))
    make_session(title="Second", start=at("10:00"), end=at("11:00"))

    response = api_as(user).patch(
        session_url(first), {"end": at("10:30")}, format="json"
    )

    assert response.status_code == 400
    assert response.json()["errors"] == {"non_field_errors": [SESSION_OVERLAP]}
    first.refresh_from_db()
    assert first.end == at("10:00")


def test_an_overlap_gets_the_same_answer_both_ways(
    api_as, user, make_session, new_session, at
):
    make_session(at("09:00"), at("10:00"))

    # The Python check: the overlap query in validate().
    by_python = api_as(user).post(
        SESSIONS, new_session("09:30", "10:30"), format="json"
    )

    # The database: the same overlap, written straight past the serializer.
    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        make_session(at("09:30"), at("10:30"))
    by_database = api_exception_handler(excinfo.value, context={})

    assert by_database.status_code == by_python.status_code == 400
    assert by_database.data == by_python.json()
    assert by_python.json()["errors"] == {"non_field_errors": [SESSION_OVERLAP]}


# Changing


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_title"),
    [
        ("user", 200, "Renamed"),
        ("other_user", 403, "Talk"),
        ("staff_user", 200, "Renamed"),
    ],
)
def test_only_the_organizer_or_staff_can_update(
    request, api_as, make_session, at, who, expected_status, expected_title
):
    session = make_session(at("09:00"), at("10:00"))
    client = api_as(request.getfixturevalue(who))

    response = client.patch(session_url(session), {"title": "Renamed"}, format="json")

    assert response.status_code == expected_status
    session.refresh_from_db()
    assert session.title == expected_title


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_title"),
    [("user", 403, "Talk"), ("staff_user", 200, "Renamed")],
)
def test_only_staff_can_update_a_session_of_an_ownerless_event(
    request, api_as, event, make_session, at, who, expected_status, expected_title
):
    session = make_session(at("09:00"), at("10:00"))
    Event.objects.filter(id=event.id).update(organizer=None)
    client = api_as(request.getfixturevalue(who))

    response = client.patch(session_url(session), {"title": "Renamed"}, format="json")

    assert response.status_code == expected_status
    session.refresh_from_db()
    assert session.title == expected_title


def test_a_session_cannot_move_into_someone_elses_event(
    api_as, user, other_user, make_session, make_event, at
):
    session = make_session(at("09:00"), at("10:00"))
    bobs_track = Track.objects.create(
        name="Bob's", event=make_event(name="BobCon", organizer=other_user)
    )

    response = api_as(user).patch(
        session_url(session), {"track": bobs_track.id}, format="json"
    )

    assert response.status_code == 403
    session.refresh_from_db()
    assert session.track_id != bobs_track.id


def test_checking_who_owns_a_session_takes_two_queries(
    api_as, other_user, make_session, at, django_assert_num_queries
):
    session = make_session(at("09:00"), at("10:00"))

    # The session joined with its track, event and organizer, then the speakers
    # prefetch. Without select_related, it takes 5.
    with django_assert_num_queries(2):
        response = api_as(other_user).patch(
            session_url(session), {"title": "x"}, format="json"
        )

    assert response.status_code == 403


# Deleting


def test_deleting_a_session_keeps_its_speakers(api_as, user, make_session, at):
    ada = Speaker.objects.create(name="Ada", created_by=user)
    session = make_session(at("09:00"), at("10:00"))
    session.speakers.add(ada)

    response = api_as(user).delete(session_url(session))

    assert response.status_code == 204
    assert not Session.objects.filter(id=session.id).exists()
    assert Speaker.objects.filter(id=ada.id).exists()
