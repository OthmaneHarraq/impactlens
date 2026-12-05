from backend.tests.conftest import TUTORING_PROFILE


def test_create_get_update_delete(client):
    created = client.post("/api/profiles", json=TUTORING_PROFILE)
    assert created.status_code == 201
    p = created.json()
    assert p["programs"] == TUTORING_PROFILE["programs"]

    assert client.get(f"/api/profiles/{p['id']}").json()["name"] == TUTORING_PROFILE["name"]

    updated = client.put(f"/api/profiles/{p['id']}", json={**TUTORING_PROFILE, "tone": "formal"}).json()
    assert updated["tone"] == "formal"

    assert any(x["id"] == p["id"] for x in client.get("/api/profiles").json())
    assert client.delete(f"/api/profiles/{p['id']}").status_code == 200
    assert client.get(f"/api/profiles/{p['id']}").status_code == 404


def test_validation_rejects_bad_values(client):
    assert client.post("/api/profiles", json={"name": "x", "tone": "angry"}).status_code == 422
    assert client.post("/api/profiles", json={"name": "x", "length": "epic"}).status_code == 422
    assert client.post("/api/profiles", json={"name": ""}).status_code == 422


def test_missing_profile_is_404(client):
    assert client.put("/api/profiles/999999", json=TUTORING_PROFILE).status_code == 404
    assert client.delete("/api/profiles/999999").status_code == 404
