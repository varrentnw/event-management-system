from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    DateTimeRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class TsTzRange(models.Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class TimeStampedModel(models.Model):
    """Abstract base: adds creation and last-update times to a model."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Venue(TimeStampedModel):
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=255)
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_venues",
    )

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gt=0),
                name="venue_capacity_positive",
            ),
        ]

    def __str__(self):
        return self.name


class Speaker(TimeStampedModel):
    name = models.CharField(max_length=200)
    organization = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_speakers",
    )

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class EventStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    CANCELLED = "cancelled", "Cancelled"


class Event(TimeStampedModel):
    name = models.CharField(max_length=200)
    description = models.TextField(max_length=500)
    status = models.CharField(
        max_length=10, choices=EventStatus, default=EventStatus.SCHEDULED
    )
    start = models.DateTimeField()
    end = models.DateTimeField()
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name="events")
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="organized_events",
    )

    class Meta:
        ordering = ["start", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(capacity__gt=0),
                name="event_capacity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F("start")),
                name="event_end_after_start",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=EventStatus.values),
                name="event_status_valid",
            ),
        ]

    def __str__(self):
        return self.name


class Track(TimeStampedModel):
    name = models.CharField(max_length=200)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="tracks")

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "event"],
                name="track_name_unique_per_event",
            )
        ]

    def __str__(self):
        return self.name


class Session(TimeStampedModel):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=500)
    start = models.DateTimeField()
    end = models.DateTimeField()
    track = models.ForeignKey(Track, on_delete=models.CASCADE, related_name="sessions")
    speakers = models.ManyToManyField(Speaker, related_name="sessions", blank=True)

    class Meta:
        ordering = ["start", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F("start")),
                name="session_end_after_start",
            ),
            ExclusionConstraint(
                name="session_no_overlap_per_track",
                expressions=[
                    ("track", RangeOperators.EQUAL),
                    (
                        TsTzRange("start", "end", RangeBoundary()),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        if self.start is not None and self.end is not None and self.end <= self.start:
            raise ValidationError({"end": "A session must end after it starts."})


class Registration(models.Model):
    registered_at = models.DateTimeField(auto_now_add=True)
    attendee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="registrations"
    )
    event = models.ForeignKey(
        Event, on_delete=models.PROTECT, related_name="registrations"
    )

    class Meta:
        ordering = ["registered_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["attendee", "event"],
                name="registration_attendees_unique_per_event",
            )
        ]

    def __str__(self):
        return f"{self.attendee} → {self.event}"
