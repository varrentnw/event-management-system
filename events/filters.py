import django_filters

from .models import Session


class SessionFilter(django_filters.FilterSet):
    # Sessions reach their event through their track.
    event = django_filters.NumberFilter(field_name="track__event")

    class Meta:
        model = Session
        fields = ["track", "speakers"]
