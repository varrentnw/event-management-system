from rest_framework import viewsets
from .exceptions import Conflict
from .models import Venue, Speaker, Event
from .permissions import IsOwnerOrStaffOrReadOnly
from .serializers import VenueSerializer, SpeakerSerializer, EventSerializer


class VenueViewSet(viewsets.ModelViewSet):
    """/api/v1/venues/ and /api/v1/venues/{id}/: list, create, retrieve,
    update, partial update and delete."""

    # select_related joins the owner into the same query, so listing 20 venues
    # takes one query instead of 21 (one per owner's username).
    queryset = Venue.objects.select_related("created_by")
    serializer_class = VenueSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "created_by"

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    # TODO(Phase 3): perform_update() calls a services.py function that locks
    # the venue and refuses a capacity below any of its events' capacities.


# TODO: SpeakerViewSet, EventViewSet (+ the attendees action), TrackViewSet,
# SessionViewSet, RegistrationViewSet.

class SpeakerViewSet(viewsets.ModelViewSet):
    queryset = Speaker.objects.select_related("created_by")
    serializer_class = SpeakerSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "created_by"

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.sessions.exists():
            raise Conflict(
                "This speaker has sessions; remove them first.", code="protected"
            )
        instance.delete()

    # TODO(Phase 3): perform_update()

class EventViewSet(viewsets.ModelViewSet):
    queryset = Event.objects.select_related("venue", "organizer")
    serializer_class = EventSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "organizer"

    # TODO(Phase 3): perform_update()