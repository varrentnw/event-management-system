import pytest

pytestmark = pytest.mark.django_db

TOKEN_URL = "/api/v1/auth/token/"
REFRESH_URL = "/api/v1/auth/token/refresh/"


def test_login_returns_an_access_and_a_refresh_token(api, user):
    response = api.post(TOKEN_URL, {"username": "alice", "password": "pw"})

    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}


def test_wrong_password_is_rejected(api, user):
    response = api.post(TOKEN_URL, {"username": "alice", "password": "wrong"})

    assert response.status_code == 401


def test_refresh_token_gets_a_new_access_token(api, user):
    tokens = api.post(TOKEN_URL, {"username": "alice", "password": "pw"}).json()

    response = api.post(REFRESH_URL, {"refresh": tokens["refresh"]})

    assert response.status_code == 200
    assert set(response.json()) == {"access"}
