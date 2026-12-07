"""One log line per request: who asked for what, the answer, and how long it took."""

import logging
import time

logger = logging.getLogger(__name__)


class RequestLogMiddleware:
    """Log each request once its response is ready, as key=value pairs.

    The line holds the method, the path (without the query string), the status,
    the time taken, the user's id and, for an API error, its code. It never
    holds headers or bodies: they carry passwords and tokens.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        response = self.get_response(request)
        duration_ms = (time.perf_counter() - start) * 1000

        # DRF checks the JWT inside the view, then copies the user onto this
        # request, so the user is known only now, after the view has run.
        user = getattr(request, "user", None)
        user_id = user.pk if user is not None and user.is_authenticated else "-"

        # An API error's body has a code (event_full, throttled, ...). DRF
        # responses keep the body they were built from as `.data`.
        code = "-"
        data = getattr(response, "data", None)
        if response.status_code >= 400 and isinstance(data, dict):
            code = data.get("code", "-")

        if response.status_code >= 500:
            level = logging.ERROR
        elif response.status_code >= 400:
            level = logging.WARNING
        else:
            level = logging.INFO

        logger.log(
            level,
            "method=%s path=%s status=%s duration_ms=%.1f user=%s code=%s",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
            user_id,
            code,
        )
        return response
