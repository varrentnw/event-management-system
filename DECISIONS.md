## Django 5.2 LTS on Python 3.13
**Decision:** Pin Django to 5.2.x and Python to 3.13.
**Why:** 6.1 is newer, but simplejwt only declares support up to Django 5.2 and Python 3.13,
and drf-spectacular up to 6.0. 5.2 is the newest version every dependency supports, with
security fixes until April 2028.
**Trade-off:** We miss 6.x features (background tasks, built-in CSP), none of which we need.

## Event -> Track -> Session
**Decision:** Event → Track → Session as a chain of one-to-many links, with plenaries as their own track.
**Why:** A session's event is reached through only its track, so that fact exists in only one place.
**Trade-off:** A session can't belong to two tracks. Plenaries are their own track, and the API doesn't stop other tracks from scheduling sessions at the same time.

## Speakers <--> sessions are many-to-many
**Why:** A talk can have several speakers, and a speaker can give several talks.
**Trade-off:** "A speaker can't be double-booked" can't be a database constraint, because the speaker link and the session times live in different tables. It's either a Python-only check or a documented gap; that's still open.

## Speakers are not user accounts
**Why**: most speakers never log in, so organizers enter them.
**Trade-off 1:** Two unlinked records. Say Alice speaks at PyCon and also registers for DjangoCon. She has a User row, because she logged in to register, and a Speaker row, because an organizer typed her in. Nothing in the database says they're the same person. Change her name in one and the other stays the same. Start from her account and ask "what is Alice speaking at?", and there's no answer.
**Trade-off 2:** A speaker cannot edit their own information (such as bio or company) The only possible owners to their information are the organizer or admins.

## Venue is a table
**Decision:** Venue is its own table.
**Why:** One single source of truth for venue details, while also allowing us to check event capacity against venue capacity
**Trade-off:** Venue details in each event are not independent, so an edit reflects in past records.

## No roles
**Decision:** Any logged in user can attend an organize an event, while a superuser (`is_staff` in the Django `User` model) is an admin that can create and edit the venue table.
**Why:** Organizers can attend an event, and an attendee may also organize and event, so we don't fix either role as an attribute of the user, but rather consider it a relationship to the event. Anyone can create an event.

## Cancelling registration = deletion
**Decision:** The Registration table shows only active registrations and keeps registrations for past events. Cancelling deletes the row.
**Why:** To enforce the "no duplicate registrations" constraint in a simpler manner, i.e. a plain (user, event) pair
**Trade-off**: No record of cancellations.

## Rule-checking
**Decision:** Rules are checked in Python for clear messages and enforced in the database as the guarantee. To prevent overlapping sessions, we use an exclusion constraint, while capacity uses a row lock to prevent race conditions/simultaneous insertions.
**Why:** Validating only in Python is vulnerable, but allows for clearer error messages, while database constraints ensures no invalid data can ever be written, even when two requests race.

## 'Cancel' events instead of deleting them
**Decision:** Add status (scheduled/cancelled) to events. A cancelled event rejects new registrations, and delete is allowed only when nobody is registered for that event.
**Why:** Every registered attendee is affected, so rather than orphaning their registration's link to the event or cascading a delete into the registrations, I decided that it's best in this case to keep the records.
**Trade-off:** The Registrations table may hold registrations to a cancelled event.