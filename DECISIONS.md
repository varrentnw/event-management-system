# Decisions

Each entry says what was decided, why, and what it costs.

## Django 5.2 LTS on Python 3.13

**Decision:** Pin Django to 5.2.x and Python to 3.13.

**Why:** 6.1 is newer, but simplejwt only declares support up to Django 5.2 and Python 3.13, and drf-spectacular up to 6.0. 5.2 is the newest version every dependency supports, with security fixes until April 2028.

**Trade-off:** We miss 6.x features (background tasks, built-in CSP), none of which we need.

## Custom user model from the first migration

**Decision:** `accounts.User` subclasses `AbstractUser`, adds no fields, and was set as `AUTH_USER_MODEL` before the first `migrate`.

**Why:** The first migration creates the user table, and every foreign key to a user (`Event.organizer`, `Venue.created_by`, `Speaker.created_by`, `Registration.attendee`) points at it. Swapping in a custom user model after that means rewriting those tables and the migration history by hand, which is why Django's documentation recommends a custom user model for every new project. An empty subclass costs nothing now and lets us add fields later with an ordinary migration.

**Trade-off:** Almost none. Code must refer to the user model as `settings.AUTH_USER_MODEL` in model fields and as `get_user_model()` elsewhere, never by importing `django.contrib.auth.models.User`.

## One `events` app for the domain models

**Decision:** Venue, Event, Track, Session, Speaker and Registration live in one `events` app; the user model stays in `accounts`. The abstract `TimeStampedModel` sits at the top of `events/models.py`.

**Why:** An app is worth splitting off when it makes sense, or could be reused, without the others. These models all point at each other: a registration means nothing without its event, and a session nothing without its track. Separate apps would only add imports and migration dependencies between them. `TimeStampedModel` is abstract, so it has no table: if another app ever needs it, moving it costs no migration.

**Trade-off:** `events/models.py` will be long. If it gets hard to read, it can become a package (`events/models/`) without touching the database.

## Event → Track → Session

**Decision:** Event → Track → Session is a chain of one-to-many links, with plenaries as their own track.

**Why:** A session reaches its event only through its track, so which event a session belongs to is stored in one place.

**Trade-off:** A session can't belong to two tracks. Because plenaries are their own track, the API doesn't stop other tracks from scheduling sessions at the same time as a plenary.

## Speakers ↔ sessions are many-to-many

**Decision:** Speakers and sessions have a many-to-many relationship (`Session.speakers`).

**Why:** A talk can have several speakers, and a speaker can give several talks.

**Trade-off:** "A speaker can't be double-booked" can't be a plain constraint on any one table: who speaks lives in the join table, and when lives in Session. It is checked in Python instead (see "Speaker double-booking is checked in Python, under a lock").

## Speakers are not user accounts

**Decision:** Speakers are not user accounts: they don't log in.

**Why:** Most speakers never log in, so organizers enter them.

**Trade-off:**

- Two unlinked records. Say Alice speaks at PyCon and also registers for DjangoCon. She has a User row, because she logged in to register, and a Speaker row, because an organizer typed her in. Nothing in the database says they're the same person. Change her name in one and the other stays the same. Start from her account and ask "what is Alice speaking at?", and there's no answer.
- A speaker can't edit their own details (name, organization). Only whoever created the Speaker record, or staff, can.

## Venue is a table

**Decision:** Venue is its own table.

**Why:** One source of truth for venue details, and it lets us check an event's capacity against its venue's capacity.

**Trade-off:** Events don't keep their own copy of venue details, so editing a venue also changes what its past events show.

## `on_delete` choices

**Decision:**

| Foreign key | `on_delete` |
|---|---|
| `Registration.event`, `Event.venue` | `PROTECT` |
| `Track.event`, `Session.track`, `Registration.attendee` | `CASCADE` |
| `Event.organizer`, `Venue.created_by`, `Speaker.created_by` | `SET_NULL` (so these fields are nullable) |

**Why:** Each choice answers "when the row this points to is deleted, what happens to this row?"

- `PROTECT` where a delete would destroy something people rely on. An event with registrations must be cancelled instead (see "Cancel events instead of deleting them"); a venue in use must lose its events first. The API turns Django's `ProtectedError` into 409 Conflict.
- `CASCADE` where the row means nothing without its parent. Tracks and sessions belong to their event, so deleting an event, which `PROTECT` only allows before anyone registers, takes them with it. A registration is its attendee's own data, and deleting the account frees the seat.
- `SET_NULL` where the record should outlive its owner's account (next entry).

**Trade-off:** `PROTECT` means a delete can fail, so every delete endpoint must handle that. And Django carries out `on_delete` itself, in Python, when you delete through the ORM; the foreign key in the database only refuses dangling references, so a raw SQL `DELETE` fails instead of cascading.

