from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.validators import UniqueTogetherValidator

from .exceptions import SESSION_OVERLAP, TRACK_NAME_TAKEN
from .models import Event, Registration, Session, Speaker, Track, Venue


class VenueSerializer(serializers.ModelSerializer):
    # Shown as a username; read-only, because the view sets it from the
    # logged-in user and never from the request body.
    created_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Venue
        fields = [
            "id",
            "name",
            "location",
            "capacity",
            "created_by",
            "created_at",
            "updated_at",
        ]


class SpeakerSerializer(serializers.ModelSerializer):
    created_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Speaker
        fields = [
            "id",
            "name",
            "organization",
            "created_by",
            "created_at",
            "updated_at",
        ]


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Event
        fields = [
            "id",
            "name",
            "description",
            "status",
            "start",
            "end",
            "venue",
            "capacity",
            "organizer",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        if end <= start:
            raise serializers.ValidationError(
                {"end": "An event must end after it starts."}
            )
        return attrs


# TODO(Track): `event` is writable on create. Check that the logged-in user
# organizes that event (validate_event(); see the side example). Give the
# unique-name validator a clear message.
class TrackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Track
        fields = ["id", "name", "event", "created_at", "updated_at"]
        validators = [
            UniqueTogetherValidator(
                queryset=Track.objects.all(),
                fields=["name", "event"],
                message=TRACK_NAME_TAKEN,
            )
        ]

    def validate_event(self, event):
        user = self.context["request"].user
        if event.organizer != user and not user.is_staff:
            raise PermissionDenied("You don't manage this event.")

        if self.instance is not None and event != self.instance.event:
            raise serializers.ValidationError(
                "A track must stay within its original event."
            )
        return event


class SessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Session
        fields = [
            "id",
            "title",
            "description",
            "start",
            "end",
            "track",
            "speakers",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        start = attrs.get("start", getattr(self.instance, "start", None))
        end = attrs.get("end", getattr(self.instance, "end", None))
        track = attrs.get("track", getattr(self.instance, "track", None))
        if end <= start:
            raise serializers.ValidationError(
                {"end": "A session must end after it starts."}
            )
        clashes = Session.objects.filter(track=track, start__lt=end, end__gt=start)
        if self.instance is not None:
            clashes = clashes.exclude(pk=self.instance.pk)
        if clashes.exists():
            raise serializers.ValidationError(SESSION_OVERLAP, code="overlap")
        return attrs

    def validate_track(self, track):
        user = self.context["request"].user
        if track.event.organizer != user and not user.is_staff:
            raise PermissionDenied("You don't manage this event.")
        return track


class RegistrationSerializer(serializers.ModelSerializer):
    attendee = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Registration
        fields = ["id", "event", "attendee", "registered_at"]
