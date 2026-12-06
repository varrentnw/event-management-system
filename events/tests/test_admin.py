import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "model", ["venue", "speaker", "event", "session", "registration"]
)
def test_every_admin_list_page_survives_a_search(admin_client, model):
    url = reverse(f"admin:events_{model}_changelist")

    response = admin_client.get(url, {"q": "x"})

    assert response.status_code == 200


def test_registrations_cannot_be_added_in_the_admin(admin_client):
    response = admin_client.get(reverse("admin:events_registration_add"))

    assert response.status_code == 403
