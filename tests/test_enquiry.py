import tempfile
import unittest
from uuid import uuid4
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app


class EnquiryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = TestClient(create_app(Settings(db_path=tmp.name+"/crm.db", token="internal")))
        self.data = dict(submission_id=str(uuid4()), name="Demo", email="demo@example.test",
                         company="Demo Co", service="Website", budget=75000,
                         timeline="This week", message="I am the founder.")

    def test_intake_and_replay(self):
        self.assertIn("Project enquiry", self.client.get("/").text)
        self.assertIn("Website form", self.client.get("/admin").text)
        self.assertEqual(self.client.get("/api/leads").status_code, 401)
        for _ in range(2):
            self.assertEqual(self.client.post("/enquiries", json=self.data).json(), {"received": True})
        headers = {"X-App-Token": "internal"}
        leads = self.client.get("/api/leads", headers=headers).json()
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["score"], "Hot")
        self.assertEqual(len(self.client.get("/api/outbox", headers=headers).json()), 1)

    def test_validation_and_consent(self):
        for change in [dict(email="bad"), dict(phone="123"), dict(message="  "), dict(budget=-1), dict(score="Hot")]:
            self.assertEqual(self.client.post("/enquiries", json=self.data | change).status_code, 422)
        self.assertEqual(self.client.post("/enquiries", json=self.data | {"message":"STOP"}).status_code, 200)
        leads = self.client.get("/api/leads", headers={"X-App-Token":"internal"}).json()
        self.assertEqual(leads[0]["status"], "Opted-out")

    def test_limit(self):
        for _ in range(10):
            self.assertEqual(self.client.post("/enquiries", json=self.data).status_code, 200)
        self.assertEqual(self.client.post("/enquiries", json=self.data).status_code, 429)

    def start(self, **changes):
        response = self.client.post("/enquiries?interactive=true", json=self.data | changes)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def reply(self, step, **fields):
        return self.client.post("/enquiries/reply", json={"token": step["token"], **fields})

    def test_chat_to_booking(self):
        self.assertEqual(self.client.get("/book").status_code, 200)
        chat = self.start(budget=None, timeline="")
        self.assertEqual(chat["step"], "clarify")
        self.assertIn("budget", chat["message"])
        self.assertNotIn("lead_id", chat)
        self.assertEqual(self.reply(chat, slot="A").status_code, 422)
        answer = "Budget INR 100000. Start this month."
        offer = self.reply(chat, message=answer).json()
        self.assertEqual(offer["step"], "book")
        self.assertEqual(self.reply(chat, message=answer).json(), offer)
        self.assertEqual(self.reply(offer, message="SELECT DEMO-A").status_code, 422)
        for _ in range(2):
            receipt = self.reply(offer, slot="B").json()
            self.assertEqual(receipt["step"], "confirmed")
            self.assertEqual(receipt["selected"], offer["slots"]["B"])
        self.assertEqual(self.reply(offer, slot="A").status_code, 409)
        headers = {"X-App-Token":"internal"}
        leads = self.client.get("/api/leads", headers=headers).json()
        self.assertEqual(len(leads), 1)
        self.assertEqual((leads[0]["status"], leads[0]["message_count"]), ("Booked", 3))
        appointment = self.client.get("/api/appointments", headers=headers).json()[0]
        self.assertEqual(appointment["selected_slot"], offer["slots"]["B"])

    def test_expired_invalid_and_superseded_offers(self):
        offer = self.start()
        invalid = dict(offer, token=offer["token"][:-1] + ("0" if offer["token"][-1] != "0" else "1"))
        self.assertEqual(self.reply(invalid, slot="A").status_code, 403)
        from unittest.mock import patch
        with patch("app.conversation.Conversation.expired", return_value=True):
            self.assertEqual(self.reply(offer, slot="A").status_code, 410)
        newer = self.start(submission_id=str(uuid4()), budget=150000)
        self.assertEqual(self.reply(offer, slot="A").status_code, 409)
        self.start(submission_id=str(uuid4()), message="STOP")
        self.assertEqual(self.reply(newer, slot="A").status_code, 409)

    def test_chat_optout(self):
        chat = self.start(budget=None, timeline="")
        self.assertEqual(self.reply(chat, message="Stop").json(), {"received":True})
        self.assertEqual(self.reply(chat, message="Start this week").status_code, 409)
        self.assertEqual(self.client.get("/api/leads", headers={"X-App-Token":"internal"}).json()[0]["status"], "Opted-out")

    def test_internal_task_and_conflict(self):
        self.start(budget=None, timeline="")
        headers = {"X-App-Token":"internal"}
        lead = self.client.get("/api/leads", headers=headers).json()[0]
        path = "/api/leads/"+lead["id"]
        task = dict(revision=0, assignee="Team A", due_date="2028-02-20",
                    note="Check notes from private@example.test")
        self.assertEqual(self.client.put(path+"/task", json=task).status_code, 401)
        self.assertEqual(self.client.put(path+"/task", headers=headers, json=task).json(), {"revision":1})
        self.assertEqual(self.client.put(path+"/task", headers=headers, json=task).status_code, 409)
        current = self.client.get("/api/leads", headers=headers).json()[0]
        for key in ("status","score","updated_at","message_count"):
            self.assertEqual(current[key], lead[key])
        self.assertEqual(current["assignee"],"Team A")
        self.assertEqual(current["due_date"],task["due_date"])
        events = self.client.get(path+"/activity", headers=headers).json()
        self.assertEqual(events[-1]["kind"],"task")
        self.assertNotIn("private@example.test",str(events))
        task.update(revision=1,due_date=None)
        self.assertEqual(self.client.put(path+"/task", headers=headers, json=task).status_code,200)
        self.assertIsNone(self.client.get("/api/leads", headers=headers).json()[0]["due_date"])

    def test_optout_clears_reminder(self):
        self.start()
        headers = {"X-App-Token":"internal"}
        lead = self.client.get("/api/leads", headers=headers).json()[0]
        path = "/api/leads/"+lead["id"]+"/task"
        task = dict(revision=0, assignee="Team B", due_date="2030-01-01")
        self.assertEqual(self.client.put(path, headers=headers, json=task).status_code,200)
        self.start(submission_id=str(uuid4()),message="STOP")
        updated = self.client.get("/api/leads",headers=headers).json()[0]
        self.assertIsNone(updated["due_date"])
        task["revision"]=updated["revision"]
        self.assertEqual(self.client.put(path,headers=headers,json=task).status_code,409)
