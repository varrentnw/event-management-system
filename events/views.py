from rest_framework import viewsets

from .models import Venue
from .permissions import IsOwnerOrStaffOrReadOnly
from .serializers import VenueSerializer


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