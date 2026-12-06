import pytest

from events.exceptions import ALREADY_REGISTERED
from events.models import Registration

pytestmark = pytest.mark.django_db

REGISTRATIONS = "/api/v1/registrations/"


def registration_url(registration):
    return f"{REGISTRATIONS}{registration.id}/"


# Reading


def test_anonymous_users_cannot_list(api):
    response = api.get(REGISTRATIONS)

    assert response.status_code == 401


def test_users_see_only_their_own_registrations(api_as, user, other_user, event):
    mine = Registration.objects.create(attendee=user, event=event)
    Registration.objects.create(attendee=other_user, event=event)

    response = api_as(user).get(REGISTRATIONS)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["id"] == mine.id
    assert body["results"][0]["attendee"] == "alice"


def test_listing_registrations_takes_two_queries_however_many(
    api_as, user, make_event, django_assert_num_queries
):
    for name in ("A", "B", "C"):
        Registration.objects.create(attendee=user, event=make_event(name=name))

    # A COUNT, then one SELECT joined with the attendee for the usernames.
    with django_assert_num_queries(2):
        api_as(user).get(REGISTRATIONS)


def test_someone_elses_registration_is_a_404(api_as, user, other_user, event):
    theirs = Registration.objects.create(attendee=other_user, event=event)

    response = api_as(user).get(registration_url(theirs))

    assert response.status_code == 404


# Registering


def test_anonymous_users_cannot_register(api, event):
    response = api.post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 401
    assert not Registration.objects.exists()


def test_the_attendee_comes_from_the_login_not_the_body(
    api_as, user, other_user, event
):
    response = api_as(user).post(REGISTRATIONS, {"event": event.id, "attendee": "bob"})

    assert response.status_code == 201
    assert response.json()["attendee"] == "alice"
    assert Registration.objects.get(id=response.json()["id"]).attendee == user


def test_registering_twice_is_a_409(api_as, user, event):
    client = api_as(user)
    client.post(REGISTRATIONS, {"event": event.id})

    response = client.post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 409
    assert response.json()["code"] == "already_registered"
    assert response.json()["detail"] == ALREADY_REGISTERED
    assert Registration.objects.filter(attendee=user, event=event).count() == 1


def test_an_unknown_event_is_a_400(api_as, user):
    response = api_as(user).post(REGISTRATIONS, {"event": 999})

    assert response.status_code == 400
    assert set(response.json()["errors"]) == {"event"}


# Cancelling


def test_cancelling_deletes_the_registration(api_as, user, event):
    registration = Registration.objects.create(attendee=user, event=event)

    response = api_as(user).delete(registration_url(registration))

    assert response.status_code == 204
    assert not Registration.objects.filter(id=registration.id).exists()


def test_cancelling_someone_elses_registration_is_a_404(
    api_as, user, other_user, event
):
    theirs = Registration.objects.create(attendee=other_user, event=event)

    response = api_as(user).delete(registration_url(theirs))

    assert response.status_code == 404
    assert Registration.objects.filter(id=theirs.id).exists()


def test_after_cancelling_you_can_register_again(api_as, user, event):
    client = api_as(user)
    registration = Registration.objects.create(attendee=user, event=event)
    client.delete(registration_url(registration))

    response = client.post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 201


@pytest.mark.parametrize("method", ["put", "patch"])
def test_registrations_cannot_be_edited(api_as, user, event, method):
    registration = Registration.objects.create(attendee=user, event=event)
    client = api_as(user)

    response = getattr(client, method)(
        registration_url(registration), {"event": event.id}
    )

    assert response.status_code == 405


# Phase 3: the registration rules. Yours to write, test-first, before
# services.register() exists. Delete each skip mark as you go.


@pytest.mark.skip(reason="TODO(Phase 3): write test-first")
def test_registering_for_a_cancelled_event_is_a_409(api_as, user, make_event):
    """make_event(status=EventStatus.CANCELLED), then POST: 409 with a code of
    your choosing (e.g. "event_cancelled"), and no registration saved."""


@pytest.mark.skip(reason="TODO(Phase 3): write test-first")
def test_registering_once_the_event_has_started_is_a_409(api_as, user, make_event):
    """An event that started an hour ago and ends an hour from now (use
    timezone.now(), not at(), which is 30 days ahead): 409, nothing saved."""


@pytest.mark.skip(reason="TODO(Phase 3): write test-first")
def test_the_last_seat_can_be_taken_but_not_one_more(
    api_as, user, other_user, make_event
):
    """make_event(capacity=1): alice's POST is a 201, bob's is a 409 (e.g.
    code "event_full"). The boundary: exactly capacity is allowed."""


@pytest.mark.skip(reason="TODO(Phase 3): write test-first")
def test_a_duplicate_gets_the_same_answer_both_ways(api_as, user, event):
    """Once services.register() checks for duplicates itself: compare its 409
    with the handler's answer to the IntegrityError, as in the Track and
    Session both-ways tests."""