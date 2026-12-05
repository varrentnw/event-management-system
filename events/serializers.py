from rest_framework import serializers

from .models import Venue, Speaker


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


# TODO(Speaker): like Venue.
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

# TODO(Event): like Venue, with the owner in `organizer`. Add validate() for
# "end after start" (see the bookings side example in the guide).

# TODO(Track): `event` is writable on create. Check that the logged-in user
# organizes that event (validate_event(); see the side example). Give the
# unique-name validator a clear message.

# TODO(Session): like Track, through `track`. validate(): end after start, then
# no overlap within the track (the scratch example from the design session).

# TODO(Registration): `attendee` read-only, set by the view. Phase 3 adds the
# capacity, status and start-time rules in services.py.