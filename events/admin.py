from django.contrib import admin

from .models import Event, Registration, Session, Speaker, Track, Venue


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ["name", "location", "capacity", "created_by"]
    search_fields = ["name", "location"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(Speaker)
class SpeakerAdmin(admin.ModelAdmin):
    list_display = ["name", "organization", "created_by"]
    search_fields = ["name", "organization"]
    readonly_fields = ["created_at", "updated_at"]


class TrackInline(admin.TabularInline):
    model = Track
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["name", "status", "start", "end", "capacity", "venue", "organizer"]
    list_filter = ["status", "venue", ("organizer", admin.RelatedOnlyFieldListFilter)]
    search_fields = ["name", "description", "venue__name"]
    date_hierarchy = "start"
    readonly_fields = ["created_at", "updated_at"]
    inlines = [TrackInline]


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ["title", "start", "end", "track"]
    list_filter = ["track__event"]
    search_fields = ["title", "description", "track__name"]
    readonly_fields = ["created_at", "updated_at"]
    filter_horizontal = ["speakers"]


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ["registered_at", "attendee", "event"]
    list_filter = ["event"]
    search_fields = ["attendee__username", "attendee__email"]
    
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False