## Staff can reassign records whose owner was deleted

**Decision:** `Event.organizer`, `Venue.created_by` and `Speaker.created_by` are nullable and use `SET_NULL`. When an owner deletes their account, their records stay, without an owner. Only staff can edit an ownerless record, and staff can give it a new owner. "Staff do this in the admin: the API never takes an owner from the request body."

**Why:** Keep existing records: attendees registered for an event shouldn't lose it because its organizer deleted their account.

**Trade-off:** A record may no longer show who created it, and the permission code must handle an owner of `None`.

## Cancel events instead of deleting them

**Decision:** Events have a status (`scheduled` / `cancelled`). A cancelled event rejects new registrations. An event can be deleted only while nobody is registered for it: `Registration.event` uses `PROTECT`, so deleting an event with registrations raises `ProtectedError`, which the API returns as 409 Conflict.

**Why:** Every registered attendee is affected, so rather than orphaning their registrations' link to the event or cascading the delete into them, I decided it's best to keep the records.

**Trade-off:**

- Every registration path must check the event's status.
- An event with registrations can never be removed.
- List endpoints must decide whether to show cancelled events.

## Cancelling a registration deletes it

**Decision:** The Registration table holds only active registrations, including those for past events. Cancelling deletes the row.

**Why:** It keeps "no duplicate registrations" a plain unique constraint on the (`attendee`, `event`) pair. If cancelled rows stayed, the constraint would have to apply to active rows only.

**Trade-off:** No record of cancellations.

## No roles

**Decision:** The user has no role field. Any logged-in user can register for events, organize events, and create venues and speakers. The only account flag the API checks is Django's `is_staff` (next entry).

**Why:** Organizers can attend events, and an attendee may also organize an event, so "organizer" and "attendee" aren't properties of a user but relationships to an event (`Event.organizer`, `Registration.attendee`).

**Trade-off:** Anyone can create an event, and there is no approval step.

## Creator-or-staff permissions

**Decision:**

- Anyone, including anonymous users, can read.
- Any logged-in user can register for events, and can create events, venues and speakers. The creator becomes the owner (`organizer` or `created_by`), set by the server from the logged-in user, never taken from the request body.
- Only the owner or staff can edit or delete a record. Tracks and sessions have no owner of their own; they belong to their event's organizer.
- Only an event's organizer, or staff, can see its attendee list.

**Why:** Ownership is a relationship to one record, so one object-level check, "is this user the owner, or staff?", covers every model. Staff means `is_staff`, the flag DRF's `IsAdminUser` checks. `is_superuser` is a different flag, which grants every permission in Django's own permission system; the API doesn't use it.

**Trade-off:**

- Editing rights are all-or-nothing: an organizer can't share an event with a co-organizer.
- Ownerless records can only be edited by staff. The check must compare users (`obj.organizer == request.user`), not ids: an anonymous user's id is `None` too, so an ownerless record would match it.

## Rule-checking: Python for messages, the database for guarantees

**Decision:** Important rules are checked in Python for clear error messages and enforced in the database as the guarantee:

- CHECK constraints for rules within one row: an event ends after it starts, has a capacity above 0, and has a status from the allowed values (`choices` alone isn't enforced by the database); a session ends after it starts; a venue has a capacity above 0.
- Unique constraints: a track name once per event; one registration per (attendee, event).
- An exclusion constraint so no two sessions in the same track overlap. Ranges are half-open, `[start, end)`, so back-to-back sessions don't clash.
- Registration capacity is checked while holding a lock on the event row (`select_for_update()` inside `transaction.atomic()`), so concurrent registrations count one at a time.

**Why:** A Python check gives a clear error message, but it runs only where our code calls it, and two requests can both pass it before either saves. A database constraint makes sure no invalid data can be written, whoever writes it and however requests race.

**Trade-off:** Each such rule is written twice, in Python and in the database, and the two must agree. A constraint violation that gets past the Python check (because two requests raced) still has to become a clean 400 or 409 response, not a 500.

## Cross-table rules are checked in Python, under a lock

**Decision:** Rules that compare rows in different tables are checked in Python, with no database constraint:

- An event's capacity can't exceed its venue's. It can be broken from either side: raising the event's capacity, or lowering the venue's.
- An event's capacity can't drop below its number of registrations. It can be broken from either side: registering, or lowering the capacity.
- A session must fall within its event's start and end. It can be broken from either side: moving the session, or moving the event.
- Registration is open only for `scheduled` events, and only before the event starts.

Every write path on either side of a rule runs its check inside `transaction.atomic()`, after locking with `select_for_update()` the one row both sides share: the venue for the first rule, the event for the rest.

**Why:** A CHECK constraint sees only the row being written. The shortcut, a CHECK that calls a function which reads the other table, is allowed by PostgreSQL but not supported: it re-runs only when its own row changes, so it guards one side of the rule. The real options cost more than they buy here:

- Triggers on both tables: SQL code on each side of every rule, in hand-written migrations, and a trigger that reads another table still races unless it takes a lock.
- Copying the other table's value onto the row (e.g. the venue's capacity onto each event), kept in sync by a multi-column foreign key with `ON UPDATE CASCADE`, so the rule becomes a one-row CHECK. That stores a fact twice, and Django can't declare such a foreign key.

