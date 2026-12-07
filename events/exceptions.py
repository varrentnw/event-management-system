"""
One JSON shape for every API error: RFC 9457 "Problem Details".

Every error body has `status`, `title`, `detail` and `code`. A 400 also has
`errors`: the messages for each field, under `non_field_errors` for messages
about the request as a whole. Bodies are sent as `application/problem+json`.
"""

from http import HTTPStatus

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from django.views import defaults
from rest_framework import exceptions, status
from rest_framework.settings import api_settings
from rest_framework.views import exception_handler

PROBLEM_JSON = "application/problem+json"


class Conflict(exceptions.APIException):
    """409: the request is valid, but the current state of the data blocks it."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of the data."
    default_code = "conflict"


TRACK_NAME_TAKEN = "This event already has a track with this name."
SESSION_OVERLAP = "This session overlaps another session in the same track."
ALREADY_REGISTERED = "You are already registered for this event."
EVENT_CANCELLED = "This event has been cancelled."
EVENT_STARTED = "Registration closed when the event started."
EVENT_FULL = "This event is full."
EVENT_OVER_VENUE = "An event can't have more seats than its venue."
CAPACITY_BELOW_REGISTRATIONS = "More people are registered than this capacity allows."
SESSIONS_OUTSIDE_EVENT = "Some sessions fall outside these times; move them first."
VENUE_BELOW_EVENTS = "An upcoming event at this venue has more seats than this."
SESSION_OUTSIDE_EVENT_TIMES = "A session must start and end within its event's times."
SPEAKER_DOUBLE_BOOKED = "{name} is already in another session at this time."
SPEAKER_NOT_FOUND = "One of these speakers no longer exists."
SPEAKER_HAS_SESSIONS = "This speaker has sessions; remove them first."

# When two requests race, a database constraint can stop a write that our Python
# check let through. Answer as the Python check would have: same status, same
# message. An IntegrityError from a constraint missing here becomes a 500.

CONSTRAINT_ERRORS = {
    "session_no_overlap_per_track": exceptions.ValidationError(SESSION_OVERLAP),
    "track_name_unique_per_event": exceptions.ValidationError(
        TRACK_NAME_TAKEN, code="non_unique_track"
    ),
    "registration_attendees_unique_per_event": Conflict(
        ALREADY_REGISTERED, code="already_registered"
    ),
}


def api_exception_handler(exc, context):
    """DRF calls this for every exception raised inside an API view."""
    exc = _to_api_exception(exc)
    if exc is None:
        return None  # Not one we expect: Django turns it into a 500.

    response = exception_handler(exc, context)  # DRF sets the status and headers.
    response.data = _problem_body(response.status_code, exc)
    response.content_type = PROBLEM_JSON
    return response


def _to_api_exception(exc):
    """Translate Django and database exceptions into DRF ones, or return None."""
    if isinstance(exc, exceptions.APIException):
        return exc
    if isinstance(exc, Http404):
        return exceptions.NotFound(*exc.args)
    if isinstance(exc, PermissionDenied):
        return exceptions.PermissionDenied(*exc.args)
    if isinstance(exc, ProtectedError):
        return Conflict(
            "Other records depend on this one, so it can't be deleted.",
            code="protected",
        )
    if isinstance(exc, IntegrityError):
        return CONSTRAINT_ERRORS.get(_constraint_name(exc))
    return None


def _constraint_name(exc):
    """The constraint PostgreSQL reported as violated, or None."""
    diagnostics = getattr(exc.__cause__, "diag", None)
    return getattr(diagnostics, "constraint_name", None)


def _problem_body(status_code, exc):
    if isinstance(exc, exceptions.ValidationError):
        errors = exc.detail
        if not isinstance(errors, dict):
            errors = {api_settings.NON_FIELD_ERRORS_KEY: errors}
        return _problem(status_code, "Invalid input.", "invalid") | {"errors": errors}

    if isinstance(exc.detail, dict):  # simplejwt's InvalidToken carries a dict.
        return _problem(status_code, exc.detail["detail"], exc.detail["code"])
    return _problem(status_code, exc.detail, exc.get_codes())


def _problem(status_code, detail, code):
    return {
        "status": status_code,
        "title": HTTPStatus(status_code).phrase,
        "detail": str(detail),
        "code": str(code),
    }


# Errors raised outside DRF views: an unknown URL, or a crash. Django calls these
# through `handler404` and `handler500` in config/urls.py. Pages outside the API,
# such as the admin, keep Django's own HTML pages.


def not_found(request, exception):
    if not request.path.startswith("/api/"):
        return defaults.page_not_found(request, exception)
    body = _problem(404, "No API endpoint matches this URL.", "not_found")
    return JsonResponse(body, status=404, content_type=PROBLEM_JSON)


def server_error(request):
    if not request.path.startswith("/api/"):
        return defaults.server_error(request)
    body = _problem(500, "Something went wrong on the server.", "server_error")
    return JsonResponse(body, status=500, content_type=PROBLEM_JSON)
