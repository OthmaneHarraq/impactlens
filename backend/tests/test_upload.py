import io

import pandas as pd

from backend import sessions
from backend.pii import find_pii_columns
from backend.tests.conftest import SAMPLE


def _new_session(client, profile):
    return client.post("/api/sessions", json={"profile_id": profile["id"]}).json()


def test_upload_strips_pii_and_previews(client, profile):
    s = _new_session(client, profile)
    with open(SAMPLE / "youth_tutoring.csv", "rb") as f:
        r = client.post(f"/api/sessions/{s['id']}/upload",
                        files={"file": ("youth_tutoring.csv", f, "text/csv")}, data={"strip_pii": "true"})
    body = r.json()
    assert r.status_code == 200
    assert set(body["stripped_columns"]) == {"student_name", "parent_email"}
    assert "student_name" not in body["preview"]["columns"]
    assert "school" in body["preview"]["columns"]
    assert body["preview"]["row_count"] == 300
    assert len(body["preview"]["rows"]) == 8
    # the stored file is the stripped one
    stored = pd.read_csv(sessions.data_path(s["id"]))
    assert "parent_email" not in stored.columns


def test_upload_without_stripping_reports_detected_pii(client, profile):
    s = _new_session(client, profile)
    with open(SAMPLE / "youth_tutoring.csv", "rb") as f:
        body = client.post(f"/api/sessions/{s['id']}/upload",
                           files={"file": ("t.csv", f, "text/csv")}, data={"strip_pii": "false"}).json()
    assert body["stripped_columns"] == {}
    assert body["pii_detected_not_stripped"] == {"student_name": "name", "parent_email": "email"}


def test_upload_xlsx(client, profile):
    s = _new_session(client, profile)
    buf = io.BytesIO()
    pd.DataFrame({"site": ["A", "B"], "visits": [3, 5]}).to_excel(buf, index=False)
    r = client.post(f"/api/sessions/{s['id']}/upload",
                    files={"file": ("v.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 200
    assert r.json()["preview"]["columns"] == ["site", "visits"]


def test_upload_rejects_unknown_format(client, profile):
    s = _new_session(client, profile)
    r = client.post(f"/api/sessions/{s['id']}/upload", files={"file": ("notes.pdf", b"%PDF", "application/pdf")})
    assert r.status_code == 400


def test_session_end_deletes_files_unless_saved(client, profile):
    s = _new_session(client, profile)
    with open(SAMPLE / "food_pantry_visits.csv", "rb") as f:
        client.post(f"/api/sessions/{s['id']}/upload", files={"file": ("f.csv", f, "text/csv")})
    assert sessions.data_path(s["id"]).exists()
    assert client.post(f"/api/sessions/{s['id']}/end").json()["deleted"] is True
    assert not sessions.session_dir(s["id"]).exists()
    assert client.get(f"/api/sessions/{s['id']}").status_code == 404

    saved = _new_session(client, profile)
    client.post(f"/api/sessions/{saved['id']}/save")
    assert client.post(f"/api/sessions/{saved['id']}/end").json()["deleted"] is False
    assert any(x["id"] == saved["id"] for x in client.get(f"/api/sessions?profile_id={profile['id']}").json())


def test_file_endpoint_blocks_traversal(client, session_with_data):
    sid = session_with_data["id"]
    assert client.get(f"/api/sessions/{sid}/files/..%2F..%2Fimpactlens.db").status_code in (400, 404)
    assert client.get(f"/api/sessions/{sid}/files/missing.png").status_code == 404


def test_pii_detection_rules():
    df = pd.DataFrame({
        "school_name": ["Lincoln"], "student_name": ["Ana Diaz"], "Contact": ["a@b.org"],
        "Cell": ["215-555-0101"], "home_address": ["12 Oak St"], "zip_code": ["19104"],
        "volunteer_role": ["Tutor"],
    })
    found = find_pii_columns(df)
    assert found == {"student_name": "name", "Contact": "email", "Cell": "phone", "home_address": "address"}