The lock closes the race for one line per write path: whichever request comes second waits for the first to commit, then checks fresh data.

**Trade-off:** Writes that bypass our Python code (the shell, `QuerySet.update()`) bypass these rules. Each rule's check lives in two places, e.g. in both the event's and the venue's validation, and every path that writes either side must take the lock: one that forgets can race.

## Speaker double-booking is checked in Python, under a lock

**Decision:** Every session write, in `save_session()`, checks that none of the session's final speakers is in another session that overlaps its final times, in any event. The final speakers are the ones the request sends, or the session's current ones if it sends none; an empty list removes them all. A clash is a 400 under `speakers`, with one message per busy speaker, naming them. The check runs on the locked copies, after the locks described in "Session writes lock the session, then its event, then its speakers". There is no database constraint.

**Why:** The rule spans two tables: who speaks lives in the join table, and when lives in Session. A database version exists: copy each session's start and end onto its join-table rows, kept in sync by a multi-column foreign key with `ON UPDATE CASCADE`, then put an exclusion constraint on (speaker, time range). But it needs an explicit through model, hand-written SQL and custom write code in the serializer, for a rare case whose harm is a visible clash an organizer can fix, not lost data. The locks close the race:

- Locking the speakers makes two requests that book the same speaker take turns, so the second one checks after the first has committed. In a test with two connections and no speaker lock, the second booking still waited, at its `COMMIT`, for the new join row's foreign-key check on the speaker's row. But it had already checked, so the speaker ended up in both sessions.
- Locking the session first makes adding a speaker and moving the session take turns. Otherwise the request moving the session locks only its current speakers, the request adding Bob checks him against the old times, and both pass.
- Locking in a fixed order stops two requests from each holding a row the other is waiting for, forever (a deadlock).

Naming the busy speakers costs one query: the clashing sessions are a subquery of the query that finds the speakers.

**Trade-off:** Writes that bypass our Python code skip the check, and every path that adds speakers or moves a session must take the locks, in that order.

## Session times are checked in `clean()`, before the constraints

**Decision:** `Session.clean()` raises a `ValidationError` on the `end` field when a session doesn't end after it starts.

**Why:** Before saving, Django's forms check every constraint in Python. The no-overlap constraint is checked with a query that builds a time range from the submitted start and end, and when the end comes first, PostgreSQL refuses to build the range: a `DataError`, which the admin showed as a 500. Django runs `clean()` before the constraint checks and skips every constraint that uses a field that already has an error, so the overlap query never runs on reversed times. The database's CHECK still rejects such a row when something saves without validating.

**Trade-off:** DRF serializers don't call `clean()`, so the API must call it or repeat the check. Any other code that builds a range from user input, such as the overlap check in Python, must check the order first too.

## The admin: tracks inline, sessions on their own page, registrations view-only

**Decision:**

- Tracks are edited inline on their event's page and have no admin page of their own.
- Sessions have their own page, with a two-box widget for choosing speakers.
- Registrations can be viewed and deleted in the admin, but not added or edited.

**Why:**

- A track is a name within an event, so it belongs on the event's page.
- In an inline, Django checks each new row against saved rows only. Unique constraints get an extra check across the new rows; exclusion constraints don't, so two overlapping sessions added in one save would reach the database and fail as a 500 instead of a form error.
- The capacity, status and start-time checks for registrations live in the API, which the admin doesn't run. Adding registrations in the admin would let staff overbook an event.

