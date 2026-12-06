from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from events.exceptions import (
    ALREADY_REGISTERED,
    EVENT_CANCELLED,
    EVENT_FULL,
    EVENT_STARTED,
    Conflict,
    api_exception_handler,
)
from events.models import Event, EventStatus, Registration
from events.services import register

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


# Registration rules


def test_registering_for_a_cancelled_event_is_a_409(api_as, user, make_event):
    event = make_event(status=EventStatus.CANCELLED)

    response = api_as(user).post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 409
    assert response.json()["code"] == "event_cancelled"
    assert response.json()["detail"] == EVENT_CANCELLED
    assert not Registration.objects.exists()


def test_registering_once_the_event_has_started_is_a_409(api_as, user, make_event):
    now = timezone.now()
    event = make_event(start=now - timedelta(hours=1), end=now + timedelta(hours=1))

    response = api_as(user).post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 409
    assert response.json()["code"] == "event_started"
    assert response.json()["detail"] == EVENT_STARTED
    assert not Registration.objects.exists()


def test_the_last_seat_can_be_taken_but_not_one_more(
    api_as, user, other_user, make_event
):
    event = make_event(capacity=1)

    first = api_as(user).post(REGISTRATIONS, {"event": event.id})
    second = api_as(other_user).post(REGISTRATIONS, {"event": event.id})

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "event_full"
    assert second.json()["detail"] == EVENT_FULL
    assert Registration.objects.filter(event=event).count() == 1


def test_a_duplicate_gets_the_same_answer_both_ways(user, event):

    Registration.objects.create(attendee=user, event=event)

    with pytest.raises(Conflict) as excinfo:
        register(user, event)

    by_python = api_exception_handler(excinfo.value, context={})

    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        Registration.objects.create(attendee=user, event=event)
    by_database = api_exception_handler(excinfo.value, context={})

    assert by_database.status_code == by_python.status_code == 409
    assert by_database.data == by_python.data


def test_register_checks_the_locked_row_not_the_object_it_was_given(user, event):
    # Cancel the event in the database only. update() sends SQL without
    # touching the Python object, which still says "scheduled": like an event
    # the view loaded just before someone else cancelled it.
    Event.objects.filter(pk=event.pk).update(status=EventStatus.CANCELLED)
    assert event.status == EventStatus.SCHEDULED

    with pytest.raises(Conflict) as excinfo:
        register(user, event)

    assert excinfo.value.get_codes() == "event_cancelled"
    assert not Registration.objects.exists()


def test_registering_twice_for_a_full_event_says_already_registered(
    api_as, user, make_event
):
    # Both rules fail here. Alice holds the only seat, so "full" would tell her
    # there's no seat for her; "already registered" is the true answer.
    event = make_event(capacity=1)
    Registration.objects.create(attendee=user, event=event)

    response = api_as(user).post(REGISTRATIONS, {"event": event.id})

    assert response.status_code == 409
    assert response.json()["code"] == "already_registered"
    assert response.json()["detail"] == ALREADY_REGISTERED
    assert Registration.objects.filter(event=event).count() == 1
