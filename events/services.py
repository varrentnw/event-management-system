"""Writes whose rules read other rows, made under a row lock.

Each function opens a transaction, locks with select_for_update() the row that
both sides of its rule share, checks the fresh copy, and writes. Requests that
touch the same row take turns, so each check sees the previous write.
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .exceptions import (
    ALREADY_REGISTERED,
    CAPACITY_BELOW_REGISTRATIONS,
    EVENT_CANCELLED,
    EVENT_FULL,
    EVENT_OVER_VENUE,
    EVENT_STARTED,
    SESSION_OUTSIDE_EVENT_TIMES,
    SESSIONS_OUTSIDE_EVENT,
    SPEAKER_DOUBLE_BOOKED,
    SPEAKER_HAS_SESSIONS,
    SPEAKER_NOT_FOUND,
    VENUE_BELOW_EVENTS,
    Conflict,
)
from .models import Event, EventStatus, Registration, Session, Speaker, Venue


def register(user, event):
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=event.pk)

        if event.status != EventStatus.SCHEDULED:
            raise Conflict(EVENT_CANCELLED, code="event_cancelled")

        if event.start <= timezone.now():
            raise Conflict(EVENT_STARTED, code="event_started")

        if Registration.objects.filter(attendee=user, event=event).exists():
            raise Conflict(ALREADY_REGISTERED, code="already_registered")

        if event.registrations.count() >= event.capacity:
            raise Conflict(EVENT_FULL, code="event_full")

        return Registration.objects.create(attendee=user, event=event)


def save_event(data, event=None):
    with transaction.atomic():
        if event is None:
            event = Event(**data)
        else:
            event = Event.objects.select_for_update().get(pk=event.pk)
            for field, value in data.items():
                setattr(event, field, value)

        venue = Venue.objects.select_for_update().get(pk=event.venue_id)

        if (
            event.capacity > venue.capacity
            and event.end > timezone.now()
            and event.status == EventStatus.SCHEDULED
        ):
            raise ValidationError({"capacity": [EVENT_OVER_VENUE]})

        if event.pk is not None:
            if event.registrations.count() > event.capacity:
                raise ValidationError({"capacity": [CAPACITY_BELOW_REGISTRATIONS]})

            drift_sessions = Session.objects.filter(track__event=event).filter(
                Q(start__lt=event.start) | Q(end__gt=event.end)
            )

            if drift_sessions.exists():
                raise ValidationError(SESSIONS_OUTSIDE_EVENT)

        event.save()
        return event


def update_venue(venue, data):
    with transaction.atomic():
        venue = Venue.objects.select_for_update().get(pk=venue.pk)
        for field, value in data.items():
            setattr(venue, field, value)

        bigger_events = Event.objects.filter(venue=venue).filter(
            Q(
                capacity__gt=venue.capacity,
                status=EventStatus.SCHEDULED,
                end__gt=timezone.now(),
            )
        )

        if bigger_events.exists():
            raise ValidationError({"capacity": [VENUE_BELOW_EVENTS]})

        venue.save()
        return venue


def save_session(data, session=None):
    data = dict(data)
    sent = data.pop("speakers", None)

    with transaction.atomic():
        if session is None:
            session = Session(**data)
        else:
            session = Session.objects.select_for_update().get(pk=session.pk)
            for field, value in data.items():
                setattr(session, field, value)

        event = Event.objects.select_for_update().get(pk=session.track.event_id)

        if sent is not None:
            ids = {speaker.pk for speaker in sent}
        elif session.pk is not None:
            ids = set(session.speakers.values_list("pk", flat=True))
        else:
            ids = set()
        speakers = list(
            Speaker.objects.select_for_update().filter(pk__in=ids).order_by("pk")
        )

        if len(speakers) != len(ids):
            raise ValidationError({"speakers": [SPEAKER_NOT_FOUND]})

        # Rules

        # Within event times
        if session.start < event.start or session.end > event.end:
            raise ValidationError(SESSION_OUTSIDE_EVENT_TIMES)
        # Overlapping session for speakers
        clashes = Session.objects.filter(start__lt=session.end, end__gt=session.start)
        if session.pk is not None:
            clashes = clashes.exclude(pk=session.pk)

        clashing_speakers = Speaker.objects.filter(
            pk__in=ids, sessions__in=clashes
        ).distinct()
        if clashing_speakers:
            messages = [
                SPEAKER_DOUBLE_BOOKED.format(name=s.name) for s in clashing_speakers
            ]
            raise ValidationError({"speakers": messages})
        session.save()
        if sent is not None:
            session.speakers.set(speakers)
        return session


def delete_speaker(speaker):
    with transaction.atomic():
        speaker = Speaker.objects.select_for_update().get(pk=speaker.pk)

        if speaker.sessions.exists():
            raise Conflict(SPEAKER_HAS_SESSIONS, code="protected")

        speaker.delete()
