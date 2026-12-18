import json
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.qualification import Outcome, rule_extract
from app.workflow import Workflow


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = Settings(db_path=folder.name+"/test.db", token="test")
        self.w = Workflow(self.settings)
        self.client = TestClient(create_app(self.settings, self.w))
        self.headers = {"X-App-Token":"test"}
        self.data = dict(submission_id="first", name="Private Person", email="test@example.test",
                         message="I am the founder. Need a CRM. Budget INR 150000. Start ASAP.")

    def metrics(self):
        return self.client.get("/api/analytics", headers=self.headers).json()

    def test_auth_empty_and_replays(self):
        self.assertEqual(self.client.get("/api/analytics").status_code,401)
        self.assertIsNone(self.metrics()["ai"]["median_ms"])
        self.w.ingest("website", self.data)
        self.w.ingest("website", self.data)
        self.w.ingest("instagram", dict(event_id="second", username="user",
                                         text="SELECT DEMO-B", email=self.data["email"]))
        m = self.metrics()
        self.assertEqual(m["grades"], {"Hot":1})
        self.assertEqual(m["sources"], {"website":1})
        self.assertEqual(m["funnel"], dict(enquiries=1,qualified=1,booked=1,converted=0))
        self.assertEqual(m["ai"]["events"],0)
        self.assertNotIn("test@example.test", json.dumps(m))

    def test_conversion_requires_feedback_after_booking(self):
        result = self.w.ingest("website", self.data)
        path = "/api/leads/"+result["lead_id"]+"/feedback"
        def record(outcome):
            self.client.post(path, json={"outcome":outcome},headers=self.headers).raise_for_status()
        record("converted")
        self.w.ingest("website", self.data | dict(submission_id="book",message="SELECT DEMO-A"))
        self.assertEqual(self.metrics()["funnel"]["converted"],0)
        self.assertEqual(self.metrics()["all_conversions"],1)
        record("converted")
        self.assertEqual(self.metrics()["funnel"]["converted"],1)
        record("not_qualified")
        self.assertEqual(self.metrics()["funnel"]["converted"],0)

    def test_model_events_only(self):
        w = Workflow(replace(self.settings,provider="groq"),extractor=lambda text,s:
                     Outcome(rule_extract(text),"example-model","v2",[],11,5,True))
        w.ingest("website",self.data)
        w.ingest("website",self.data)
        w.ingest("website",self.data | dict(submission_id="end",message="STOP"))
        m = self.metrics()
        self.assertEqual(m["ai"]["events"],1)
        self.assertEqual(m["ai"]["fallbacks"],1)
        self.assertEqual(m["ai"]["input_tokens"],11)
        self.assertEqual(m["ai"]["output_tokens"],5)
        self.assertEqual(m["funnel"]["qualified"],0)

    def test_read_only_summary_and_privacy(self):
        result = self.w.ingest("website",self.data)
        path = "/api/leads/"+result["lead_id"]+"/summary"
        client = TestClient(create_app(replace(self.settings,provider="groq"),self.w))
        self.assertEqual(client.post(path).status_code,401)
        original = self.metrics()
        with patch("app.summary._model",return_value=("https://example.test","mock","model")), patch("app.summary.httpx.post") as post:
            post.return_value=httpx.Response(200,request=httpx.Request("POST","https://example.test"),
                json={"choices":[{"message":{"content":"The founder needs a CRM."}}]})
            self.assertEqual(client.post(path,headers=self.headers).json()["summary"],"The founder needs a CRM.")
            facts=json.loads(post.call_args.kwargs["json"]["messages"][1]["content"])
            self.assertEqual(facts["service"],"crm")
            self.assertNotIn("Private Person",str(facts))
            self.assertNotIn("test@example.test",str(facts))
            self.assertEqual(self.metrics(),original)
            post.side_effect=httpx.ReadTimeout("mock")
            self.assertEqual(client.post(path,headers=self.headers).status_code,503)
            self.w.ingest("website", self.data | dict(submission_id="end",message="STOP"))
            self.assertEqual(client.post(path,headers=self.headers).status_code,409)
            self.assertEqual(post.call_count,2)
