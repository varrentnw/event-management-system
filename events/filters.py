import django_filters

from .models import Event, Session


class SessionFilter(django_filters.FilterSet):
    # Sessions reach their event through their track.
    event = django_filters.NumberFilter(field_name="track__event")

    class Meta:
        model = Session
        fields = ["track", "speakers"]


class EventFilter(django_filters.FilterSet):
    # Filter events that end on or after a date
    date_from = django_filters.DateFilter(field_name="end", lookup_expr="date__gte")
    # Filter events that start on or before a date
    date_to = django_filters.DateFilter(field_name="start", lookup_expr="date__lte")

    class Meta:
        model = Event
        fields = ["status", "venue"]
