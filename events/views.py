from rest_framework import viewsets
from .exceptions import Conflict
from .models import Venue, Speaker, Event, Track
from .permissions import IsOwnerOrStaffOrReadOnly, IsOwnerOrStaff
from .serializers import VenueSerializer, SpeakerSerializer, EventSerializer, RegistrationSerializer, TrackSerializer
from rest_framework.decorators import action
from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction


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

    @action(detail=True, permission_classes=[IsOwnerOrStaff])
    def attendees(self, request, pk=None):
        event = self.get_object()
        page = self.paginate_queryset(event.registrations.select_related("attendee"))
        serializer = RegistrationSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    def perform_create(self, serializer):
        serializer.save(organizer=self.request.user)

class TrackViewSet(viewsets.ModelViewSet):
    queryset = Track.objects.select_related("event__organizer")
    serializer_class = TrackSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "event.organizer"
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["event"]

    def perform_create(self, serializer):
        with transaction.atomic():
            serializer.save()

    def perform_update(self, serializer):
        with transaction.atomic():
            serializer.save()
