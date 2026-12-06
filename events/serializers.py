from rest_framework import serializers

from .models import Venue, Speaker, Event, Registration, Track, Session
from rest_framework.validators import UniqueTogetherValidator
from rest_framework.exceptions import PermissionDenied

from .exceptions import TRACK_NAME_TAKEN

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


class TrackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Track
        fields = [
            "id",
            "name",
            "event",
            "created_at",
            "updated_at"
        ]
        validators = [
            UniqueTogetherValidator(
                queryset=Track.objects.all(),
                fields=["name", "event"],
                message=TRACK_NAME_TAKEN
            )
        ]


    def validate_event(self, event):
        user = self.context["request"].user
        if event.organizer != user and not user.is_staff:
            raise PermissionDenied("You don't manage this event.")

        if self.instance is not None and event != self.instance.event:
            raise serializers.ValidationError("A track must stay within its original event.")
        return event


# TODO(Session): like Track, through `track`. validate(): end after start, then
# no overlap within the track (the scratch example from the design session).

class RegistrationSerializer(serializers.ModelSerializer):
    attendee = serializers.SlugRelatedField(slug_field="username", read_only=True)
    class Meta:
        model = Registration
        fields = ["id", "event", "attendee", "registered_at"]
