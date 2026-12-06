from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("venues", views.VenueViewSet)
# TODO: speakers, events, tracks, sessions, registrations
router.register("speakers", views.SpeakerViewSet)
router.register("events", views.EventViewSet)
router.register("tracks", views.TrackViewSet)
router.register("sessions", views.SessionViewSet)
router.register("registrations", views.RegistrationViewSet, basename="registration")
urlpatterns = router.urls
