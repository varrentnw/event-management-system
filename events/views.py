from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, permissions, mixins
from rest_framework.decorators import action

from .exceptions import Conflict
from .filters import SessionFilter
from .models import Event, Session, Speaker, Track, Venue, Registration
from .permissions import IsOwnerOrStaff, IsOwnerOrStaffOrReadOnly
from .serializers import (
    EventSerializer,
    RegistrationSerializer,
    SessionSerializer,
    SpeakerSerializer,
    TrackSerializer,
    VenueSerializer,
)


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


class SessionViewSet(viewsets.ModelViewSet):
    queryset = Session.objects.select_related(
        "track__event__organizer"
    ).prefetch_related("speakers")
    serializer_class = SessionSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "track.event.organizer"
    filter_backends = [DjangoFilterBackend]
    filterset_class = SessionFilter

class RegistrationViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """/api/v1/registrations/: the logged-in user's own registrations.

    POST registers for an event, DELETE cancels. There is no update, so PUT
    and PATCH are a 405.
    """

    serializer_class = RegistrationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # drf-spectacular calls this while building the schema, with no
        # logged-in user, so return an empty queryset of the right model.
        if getattr(self, "swagger_fake_view", False):
            return Registration.objects.none()
        # Only the logged-in user's own registrations, so anyone else's is a
        # 404, for reading and for cancelling.
        return Registration.objects.filter(attendee=self.request.user).select_related(
            "attendee"
        )

    def perform_create(self, serializer):
        # TODO(Phase 3): call services.register(), which locks the event and
        # checks its status, start time and capacity.
        with transaction.atomic():
            serializer.save(attendee=self.request.user)