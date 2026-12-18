import os
import unittest
from unittest.mock import patch
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.workflow import Workflow, WorkflowUnavailable
from app.crm import PostgresCRM
import psycopg


class DeploymentTests(unittest.TestCase):
    def test_production_requires_secrets(self):
        settings = Settings(production=True, provider="groq")
        with self.assertRaisesRegex(ValueError, "APP_TOKEN"):
            create_app(settings)
        settings = replace(settings, token="x"*40)
        with self.assertRaisesRegex(ValueError, "DATABASE_URL"):
            create_app(settings)
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            with self.assertRaisesRegex(ValueError, "GROQ_API_KEY"):
                create_app(replace(settings, database_url="postgresql://localhost/test"))

    def test_production_health_and_auth(self):
        settings = Settings(production=True, provider="groq", token="x"*40,
                            database_url="postgresql://localhost/test")
        with patch.dict(os.environ, {"GROQ_API_KEY":"synthetic", "GROQ_MODEL":"mock"}), patch("app.main.Workflow") as workflow:
            client = TestClient(create_app(settings))
            self.assertEqual(client.get("/docs").status_code, 404)
            self.assertEqual(client.get("/api/leads").status_code, 401)
            self.assertEqual(client.get("/health").status_code, 200)
            workflow.return_value.crm.rows.side_effect = psycopg.OperationalError("private")
            result = client.get("/health")
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("private", result.text)

    @unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Requires disposable PostgreSQL")
    def test_postgres_workflow(self):
        settings = Settings(database_url=os.environ["TEST_DATABASE_URL"])
        def fail(*args):
            raise TimeoutError()
        w = Workflow(settings, deliver=fail, sleep=lambda _: None)
        event = uuid4().hex
        payload = dict(submission_id=event, email=event+"@example.test",
                       message="I am the founder. Need a CRM. Budget 100000. ASAP.")
        result = w.ingest("website", payload)
        self.assertEqual(result["action"], "delivery_failed")
        lead = result["lead_id"]
        w = Workflow(settings)
        self.assertTrue(w.ingest("website", payload)["replayed"])
        actions = w.crm.rows("SELECT id FROM outbox WHERE lead_id=?", (lead,))
        self.assertEqual(len(actions), 1)
        self.assertEqual(w.retry_delivery(actions[0]["id"]), "booking_invite")
        self.assertEqual(w.crm.rows("SELECT status FROM errors WHERE lead_id=?", (lead,))[0]["status"], "resolved")
        booking = w.ingest("instagram", dict(event_id=event+"b", username=event,
                           email=payload["email"], text="SELECT DEMO-A"))
        self.assertEqual(booking["lead_id"], lead)
        self.assertEqual(booking["status"], "Booked")
        client = TestClient(create_app(settings, w))
        self.assertEqual(client.get(f"/api/leads/{lead}/activity").status_code, 200)
        task = dict(revision=0, assignee="Sales", due_date="2030-06-01", note="Review brief")
        self.assertEqual(client.put(f"/api/leads/{lead}/task", json=task).json(), {"revision":1})
        self.assertEqual(client.put(f"/api/leads/{lead}/task", json=task).status_code, 409)
        enquiry = dict(submission_id=str(uuid4()), email="chat"+event+"@example.test",
                       name="Demo", service="Website", message="I am the founder.")
        chat = client.post("/enquiries?interactive=true", json=enquiry).json()
        offer = client.post("/enquiries/reply", json=dict(token=chat["token"],
                            message="Budget INR 80000. Start this month.")).json()
        confirmation = client.post("/enquiries/reply", json=dict(token=offer["token"], slot="A")).json()
        self.assertEqual(confirmation["selected"], offer["slots"]["A"])
        with patch.object(PostgresCRM, "connect", side_effect=psycopg.OperationalError()):
            with self.assertRaisesRegex(WorkflowUnavailable, "sender must retry"):
                w.ingest("website", payload)
