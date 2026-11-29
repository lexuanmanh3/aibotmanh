"""Real API/database credential scope tests. All keys and records are ephemeral fixtures."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.storage import connect


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "auth.db"
        self.env = patch.dict(os.environ, {"APP_TOKEN": "owner-test-only-" + "x" * 32})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers["Authorization"] = "Bearer " + os.environ["APP_TOKEN"]
        self.first = self.client.get("/api/projects").json()[0]["id"]
        self.second = self.client.post("/api/projects", json={"name": "AUTH TEST SECOND"}).json()["id"]

    def credential(self, role="reader", project=None):
        response = self.client.post(f"/api/projects/{project or self.first}/credentials", json={"role": role, "label": "TEST ONLY"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_scope_enforced_for_every_resource_and_action(self):
        task = self.client.post("/api/tasks", json={"project_id": self.second, "request": "private fixture"}).json()["id"]
        credential = self.credential("editor")
        headers = {"Authorization": "Bearer " + credential["token"]}
        self.assertEqual([p["id"] for p in self.client.get("/api/projects", headers=headers).json()], [self.first])
        for resource in ("tasks", "memory"):
            self.assertEqual(self.client.get(f"/api/{resource}?project_id={self.second}", headers=headers).status_code, 404)
            payload = {"project_id": self.second, "request" if resource == "tasks" else "content": "forbidden fixture"}
            self.assertEqual(self.client.post(f"/api/{resource}", json=payload, headers=headers).status_code, 404)
        for action in ("run", "recover", "review"):
            body = {"action": "approve"} if action == "review" else {}
            self.assertEqual(self.client.post(f"/api/tasks/{task}/{action}?project_id={self.second}", json=body, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(f"/api/tasks/{task}/events?project_id={self.second}", headers=headers).status_code, 404)
        # Forging the authorized project ID does not expose a task from a different project.
        self.assertEqual(self.client.post(f"/api/tasks/{task}/run?project_id={self.first}", headers=headers).status_code, 404)

    def test_reader_cannot_write_editor_cannot_self_grant_or_approve(self):
        reader, editor = self.credential(), self.credential("editor")
        for credential in (reader, editor):
            headers = {"Authorization": "Bearer " + credential["token"]}
            self.assertEqual(self.client.post("/api/projects", json={"name": "forbidden"}, headers=headers).status_code, 403)
            self.assertEqual(self.client.post(f"/api/projects/{self.first}/credentials", json={"label": "forbidden"}, headers=headers).status_code, 403)
            self.assertEqual(self.client.get(f"/api/projects/{self.first}/credentials", headers=headers).status_code, 403)
        read_headers = {"Authorization": "Bearer " + reader["token"]}
        self.assertEqual(self.client.post("/api/memory", json={"project_id": self.first, "content": "forbidden"}, headers=read_headers).status_code, 403)
        self.assertEqual(self.client.post("/api/tasks", json={"project_id": self.first, "request": "forbidden"}, headers=read_headers).status_code, 403)
        edit_headers = {"Authorization": "Bearer " + editor["token"]}
        task = self.client.post("/api/tasks", json={"project_id": self.first, "request": "editor fixture"}, headers=edit_headers).json()["id"]
        self.assertEqual(self.client.post(f"/api/tasks/{task}/review?project_id={self.first}", json={"action": "approve"}, headers=edit_headers).status_code, 403)

    def test_hash_only_storage_revocation_and_cross_project_revoke(self):
        credential = self.credential()
        with connect(self.path) as connection:
            row = dict(connection.execute("SELECT * FROM project_credentials WHERE id=?", (credential["id"],)).fetchone())
            self.assertNotIn(credential["token"], str(row))
            self.assertEqual(len(row["token_hash"]), 64)
        listing = self.client.get(f"/api/projects/{self.first}/credentials")
        self.assertNotIn(credential["token"], listing.text)
        self.assertNotIn("token_hash", listing.text)
        self.assertEqual(self.client.delete(f"/api/projects/{self.second}/credentials/{credential['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/projects/{self.first}/credentials/{credential['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/projects", headers={"Authorization": "Bearer " + credential["token"]}).status_code, 401)

    def test_credential_survives_restart_without_plaintext_storage(self):
        credential = self.credential("editor")
        with TestClient(create_app(self.path)) as restarted:
            response = restarted.get("/api/projects", headers={"Authorization": "Bearer " + credential["token"]})
            self.assertEqual(response.status_code, 200)
            self.assertEqual([p["id"] for p in response.json()], [self.first])
