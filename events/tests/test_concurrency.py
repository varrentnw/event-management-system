"""Tests that need two database connections at once.

A normal test runs on one connection, inside a transaction that is rolled back
at the end: a lock never makes anything wait, and other connections can't see
the test's rows. These tests use transaction=True instead. Every write commits,
and pytest-django empties the tables after each test, which is slower. The
second "request" runs in a worker thread, because Django gives each thread its
own database connection.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection, transaction

from events.exceptions import Conflict
from events.models import Event, Registration
from events.services import register

pytestmark = pytest.mark.django_db(transaction=True)


def in_own_connection(fn):
    """Wrap fn so it can run in a worker thread, the way a second request would.

    The thread gets its own database connection the first time fn queries.
    Close it when fn ends, or the test database can't be dropped at the end
    of the run.
    """

    def run(*args):
        try:
            return fn(*args)
        finally:
            connection.close()  # the worker thread's connection, not the test's

    return run


def test_a_registration_waits_for_the_lock_then_finds_the_event_full(
    user, other_user, make_event
):
    event = make_event(capacity=1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Event.objects.select_for_update().get(pk=event.pk)
            Registration.objects.create(event=event, attendee=other_user)

            b = pool.submit(in_own_connection(register), user, event)
            with pytest.raises(TimeoutError):
                b.result(timeout=0.5)

        with pytest.raises(Conflict) as excinfo:
            b.result(timeout=5)

    assert excinfo.value.get_codes() == "event_full"
    assert Registration.objects.count() == 1
