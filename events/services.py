"""Writes whose rules read other rows, made under a row lock.

Each function opens a transaction, locks with select_for_update() the row that
both sides of its rule share, checks the fresh copy, and writes. Requests that
touch the same row take turns, so each check sees the previous write.
"""

from django.db import transaction
from django.utils import timezone

from .exceptions import (
    ALREADY_REGISTERED,
    EVENT_CANCELLED,
    EVENT_FULL,
    EVENT_STARTED,
    Conflict,
)
from .models import Event, EventStatus, Registration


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
