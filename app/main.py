from datetime import date
import hmac, json
import httpx
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .summary import summarize
from .analytics import overview
from .config import Settings, ROOT
from .conversation import Conversation, Reply
from .enquiry import Enquiry, EnquiryLimit
from .schemas import Instagram, Website
from .workflow import Workflow, Conflict, WorkflowUnavailable
from .crm import uid, now
from .security import scrub

def create_app(settings=None, workflow=None):
    settings=settings or Settings.env()
    settings.validate_server()
    w=workflow or Workflow(settings)
    api=FastAPI(openapi_url=None if settings.production else "/openapi.json", title="LeadPilot AI",version="1.0.0",description="Synthetic-only lead qualification demo. All deliveries are simulated.")
    api.state.workflow=w
    def authorize(x_app_token:str=Header(default="")):
        if settings.token and not hmac.compare_digest(x_app_token.encode(),settings.token.encode()):
            raise HTTPException(401,"Invalid demo API token")
    def ingest(source,payload):
        try: return w.ingest(source,payload)
        except Conflict as e: raise HTTPException(409,str(e))
        except WorkflowUnavailable as e: raise HTTPException(503,str(e))
    @api.get("/")
    def index(): return FileResponse(ROOT/"app/static/enquiry.html")
    @api.get("/admin")
    def dashboard(): return FileResponse(ROOT/"app/static/index.html")

    @api.get("/book")
    def booking(): return FileResponse(ROOT/"app/static/enquiry.html")

    conversation = Conversation(w)
    intake_limit = EnquiryLimit()
    @api.post("/enquiries", status_code=200)
    def submit_enquiry(data: Enquiry, interactive: bool = False):
        intake_limit.check()
        result = ingest("website", data.website_payload())
        return conversation.present(result) if interactive else {"received": True}

    @api.post("/enquiries/reply")
    def reply(data: Reply):
        intake_limit.check()
        try:
            return conversation.reply(data)
        except Conflict as exc:
            raise HTTPException(409, "This step is no longer active") from exc
        except WorkflowUnavailable as exc:
            raise HTTPException(503, "Please retry the same reply") from exc

    @api.get("/health")
    def health():
        try:
            w.crm.rows("SELECT 1 FROM leads LIMIT 1")
        except Exception as exc:
            raise HTTPException(503, "CRM unavailable") from exc
        return {"status":"ok","provider":settings.provider,"prompt":settings.variant,"delivery":"simulated"}
    @api.post("/api/webhooks/instagram",dependencies=[Depends(authorize)])
    def instagram(data:Instagram): return ingest("instagram",data.model_dump())
    @api.post("/api/webhooks/website",dependencies=[Depends(authorize)])
    def website(data:Website): return ingest("website",data.model_dump())
    summary_limit = EnquiryLimit()

    @api.post("/api/leads/{lead_id}/summary", dependencies=[Depends(authorize)])
    def write_summary(lead_id: str):
        rows = w.crm.rows("SELECT qualification,status FROM leads WHERE id=?", (lead_id,))
        if not rows:
            raise HTTPException(404, "Lead not found")
        if settings.provider != "groq" or rows[0]["status"] in ("Opted-out","Handed Over","Closed"):
            raise HTTPException(409, "AI summary disabled for this record")
        summary_limit.check()
        try:
            return {"summary":summarize(settings, rows[0])}
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError) as exc:
            raise HTTPException(503, "Could not generate a summary") from exc

    @api.get("/api/analytics", dependencies=[Depends(authorize)])
    def analytics():
        return overview(w.crm)

    @api.get("/api/leads",dependencies=[Depends(authorize)])
    def leads():
        rows = w.crm.rows("""
            SELECT l.*, t.assignee, t.due_date, COALESCE(t.revision,0) AS revision,
                   t.edited_at FROM leads l LEFT JOIN lead_tasks t ON t.lead_id=l.id
            ORDER BY l.updated_at DESC
        """)
        return [w.crm.display(x) for x in rows]

    class TaskUpdate(BaseModel):
        model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
        assignee: str = Field(max_length=64)
        due_date: date | None
        revision: int = Field(ge=0)
        note: str = Field(default="", max_length=1000)

    @api.put("/api/leads/{lead_id}/task", dependencies=[Depends(authorize)])
    def update_task(lead_id: str, data: TaskUpdate):
        with w.crm.transaction() as c:
            lead = c.execute("SELECT status FROM leads WHERE id=?", (lead_id,)).fetchone()
            if not lead:
                raise HTTPException(404, "Lead not found")
            if data.due_date and lead["status"] in ("Closed", "Opted-out"):
                raise HTTPException(409, "Follow-ups are disabled for this lead")
            task = c.execute("SELECT * FROM lead_tasks WHERE lead_id=?", (lead_id,)).fetchone()
            if data.revision != (task["revision"] if task else 0):
                raise HTTPException(409, "Record changed. Refresh before editing.")
            assignee = scrub(data.assignee)
            due = data.due_date.isoformat() if data.due_date else None
            revision = data.revision + 1
            c.execute("""
                INSERT INTO lead_tasks(lead_id,assignee,due_date,revision,edited_at)
                VALUES(?,?,?,?,?) ON CONFLICT(lead_id) DO UPDATE SET
                assignee=excluded.assignee, due_date=excluded.due_date,
                revision=excluded.revision, edited_at=excluded.edited_at
            """, (lead_id, assignee, due, revision, now()))
            w.crm.log(c, lead_id, "admin", "task", {
                "assignee": assignee, "due_date": due, "note": data.note, "revision": revision
            })
        return {"revision": revision}

    @api.get("/api/leads/{lead_id}/activity",dependencies=[Depends(authorize)])
    def activity(lead_id:str):
        rows=w.crm.rows("SELECT * FROM activity WHERE lead_id=? ORDER BY created_at",(lead_id,))
        return [dict(x,detail=json.loads(x["detail"])) for x in rows]
    @api.get("/api/appointments",dependencies=[Depends(authorize)])
    def appointments(): return w.crm.rows("SELECT * FROM appointments ORDER BY updated_at DESC")
    @api.get("/api/outbox",dependencies=[Depends(authorize)])
    def outbox(): return scrub(w.crm.rows("SELECT * FROM outbox ORDER BY created_at DESC"))
    @api.get("/api/errors",dependencies=[Depends(authorize)])
    def errors(): return [dict(x,detail=json.loads(x["detail"])) for x in w.crm.rows("SELECT * FROM errors ORDER BY created_at DESC")]
    @api.post("/api/outbox/{action_id}/retry",dependencies=[Depends(authorize)])
    def retry(action_id:str):
        try: return {"action":w.retry_delivery(action_id)}
        except KeyError: raise HTTPException(404,"Action not found")
    @api.post("/api/expire-waiting",dependencies=[Depends(authorize)])
    def expire(hours:int=48):
        if hours<0: raise HTTPException(422,"Invalid hours")
        return {"parked":w.expire_waiting(hours)}
    class Feedback(BaseModel):
        outcome:Literal["accepted","not_qualified","converted","missed_hot"]
        note:str=Field(default="",max_length=1000)
    @api.post("/api/leads/{lead_id}/feedback",dependencies=[Depends(authorize)])
    def feedback(lead_id:str,data:Feedback):
        with w.crm.transaction() as c:
            if not c.execute("SELECT 1 FROM leads WHERE id=?",(lead_id,)).fetchone(): raise HTTPException(404,"Lead not found")
            c.execute("INSERT INTO feedback VALUES(?,?,?,?,?)",(uid(),lead_id,data.outcome,scrub(data.note),now()))
            w.crm.log(c,lead_id,"human-review","feedback",data.model_dump())
        return {"recorded":True}
    return api
app=create_app()