**Trade-off:** Staff editing events and sessions in the admin still skip the cross-table checks (capacity against the venue, sessions within their event's dates) unless those checks move into the models' `clean()`. Only trusted staff can reach the admin, so this is a documented gap.

## pytest and pytest-django for tests

**Decision:** Tests run with pytest and pytest-django rather than Django's built-in test runner. Shared fixtures live in `conftest.py`, including factory fixtures (`make_event`, `make_session`) and `at()`, which turns "09:30" into a time on a day 30 days ahead. Constraint tests use values exactly at each rule's line: a capacity of 0, an end equal to the start, a session starting the minute another ends. Tests hash passwords with Django's MD5 hasher, through an autouse fixture in conftest.py. The real hasher takes about 0.13 s per password on purpose, which made the suite take 4.3 s instead of 0.7 s; test passwords are throwaway, and the real settings are untouched.

**Why:** pytest tests are plain functions with plain `assert`s. Fixtures build test data on demand and build on each other (a session needs a track, which needs an event, which needs a venue), `parametrize` runs one test over many inputs, and `pytest.raises(..., match=...)` checks *which* constraint failed. pytest-django gives each test database access inside a transaction that's rolled back afterwards, and ready-made fixtures such as `admin_client`; version 4.14 supports Django 5.2 and Python 3.13. Values at the line are the only ones that tell the right rule from a near miss: a capacity of -1 is already rejected by `PositiveIntegerField`'s own `>= 0` check, so only 0 proves our constraint exists, and only an end equal to the start tells `>` from `>=`.

**Trade-off:** Two more development dependencies, and the tests need PostgreSQL running: the exclusion constraint and `btree_gist` are PostgreSQL-only, and the test database must be built from the migrations, since `--nomigrations` would skip the extension.

## API validation lives in the serializers

**Decision:** Each serializer checks its model's rules within one row in `validate()`: an event or session ends after it starts, and a session doesn't overlap another in its track. Field rules come from the model automatically: `ModelSerializer` turns `max_length`, `MinValueValidator(1)` and `choices` into field checks, and the track-name `UniqueConstraint` into a `UniqueTogetherValidator`.

**Why:** DRF doesn't call the model's `full_clean()`, so a plain `ModelSerializer` sent CHECK and EXCLUDE violations straight to the database, which answered with a 500. Calling `full_clean()` from every serializer would reuse the model's rules, but needs generic code (copying the instance, skipping many-to-many fields, renaming Django's `__all__` error key) and a list of fields to skip, such as `attendee`, which the view sets only after validation. DRF itself has validated explicitly in serializers, rather than through `full_clean()`, since version 3.0.

**Trade-off:** "End after start" is written three times: in `clean()` for the admin, in `validate()` for the API, and as a CHECK constraint, which is the guarantee. The overlap check in `validate()` can lose a race; the exclusion constraint then rejects the write (see "Status codes").

## Status codes: 400 for input the client can fix, 409 for blocked state

**Decision:**

- 400 when the client can fix the request by changing what it sent: invalid fields, an end before the start, overlapping sessions, a track name already taken, a double-booked speaker, an event capacity above its venue's or below its registrations, a session outside its event's times.
- 409 when the request is valid but the current data blocks it: the event is full, cancelled or already started; the user is already registered; other records depend on the one being deleted.
- A rule gives the same status and message whichever layer catches it, the Python check or the database.

**Why:** A client can act on the difference: 400 means "change your input", 409 means "the situation has to change first". Tying the status to the rule rather than the layer means a race, where the database catches what the Python check let through, looks the same as an ordinary clash. psycopg reports the name of the violated constraint, so the exception handler can answer with the Python check's error.

**Trade-off:** Every unique or exclusion constraint that a race can reach needs an entry in the handler's `CONSTRAINT_ERRORS` table. Each message is one constant in `events/exceptions.py`, used by both the Python check and the table, and one test per constraint compares the two answers whole: status and body. That test also runs the Python check on its own (the serializer, or the service), because over HTTP the handler makes the database's answer identical on purpose: with the Python check deleted, an HTTP-only test stays green. An IntegrityError from any other constraint is left as a 500 on purpose: it means a Python check is missing.

## Errors follow RFC 9457 Problem Details

**Decision:** Every error under `/api/`, including unknown URLs and server errors, has one JSON shape, sent as `application/problem+json`: `status`, `title`, `detail` and `code`, plus `errors` (messages per field) on a 400. A custom exception handler builds it and also turns `ProtectedError` and known `IntegrityError`s into 409s and 400s. The API renders JSON only.

**Why:** DRF's default has three body shapes (`{"detail": ...}`, `{"<field>": [...]}`, `{"non_field_errors": [...]}`), and Django answers unknown URLs and crashes with HTML pages, so a client would have to guess. RFC 9457 is the published standard for HTTP error bodies, so the field names aren't our invention. JSON only, because DRF's browsable API can't send a JWT; Swagger UI is the interactive interface.

**Trade-off:** About 100 lines of handler code that DRF's default doesn't need, and the schema doesn't describe the error shape until we document it. The admin keeps Django's HTML error pages.

## Writes that need a lock live in `events/services.py`

**Decision:** Every write that must check another table under a lock goes through a plain function in `events/services.py`, such as `register(user, event)`. It opens `transaction.atomic()`, locks with `select_for_update()`, checks the locked copies, and saves, all inside that one transaction: the commit releases the locks, so a save after it is no longer protected. Views call these functions from `perform_create()` and `perform_update()` and put the returned object on `serializer.instance`, so the response shows it. The functions raise DRF exceptions (`ValidationError`, `Conflict`).

