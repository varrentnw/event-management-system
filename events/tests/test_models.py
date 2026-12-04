import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from events.models import Registration, Session, Speaker, Track, Venue

pytestmark = pytest.mark.django_db


# Sessions


def test_sessions_in_the_same_track_cannot_overlap(make_session, at):
    make_session(start=at("09:00"), end=at("10:00"))

    with pytest.raises(IntegrityError, match="session_no_overlap_per_track"):
        make_session(start=at("09:59"), end=at("10:30"))


def test_back_to_back_sessions_in_one_track_are_allowed(make_session, at, track):
    make_session(start=at("09:00"), end=at("09:30"))
    make_session(start=at("09:30"), end=at("10:00"))

    assert Session.objects.filter(track=track).count() == 2


def test_overlapping_sessions_in_different_tracks_are_allowed(make_session, at, event):
    other_track = Track.objects.create(name="Track 2", event=event)

    make_session(start=at("09:00"), end=at("10:00"))
    make_session(start=at("09:00"), end=at("10:00"), track=other_track)

    assert Session.objects.count() == 2


def test_session_ending_before_it_starts_fails_validation_on_end(track, at):
    session = Session(
        title="Backwards", track=track, start=at("10:00"), end=at("09:00")
    )

    with pytest.raises(ValidationError) as excinfo:
        session.full_clean()

    assert "end" in excinfo.value.message_dict


def test_a_session_saved_directly_cannot_end_when_it_starts(make_session, at):
    with pytest.raises(IntegrityError, match="session_end_after_start"):
        make_session(start=at("09:00"), end=at("09:00"))


# Events


def test_an_event_cannot_end_when_it_starts(make_event, at):
    with pytest.raises(IntegrityError, match="event_end_after_start"):
        make_event(start=at("09:00"), end=at("09:00"))


def test_an_event_needs_a_capacity_above_zero(make_event):
    with pytest.raises(IntegrityError, match="event_capacity_positive"):
        make_event(capacity=0)


def test_an_event_status_must_be_an_allowed_value(make_event):
    with pytest.raises(IntegrityError, match="event_status_valid"):
        make_event(status="postponed")


# Venues


def test_a_venue_needs_a_capacity_above_zero():
    with pytest.raises(IntegrityError, match="venue_capacity_positive"):
        Venue.objects.create(name="Closet", location="Jakarta", capacity=0)


# Tracks


def test_a_track_name_cannot_repeat_within_an_event(event, track):
    with pytest.raises(IntegrityError, match="track_name_unique_per_event"):
        Track.objects.create(name=track.name, event=event)


def test_a_track_name_can_repeat_across_events(make_event, track):
    other_event = make_event(name="DjangoCon")

    Track.objects.create(name=track.name, event=other_event)

    assert Track.objects.filter(name=track.name).count() == 2


# Registrations


def test_an_attendee_can_register_for_an_event_only_once(event, user):
    Registration.objects.create(attendee=user, event=event)

    with pytest.raises(IntegrityError, match="registration_attendees_unique_per_event"):
        Registration.objects.create(attendee=user, event=event)


# Deleting


def test_an_event_with_registrations_cannot_be_deleted(event, user):
    Registration.objects.create(attendee=user, event=event)

    with pytest.raises(ProtectedError):
        event.delete()


def test_a_venue_with_events_cannot_be_deleted(venue, event):
    with pytest.raises(ProtectedError):
        venue.delete()


def test_deleting_an_event_without_registrations_removes_its_tracks_and_sessions(
    event, track, make_session, at
):
    session = make_session(start=at("09:00"), end=at("10:00"))

    event.delete()

    assert not Track.objects.filter(pk=track.pk).exists()
    assert not Session.objects.filter(pk=session.pk).exists()


def test_deleting_a_user_keeps_their_records_without_an_owner(user, event, venue):
    speaker = Speaker.objects.create(name="Ada", organization="Acme", created_by=user)

    user.delete()

    event.refresh_from_db()
    venue.refresh_from_db()
    speaker.refresh_from_db()
    assert event.organizer is None
    assert venue.created_by is None
    assert speaker.created_by is None


def test_deleting_a_user_removes_their_registrations(event, django_user_model):
    attendee = django_user_model.objects.create_user(username="bob")
    Registration.objects.create(attendee=attendee, event=event)

    attendee.delete()

    assert not Registration.objects.exists()
