import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_schema_generates_without_warnings(tmp_path):
    # --fail-on-warn turns drf-spectacular's warnings (e.g. a field whose type
    # it can't work out) into a failing test instead of a vague Swagger page.
    call_command(
        "spectacular",
        "--validate",
        "--fail-on-warn",
        "--file",
        str(tmp_path / "schema.yml"),
    )


def test_swagger_ui_is_served(api):
    response = api.get("/api/v1/docs/")

    assert response.status_code == 200
