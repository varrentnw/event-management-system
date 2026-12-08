from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter

from . import services
from .filters import EventFilter, SessionFilter
from .models import Event, Registration, Session, Speaker, Track, Venue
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

    def perform_update(self, serializer):
        serializer.instance = services.update_venue(
            data=serializer.validated_data, venue=serializer.instance
        )


class SpeakerViewSet(viewsets.ModelViewSet):
    queryset = Speaker.objects.select_related("created_by")
    serializer_class = SpeakerSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "created_by"

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        services.delete_speaker(instance)


class EventViewSet(viewsets.ModelViewSet):
    queryset = Event.objects.select_related("venue", "organizer")
    serializer_class = EventSerializer
    permission_classes = [IsOwnerOrStaffOrReadOnly]
    owner_field = "organizer"
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = EventFilter
    search_fields = ["name", "description"]
    ordering_fields = ["start", "name", "capacity"]

    @action(detail=True, permission_classes=[IsOwnerOrStaff])
    def attendees(self, request, pk=None):
        event = self.get_object()
        page = self.paginate_queryset(event.registrations.select_related("attendee"))
        serializer = RegistrationSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    def perform_create(self, serializer):
        serializer.instance = services.save_event(
            serializer.validated_data | {"organizer": self.request.user}
        )

    def perform_update(self, serializer):
        serializer.instance = services.save_event(
            serializer.validated_data, event=serializer.instance
        )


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

    def perform_create(self, serializer):
        serializer.instance = services.save_session(serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = services.save_session(
            serializer.validated_data, session=serializer.instance
        )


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
        serializer.instance = services.register(
            self.request.user, serializer.validated_data["event"]
        )