**Why:** Rules that share a lock sit side by side: the event-capacity rule is reached both by editing an event and by registering. The business-rule tests can call the functions directly, without HTTP. `atomic()` also contains an `IntegrityError`: without it, the error left the surrounding transaction unusable, and the next query in the test failed with `TransactionManagementError`.

**Trade-off:** One more layer. Raising DRF exceptions ties the functions to DRF: a Django form, such as the admin's, treats only Django's `ValidationError` as a validation message and crashes on DRF's. Only the API calls these functions; if another caller appears, they would raise our own exceptions, and the exception handler would translate them. Outside a serializer, nothing reshapes a `ValidationError`: a service must put each message in a list (`{"capacity": [MESSAGE]}`), or the 400's `errors` would hold a bare string where serializer errors hold lists. A record deleted after the view loaded it and before the service locks it makes the locking `get()` raise `DoesNotExist`, a 500; `get_object_or_404()` around the locking query would answer 404 instead.

## Flat URLs under `/api/v1/`

**Decision:** Each resource has its own route under `/api/v1/`: venues, speakers, events, tracks, sessions and registrations. Related records are found with query parameters rather than nested URLs: tracks by ?event=, and sessions by ?event=, ?track= and ?speakers=, using django-filter. Sessions reach their event through their track, so a small FilterSet names that filter event, to match tracks: filters ignore query parameters they don't know, so a mismatched name would silently return every session. `GET /registrations/` lists the logged-in user's own registrations, and `GET /events/{id}/attendees/` lists an event's attendees for its organizer or staff. Lists are paginated, 20 per page (`?page=2`). The JWT endpoints are `/api/v1/auth/token/` and `/api/v1/auth/token/refresh/`; the schema and Swagger UI are at `/api/v1/schema/` and `/api/v1/docs/`.

**Why:** DRF's router builds flat routes with no extra library; nested routes need `drf-nested-routers` or hand-written paths. Versioning by URL prefix is the simplest strategy a client can see: a breaking change would get `/api/v2/` with its own router and serializers, while `/api/v1/` keeps working.

**Trade-off:** DRF checks object permissions only on a record it loads, never on create. So creating a track or session needs an explicit check in the serializer that the user organizes the event named in the request body, which answers 403, like any other permission refusal. Nested URLs would need the same check, with the event taken from the URL instead.

## JWT authentication with simplejwt's defaults

**Decision:** The API authenticates only with JWTs (`Authorization: Bearer <access token>`), using djangorestframework-simplejwt with its default settings: access tokens last 5 minutes, refresh tokens 1 day, with no rotation and no blacklist.

**Why:** The spec asks for JWT. A short-lived access token limits what a leaked one can do, and the refresh endpoint issues a new one without the password.

**Trade-off:** There is no server-side logout: a refresh token stays valid until it expires, so a stolen one works for up to a day. Rotating refresh tokens and turning on simplejwt's blacklist app would close that, at the cost of a database table and a lookup on every refresh.

## A speaker who is in a session can't be deleted

**Decision:** Deleting a speaker who is in at least one session returns 409 Conflict with `code="protected"`. Remove the speaker from those sessions first. `delete_speaker()` locks the speaker's row, then checks and deletes. Session writes lock the same row before adding the speaker, so the two take turns:

- If the delete goes first, the session write then finds the speaker gone: its locking query returns one row fewer than the ids sent, and it answers 400 under `speakers` (`SPEAKER_NOT_FOUND`), the same status and field as the serializer's answer for an unknown id.
- If the session write goes first, the delete then sees the session and answers 409.

**Why:** Django creates the speaker–session join table itself, and its rows always cascade: deleting a speaker first deletes their join rows, silently removing them from every session, including sessions in events the speaker's creator doesn't organize. This follows the rule behind `PROTECT`: a delete mustn't destroy something other people rely on. Without the lock, the check loses to a session write that commits between the check and the delete: in a test with two connections, the delete answered 204 and the session silently lost its speaker. Without the row count, the session write would drop the deleted speaker silently (a 200) or fail at `COMMIT` on the join table's foreign key (a 500).

**Trade-off:** Deletes outside the API skip the check.

## Tracks stay in their event; sessions can change track

**Decision:** A track can't move to another event: a `PATCH` that sends a different `event` is a 400. A session can move to another track, but only to one in an event the user organizes; otherwise it's a 403. Adding a track or session to an event the user doesn't organize is also a 403, like editing someone else's. Staff can do all of these.

**Why:** A track is a name within one event. Moving it would carry all its sessions into another event at once, past every rule that ties a session to its event. Moving a session to another track, like changing rooms, is ordinary rescheduling, and the overlap check runs again on the new track. The organizer check sits in the serializer (`validate_event()`, `validate_track()`) because DRF checks object permissions only on a record it loads, never on create.

**Trade-off:** To move a track to another event, delete it and create it again there, which also deletes its sessions.

