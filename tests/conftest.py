from fastapi.testclient import TestClient

from app.services.auth import bootstrap

PASSWORD = "test-only passphrase 371"


def signed_client(app):
    bootstrap(app.state.repository, "Test Admin", "admin", "", PASSWORD, PASSWORD)
    client = TestClient(app, base_url="http://localhost")
    response = client.get("/login")
    token = response.text.split('name="csrf" value="')[1].split('"')[0]
    result = client.post("/login", data=dict(username="admin", password=PASSWORD, csrf=token))
    assert result.status_code == 200
    client.headers["X-CSRF-Token"] = result.text.split('name="csrf-token" content="')[1].split('"')[0]
    return client
