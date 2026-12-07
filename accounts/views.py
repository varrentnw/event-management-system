from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView


class LoginView(TokenObtainPairView):
    """POST /api/v1/auth/token/: simplejwt's login, with a stricter rate limit.

    The "login" rate in settings.py counts attempts per IP address, right or
    wrong, which slows down password guessing. It replaces the anon and user
    limits for this view.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