## Someone else's registration is a 404, and registrations can't be edited

**Decision:** `/api/v1/registrations/` shows only the logged-in user's own registrations. Reading or cancelling anyone else's returns 404, not 403. Registrations have no update: `PUT` and `PATCH` are a 405. To switch events, cancel and register again.

**Why:** A 403 would confirm that the registration exists; a 404 reveals nothing about other people's plans. Filtering in `get_queryset()` is also the only way to keep other people's registrations out of the list, because permission classes check only a record that's loaded, never a list. A registration holds nothing editable but its event, and changing that is a new registration in all but name, so it goes through the one path that checks every registration rule.

**Trade-off:** Staff can't see or cancel other people's registrations through the API; they use the admin, which can view and delete them. Organizers see who registered through the event's attendee list.

## Registration checks run in a fixed order

**Decision:** `register()` checks, in this order: the event is scheduled (`event_cancelled`), it hasn't started (`event_started`), the user isn't registered yet (`already_registered`), and a seat is left (`event_full`). Each refusal is a 409 with its own code and message.

**Why:** A request gets one answer, so the order sets the priority. The event's state comes first: nothing else matters once an event is cancelled or has started. The duplicate check comes before the capacity check: an attendee who holds the last seat and registers again would otherwise be told the event is full, as if they had no seat. A test pins that order. Separate codes let a client show the right message.

**Trade-off:** A client learns only the first reason. Registration closes at the start itself (`start <= now` counts as started), and no test checks that exact moment: the clock moves between creating the event and registering, so it would need a frozen clock.

## Event writes lock the event, then its venue

**Decision:** `save_event()` locks the event first, then the venue the event ends up at: the new venue if the request moves it, otherwise its current venue as read under the event's lock. The venue it leaves isn't locked. Creating an event locks only its venue. Every service keeps this order: no path locks a venue and then an event.

**Why:** Locking the venue first would mean taking its id from the copy of the event loaded before any lock. If another request moves the event in between, the capacity check runs against the wrong venue. In a test, a read made before the lock still showed the old venue while the locked read showed the new one. The venue an event leaves can't break its rule by losing an event. A fixed order means two requests never each hold a row the other is waiting for (a deadlock). Creating an event was a path the first plan missed: a new event can exceed its venue's capacity as easily as an edited one.

**Trade-off:** Two locks for every event write. Every new write path must follow the order; `save_session()` fits it as session → event → speakers (next entry).

## Session writes lock the session, then its event, then its speakers

**Decision:** `save_session()` locks the session (when updating it), then the event of the track the session ends up in, then its final speakers in id order. The event and speakers the session leaves aren't locked. Then it checks, on the locked copies, that the session lies within its event's times and that no speaker is double-booked.

**Why:**

- The event comes from the session's track, read under the session's lock, as `save_event()` reads the venue under the event's lock. A track never moves to another event, so a track named in the request gives its event reliably.
- The event lock makes session writes take turns with `save_event()`, because "a session lies within its event" can be broken from either side. In a test with two connections, an event was narrowed to end at 17:00 while a session moved to 17:00–17:30. With the lock, the session write waited, then got a 400; without it, both succeeded.
- Leaving an event or a speaker can't break a rule, so those rows aren't locked.
- The speakers are locked with `order_by("pk")`, because Speaker's default ordering is by name, and a name can change.
- Across all services the order is session → event → venue, and session → event → speakers. No path takes two of these locks in the opposite order.

**Trade-off:**

- Three kinds of lock per session write, and session writes in one event wait for each other even when they touch different sessions.
- Django's delete doesn't follow the order. Deleting a session (or its track or event) removes its join rows first and then the session, while `save_session()` locks the session and then rewrites its join rows. A delete racing an edit that removes a speaker from the same session can deadlock. In a test with two connections, PostgreSQL detected it within a second and cancelled the delete (a 500); nothing was lost. A fix would make every delete path that reaches sessions lock them first.
- The track-overlap check stays in the serializer, without a lock of its own: the exclusion constraint catches a racing write, and the handler answers with the same 400.

## Only scheduled events that haven't ended count against their venue

**Decision:** The rule "an event can't have more seats than its venue" applies only to scheduled events whose end is still in the future, both in `update_venue()` and in `save_event()`. The other event rules apply to every event: its capacity can't drop below its registrations, and its times must contain all its sessions.

**Why:** A past or cancelled event no longer uses the venue. Counting it would stop a renovated venue from ever shrinking below its largest past attendance, because an event's capacity can't drop below its registrations. The same filter in `save_event()` keeps old and cancelled events editable after their venue shrinks; without it, even renaming one fails.

**Trade-off:** The rule no longer holds for every row: an old or cancelled event can show more seats than its venue now has. Setting a cancelled event back to scheduled runs the check again.

## Changing an event's times never moves its sessions

