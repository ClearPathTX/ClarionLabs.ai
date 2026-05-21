"""Smoke tests for B Notes — floating notepad CRUD.

Exercises per-user scoping and the basic create/list/update/delete flow.
SQLite in-memory; the table is registered in `tests/conftest.py::_TEST_TABLES`.

Uses the pre-authed `client_a` / `client_b` fixtures (two different users
in two different orgs).
"""
from __future__ import annotations


def test_create_then_list_returns_only_owners_notes(client_a, client_b):
    res = client_a.post("/b-notes", json={"title": "My first", "body": "hello"})
    assert res.status_code == 201, res.text
    note = res.json()
    assert note["title"] == "My first"
    assert note["body"] == "hello"

    res = client_a.get("/b-notes")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0]["id"] == note["id"]

    # User B does not see A's note
    res = client_b.get("/b-notes")
    assert res.status_code == 200
    assert res.json() == []


def test_update_changes_fields(client_a):
    created = client_a.post("/b-notes", json={"title": "T1", "body": "B1"}).json()
    nid = created["id"]

    res = client_a.patch(f"/b-notes/{nid}", json={"title": "T2", "body": "B2"})
    assert res.status_code == 200, res.text
    updated = res.json()
    assert updated["title"] == "T2"
    assert updated["body"] == "B2"


def test_other_user_cannot_read_update_or_delete(client_a, client_b):
    created = client_a.post("/b-notes", json={"title": "owned", "body": ""}).json()
    nid = created["id"]

    assert client_b.get(f"/b-notes/{nid}").status_code == 404
    assert client_b.patch(f"/b-notes/{nid}", json={"title": "x"}).status_code == 404
    assert client_b.delete(f"/b-notes/{nid}").status_code == 404


def test_delete_soft_deletes(client_a):
    created = client_a.post("/b-notes", json={"title": "to-be-gone", "body": ""}).json()
    nid = created["id"]

    assert client_a.delete(f"/b-notes/{nid}").status_code == 204

    res = client_a.get("/b-notes")
    assert res.status_code == 200
    assert all(n["id"] != nid for n in res.json())

    assert client_a.get(f"/b-notes/{nid}").status_code == 404


def test_default_title_when_empty(client_a):
    res = client_a.post("/b-notes", json={"title": "", "body": ""})
    assert res.status_code == 201
    assert res.json()["title"] == "Untitled"
