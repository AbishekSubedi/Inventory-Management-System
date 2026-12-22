import pytest
from conftest import signed_client

from app.config import Config
from app.main import create_app
from app.repositories.base import StorageError


@pytest.mark.parametrize("page", ["purchases", "waste", "reports"])
@pytest.mark.parametrize("query", ["start=2026-12-12&end=2026-12-01", "start=invalid"])
def test_invalid_date_filter_in_browser(page, query):
    client = signed_client(create_app(Config()))
    response = client.get(f"/{page}?{query}", headers={"Accept": "text/html"})
    assert response.status_code == 422
    assert 'role="alert"' in response.text and "Return to dashboard" in response.text


def test_storage_failure_has_html_and_api_recovery_paths():
    app = create_app(Config())
    client = signed_client(app)
    client.headers["Accept"] = "text/html"
    original = app.state.repository.read
    def broken(*tables):
        if "Sessions" in tables:
            return original(*tables)
        raise StorageError("Check spreadsheet sharing.")
    app.state.repository.read = broken
    page = client.get("/counts")
    assert page.status_code == 503 and "Database unavailable" in page.text
    api = client.get("/api/health")
    assert api.status_code == 503 and api.json()["detail"] == "Check spreadsheet sharing."