**Decision:** If an event's new start or end would leave any of its sessions outside, `save_event()` refuses with a 400. Sessions aren't shifted automatically. A session that touches the new start or end counts as inside.

**Why:** Shifting sessions would mean checking every shifted session's speakers for double-booking again, across events. A refusal is predictable, and the organizer decides where each session goes.

**Trade-off:** Moving a whole event takes three requests: widen its times, move the sessions, then narrow it.

## One concurrency test, with a fixed interleaving

**Decision:** `events/tests/test_concurrency.py` has one test, which uses `transaction=True` so that every write commits. The test plays the first request: it locks the event and takes the last seat, while `register()` runs in a worker thread with its own database connection. The thread must still be waiting after half a second, then fail with `event_full` once the test commits.

**Why:** An ordinary test runs on one connection, inside a transaction that's rolled back, so a lock never makes anything wait. With `select_for_update()` or `atomic()` removed from `register()`, every ordinary test still passed. Two threads released together caught a missing lock in only 38 of 60 runs, because the window is tiny; the fixed interleaving fails every time. Without the lock, the second registration still waited, at its `COMMIT`: Django creates foreign keys as `DEFERRABLE INITIALLY DEFERRED`, so PostgreSQL checks the new row's link to the event at commit, and that check waits for the event's lock. But it had already counted the seats, so it overbooked. Waiting isn't enough: the lock has to come before the count.

**Trade-off:** `transaction=True` empties every table after the test, and the test waits half a second on purpose. The thread pool must be the outer block: the other way round, the test waits for the thread while the thread waits for the test's lock, a deadlock inside Python that PostgreSQL can't see. Only `register()` has such a test; the other services use the same pattern without one. Their locks were checked the same way in experiments kept out of the suite.

## The app runs in Docker under gunicorn, with WhiteNoise for static files

**Decision:** `compose.yaml` runs an `app` service next to `db`, built from the `Dockerfile`: Python 3.13 slim, the locked runtime dependencies installed by uv (no pytest or ruff), the code and the collected static files, run as a non-root user. gunicorn serves the app with three worker processes, and WhiteNoise serves the static files from inside the app.

**Why:** One command, `docker compose up --build`, starts the API and its database with the same versions on every machine. Django's docs call `runserver` development-only; gunicorn is a production server with several worker processes. gunicorn serves no files: in the scratch copy the admin's `base.css` was a 404 until WhiteNoise served it. Swagger UI loads its files from a CDN, so it worked either way.

**Trade-off:** The image holds a copy of the code, so a change needs `docker compose up --build`; there's no auto-reload. Day to day, `uv run python manage.py runserver` against `docker compose up -d db` stays the faster loop. `collectstatic` runs during the build, where settings.py refuses to load without its secrets, so the build passes throwaway values to that one command.

## Migrations run when the app container starts

**Decision:** The entrypoint script runs `migrate`, then hands the process over to gunicorn with `exec`. The app container starts only once the database passes its healthcheck.

**Why:** A fresh clone needs no manual step. `set -e` stops the script at a failed migration, so the server never runs against an old schema: with the database down, the script exited with status 1 and gunicorn never started. `exec` makes gunicorn the container's process 1, and process 1 receives only the signals it has a handler for. In a test, a shell as process 1 ignored SIGTERM (Docker sends SIGKILL 10 seconds later), while an `exec`ed server shut down in 0.1 seconds.

**Trade-off:** Several app containers starting together would each try to migrate. With more than one, migrations should run once, as their own step, before the new containers start.

## CI runs lint, the format check and the tests on every pull request

**Decision:** A GitHub Actions workflow runs on every pull request and every push to `main`: `uv sync --locked`, `ruff check`, `ruff format --check`, then `pytest --cov` against a PostgreSQL 17 service container. Its token can only read the repository.

**Why:** The checks I run before a review now run on every change, on a clean machine, against the PostgreSQL version Docker uses. `--locked` fails when `uv.lock` doesn't match `pyproject.toml` instead of quietly updating it, so CI tests what was committed. `--check` fails on unformatted files instead of rewriting them: run on the code before commit `ef774f0`, it failed on the file that commit reformatted.

**Trade-off:** CI proves the code on Linux, Python 3.13 and PostgreSQL 17 only. The workflow and the Docker files both name PostgreSQL 17 and must be updated together.

## Coverage is measured in CI, with a floor of 95%

**Decision:** pytest-cov measures branch coverage of `accounts`, `config` and `events`, leaving out the tests, the migrations and the ASGI/WSGI entry files. `pytest --cov` fails below 95%. Coverage was 97.8% when the floor was set.

**Why:** Coverage shows code that no test runs, and the floor stops a change from adding untested code unnoticed. Branch coverage also counts each way out of an `if`, which line coverage misses. The floor sits a little below the measured figure, so a small refactor doesn't fail CI.

