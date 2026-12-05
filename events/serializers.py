from rest_framework import serializers

from .models import Venue, Speaker, Event, Registration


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

# TODO(Session): like Track, through `track`. validate(): end after start, then
# no overlap within the track (the scratch example from the design session).

# TODO(Registration): `attendee` read-only, set by the view. Phase 3 adds the
# capacity, status and start-time rules in services.py.


class RegistrationSerializer(serializers.ModelSerializer):
    attendee = serializers.SlugRelatedField(slug_field="username", read_only=True)
    class Meta:
        model = Registration
        fields = ["id", "event", "attendee", "registered_at"]
