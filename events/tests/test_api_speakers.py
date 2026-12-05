import pytest

from events.models import Speaker

pytestmark = pytest.mark.django_db

SPEAKERS = "/api/v1/speakers/"


def speaker_url(speaker):
    return f"{SPEAKERS}{speaker.id}/"


def new_speaker(**fields):
    return {"name": "Jane Doe", "organization": "Other LLC"} | fields


# Reading


def test_anyone_can_list_speakers(api, speaker):
    response = api.get(SPEAKERS)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0]["name"] == "John Doe"
    assert body["results"][0]["created_by"] == "alice"


def test_listing_speakers_takes_two_queries_however_many_there_are(
    api, speaker, user, django_assert_num_queries
):
    Speaker.objects.create(name="B", organization="X", created_by=user)
    Speaker.objects.create(name="C", organization="Y", created_by=user)

    with django_assert_num_queries(2):
        api.get(SPEAKERS)


# Creating


def test_anonymous_users_cannot_create(api):
    response = api.post(SPEAKERS, new_speaker())

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_a_real_jwt_lets_a_user_create_a_speaker(api, user):
    tokens = api.post("/api/v1/auth/token/", {"username": "alice", "password": "pw"})
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens.json()['access']}")

    response = api.post(SPEAKERS, new_speaker())

    assert response.status_code == 201


def test_owner_comes_from_the_login_not_the_body(api_as, user, other_user):
    response = api_as(user).post(SPEAKERS, new_speaker(created_by="bob"))

    assert response.status_code == 201
    assert response.json()["created_by"] == "alice"
    assert Speaker.objects.get(id=response.json()["id"]).created_by == user


# Changing


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_organization"),
    [
        ("user", 200, "Enterprise"),
        ("other_user", 403, "Company LLC"),
        ("staff_user", 200, "Enterprise"),
    ],
)
def test_only_the_owner_or_staff_can_update(
    request, api_as, speaker, who, expected_status, expected_organization
):
    client = api_as(request.getfixturevalue(who))

    response = client.patch(speaker_url(speaker), {"organization": "Enterprise"})

    assert response.status_code == expected_status
    speaker.refresh_from_db()
    assert speaker.organization == expected_organization


@pytest.mark.parametrize(
    ("who", "expected_status", "expected_organization"),
    [
        ("user", 403, "Company LLC"),
        ("other_user", 403, "Company LLC"),
        ("staff_user", 200, "Enterprise"),
    ],
)
def test_only_staff_can_update_an_ownerless_speaker(
    request, api_as, speaker, who, expected_status, expected_organization
):
    Speaker.objects.filter(id=speaker.id).update(created_by=None)
    client = api_as(request.getfixturevalue(who))

    response = client.patch(speaker_url(speaker), {"organization": "Enterprise"})

    assert response.status_code == expected_status
    speaker.refresh_from_db()
    assert speaker.organization == expected_organization


# Deleting


def test_owner_can_delete_an_unused_speaker(api_as, user, speaker):
    response = api_as(user).delete(speaker_url(speaker))

    assert response.status_code == 204
    assert not Speaker.objects.filter(id=speaker.id).exists()


def test_speaker_with_sessions_cannot_be_deleted(
    api_as, user, speaker, make_session, at
):
    session = make_session(at("09:00"), at("10:00"))
    session.speakers.add(speaker)

    response = api_as(user).delete(speaker_url(speaker))

    assert response.status_code == 409
    assert response.json()["code"] == "protected"
    assert Speaker.objects.filter(id=speaker.id).exists()
    assert speaker in session.speakers.all()