**Trade-off:** Coverage proves a line ran, not that a test checked what it did. The break tables are the stronger evidence for the rules; coverage is the safety net for the rest.

## Rate limits per IP address and per user, stricter for login

**Decision:** DRF's throttles allow anonymous clients 60 requests a minute per IP address, and logged-in users 120 a minute each. The token endpoint has its own "login" limit: 5 attempts a minute per IP address, right or wrong. Over a limit, the answer is a 429 in the problem format, with a `Retry-After` header. `NUM_PROXIES = 0` makes DRF identify a client by the connection's address and ignore `X-Forwarded-For`.

**Why:** A limit stops one client from flooding the API, and the login limit slows password guessing to 5 tries a minute per address. Because it counts every attempt, a sixth try gets a 429 even with the right password, so a guesser learns nothing from it. With `NUM_PROXIES` unset, DRF identifies anonymous clients by the whole `X-Forwarded-For` header when one is sent, so a client can fake a new identity per request. In tests, six requests with different fake headers all passed a limit of two, and eight wrong passwords sent that way all got a 401, never a 429.

**Trade-off:** Everyone behind one address, such as a conference's Wi-Fi, shares the anonymous and login limits. Behind a reverse proxy, `NUM_PROXIES` must become 1, or every client looks like the proxy. The count is approximate under load: DRF reads it, then writes it, so two simultaneous requests can both take the last free slot.

## Throttle counts live in Redis

**Decision:** In Docker, Django's cache, where DRF keeps its counts, is a Redis service that all gunicorn workers share. Without `REDIS_URL` (tests, `runserver`), Django uses its default in-memory cache, one per process, and the tests clear it before each test.

**Why:** Each gunicorn worker is a separate process, and an in-memory cache belongs to one process. With three workers and a login limit of 5, in-memory counts let 11 of 15 wrong logins through; Redis let exactly 5. A PostgreSQL cache table, also shared, turned an anonymous `GET /api/v1/venues/` from 2 queries into 14 and failed seven query-count tests. Without the clearing fixture, five tests failed, two of them in other files, on a login limit used up by earlier tests.

**Trade-off:** A third service to run. With Redis down, every API request that reaches the throttle check fails with a 500, because the throttle can't read its count; the app starts only once Redis passes its healthcheck. The suite runs on the in-memory cache, so it checks the limits but not the Redis setting itself.

## One log line per request, as key=value, never with secrets

**Decision:** A middleware logs one line per request once the response is ready: method, path without the query string, status, duration, user id and, for an API error, its code. A 4xx line is a warning and a 5xx line an error. Every log line goes to standard error as key=value pairs. The `django` logger loses its default handlers, so a crash's traceback reaches the same output, and Django's own line for each 4xx is turned off.

**Why:** The line says what happened, to whom and how fast, and a refusal shows its reason, such as `code=event_full`, without logging the request. It never logs headers or bodies, which carry passwords and tokens; a test logs in for real and checks that neither the password nor the token appears. The user is read after the view, because DRF checks the JWT inside the view. With Django's default logging and DEBUG off, a crash printed nothing (its traceback goes by email to `ADMINS`, which is empty); now it's in the log.

**Trade-off:** Plain text, not JSON, so a log collector would need a parser. The query string is left out, so filters like `?event=3` aren't logged. WhiteNoise serves static files before the middleware, so they aren't logged, and under `runserver` Django's own request line still appears beside ours.

## Events filter by status, venue and an overlapping date range; DRF searches and sorts them

**Decision:** `GET /api/v1/events/` takes `?status=`, `?venue=`, and `?date_from=` and `?date_to=`, which return the events on at any time in the range: those that end on or after `date_from` and start on or before `date_to`, both days included, in UTC. `?search=` matches every word in the name or description, in any case, and `?ordering=` sorts by `start`, `name` or `capacity`. django-filter's `EventFilter` handles the filters; DRF's own `SearchFilter` and `OrderingFilter` handle search and sorting.

**Why:** A multi-day event is on during every day it runs, so the range is an overlap test, the same comparison as the session clash check. Filtering on start dates alone would miss an event that began before `date_from`. The filters compare dates (`date__gte`, `date__lte`), not datetimes: a datetime compared with a date means midnight, and in a test that version dropped an event starting at 08:00 on `date_to`. All three are standard backends, so drf-spectacular lists their parameters in Swagger UI, and a filter value django-filter can't read becomes a 400 in the problem format. Only the listed fields can be sorted on.

**Trade-off:** A sort replaces the default order completely, `id` tie-breaker included, so events with the same name or capacity can swap places between pages. Search uses `icontains`, a `LIKE '%…%'` that can't use an index: fine for a conference's events, while millions of rows would need PostgreSQL's full-text search. An unknown sort field is ignored rather than refused, as DRF does by default.