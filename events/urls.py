from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("venues", views.VenueViewSet)
# TODO: speakers, events, tracks, sessions, registrations
router.register("speakers", views.SpeakerViewSet)

urlpatterns = router.urls