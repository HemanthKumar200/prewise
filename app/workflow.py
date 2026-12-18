"""Capture -> Qualify -> Store -> Score -> Act. All external effects use an outbox.
Network extraction is bounded; SQLite serialization is intentional for the demo.
"""
import hashlib, json, time, os, re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dataclasses import asdict
from .config import Settings
from .crm import CRM, PostgresCRM, DATABASE_ERRORS, encode, uid, now
from .schemas import LeadInput, Qualification, normalize
from .qualification import extract, Outcome
from .scoring import assess
from .security import classify_risk, scrub, mask

class Conflict(Exception): pass
class WorkflowUnavailable(Exception): pass

def digest(x): return hashlib.sha256(x.encode()).hexdigest()

class Workflow:
    def __init__(self,settings:Settings,extractor=extract,deliver=None,sleep=time.sleep):
        self.settings=settings
        self.crm=PostgresCRM(settings.database_url) if settings.database_url else CRM(settings.db_path)
        self.extractor=extractor
        self.deliver=deliver or self.simulated_delivery
        self.sleep=sleep
    @staticmethod
    def simulated_delivery(action_id,kind,message):
        # Idempotent, local simulation only; never actually sends a message.
        return {"simulated":True,"delivery_id":action_id}
    def ingest(self,source,payload):
        item=normalize(source,payload)
        for i in range(3):
            try: return self._process(item)
            except DATABASE_ERRORS:
                if i<2: self.sleep(.1*2**i)
        if self.settings.database_url:
            raise WorkflowUnavailable("CRM unavailable; sender must retry same event ID")
        # Durable local dead-letter separate from the failing main database.
        # Restricted permissions; raw synthetic payload retained solely for replay.
        path=Path(self.settings.db_path+".deadletter.jsonl")
        try:
            fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT,0o600)
            with os.fdopen(fd,"a",encoding="utf-8") as f: f.write(encode({"source":source,"payload":payload,"at":now(),"stage":"crm"})+"\n")
        except OSError:
            raise WorkflowUnavailable("CRM and dead-letter store unavailable; sender must retry same event ID")
        raise WorkflowUnavailable("CRM unavailable; event queued locally; retry same event ID")
    def follow_up(self, action_id, kind, message):
        # One event per offer. Retries replay the original decision.
        item = LeadInput(source="website", event_id="reply-"+digest(action_id), message=message)
        for attempt in range(3):
            try:
                return self._process(item, (action_id, kind))
            except DATABASE_ERRORS:
                if attempt < 2:
                    self.sleep(.1 * 2**attempt)
        raise WorkflowUnavailable("Please retry the same reply")

    def _process(self,item:LeadInput, follow_up=None):
        start=time.perf_counter()
        fp=digest(encode(item.model_dump()))
        bodyhash=digest(item.message.casefold().strip())
        risk=classify_risk(item.message)
        with self.crm.transaction() as c:
            previous=c.execute("SELECT * FROM events WHERE key=?",(item.key,)).fetchone()
            if previous:
                if previous["fingerprint"]!=fp: raise Conflict("Event ID reused with different payload")
                result=json.loads(previous["result"]); result["replayed"]=True
                return result
            candidates=set()
            if follow_up:
                # Check the offer and apply the reply under the same writer lock.
                action_id, kind = follow_up
                status = "Waiting Reply" if kind == "clarification" else "Booking Pending"
                action = c.execute("""
                    SELECT o.lead_id FROM outbox o JOIN leads l ON l.id=o.lead_id
                    WHERE o.id=? AND o.kind=? AND o.status='sent' AND l.status=?
                    AND o.event_key=(SELECT key FROM events WHERE lead_id=l.id
                                     ORDER BY created_at DESC LIMIT 1)
                """, (action_id, kind, status)).fetchone()
                if not action:
                    raise Conflict("This request is no longer active")
                candidates.add(action["lead_id"])
            for k in item.identities():
                hit=c.execute("SELECT lead_id FROM identities WHERE key=?",(k,)).fetchone()
                if hit: candidates.add(hit["lead_id"])
            identity_conflict=len(candidates)>1
            if candidates:
                # Never silently merge conflicting people. Use oldest lead deterministically.
                lead=sorted(candidates,key=lambda x:(self.crm.lead(c,x)["created_at"],x))[0]
            else:
                lead=uid()
                c.execute("INSERT INTO leads(id,source,last_source,name,email,phone,handle,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (lead,item.source,item.source,item.name,item.email,item.phone,item.handle,"New",now(),now()))
            if not identity_conflict:
                for k in item.identities(): c.execute("INSERT INTO identities VALUES(?,?) ON CONFLICT(key) DO NOTHING",(k,lead))
                c.execute("UPDATE leads SET last_source=?,name=COALESCE(NULLIF(?,''),name),email=COALESCE(?,email),phone=COALESCE(?,phone),handle=COALESCE(?,handle),updated_at=? WHERE id=?",
                    (item.source,item.name,item.email,item.phone,item.handle,now(),lead))
            row=self.crm.lead(c,lead)
            self.crm.log(c,lead,item.key,"capture",{"input":item.model_dump(),"deduplicated":bool(candidates),"conflict":identity_conflict})
            outcome=Outcome(Qualification(),"not-called",self.settings.variant,[])
            action="none"; assessment=None
            def finish():
                current=self.crm.lead(c,lead)
                result={"lead_id":lead,"event_key":item.key,"score":current["score"],"status":current["status"],"confidence":current["confidence"],"reason":current["reason"],
                        "qualification":scrub(json.loads(current["qualification"])),"assessment":json.loads(current["assessment"]),"action":action,"risk":risk or ("identity_conflict" if identity_conflict else None),
                        "deduplicated":bool(candidates),"replayed":False,"provider":self.settings.provider,"model":outcome.model,"prompt_version":outcome.prompt,
                        "degraded":outcome.degraded,"input_tokens":outcome.input_tokens,"output_tokens":outcome.output_tokens,"latency_ms":round((time.perf_counter()-start)*1000,2)}
                self.crm.log(c,lead,item.key,"decision",result)
                c.execute("INSERT INTO events VALUES(?,?,?,?,?)",(item.key,fp,lead,encode(result),now()))
                return result
            if risk=="opt_out":
                # Apply to all matched identities if they conflict, prioritize consent.
                for target in candidates or {lead}:
                    self.crm.transition(c,target,"Opted-out",item.key)
                    c.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE lead_id=? AND status IN ('pending','failed')",(now(),target))
                    c.execute("UPDATE appointments SET status='cancelled',updated_at=? WHERE lead_id=? AND status='offered'",(now(),target))
                if row["score"] is None:
                    a=assess(Qualification(),bool(item.identities()),risk=risk); self._store_score(c,lead,a)
                action="opt_out"; return finish()
            if row["status"]=="Opted-out":
                action="suppressed"; return finish()
            if identity_conflict or risk:
                for target in candidates or {lead}:
                    other=self.crm.lead(c,target)
                    if other["status"] not in ("Opted-out","Closed","Handed Over"):
                        self.crm.transition(c,target,"Handed Over",item.key)
                        c.execute("UPDATE leads SET owner='human-queue' WHERE id=?",(target,))
                    c.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE lead_id=? AND status IN ('pending','failed')",(now(),target))
                    c.execute("UPDATE appointments SET status='cancelled',updated_at=? WHERE lead_id=? AND status='offered'",(now(),target))
                if row["score"] is None or risk:
                    a=assess(Qualification(),bool(item.identities()),risk=risk or "identity_conflict"); self._store_score(c,lead,a)
                action="handover"; return finish()
            if row["status"] in ("Handed Over","Booked","Closed"):
                action="existing_"+row["status"].lower().replace(" ","_"); return finish()
            if row["last_message_hash"]==bodyhash:
                action="duplicate_content"; return finish()
            if row["status"]=="Booking Pending" and re.fullmatch(r"select\s*:?[ ]*demo-[ab]",item.message,re.I):
                offer=c.execute("SELECT * FROM appointments WHERE lead_id=? AND status='offered'",(lead,)).fetchone()
                if offer:
                    self.crm.transition(c,lead,"Booked",item.key)
                    slot=item.message.upper().split("DEMO-")[-1]; when=offer["slot_a" if slot=="A" else "slot_b"]
                    c.execute("UPDATE appointments SET selected_slot=?,status='simulated_booked',updated_at=? WHERE lead_id=?",(when,now(),lead))
                    self.crm.log(c,lead,item.key,"appointment",{"platform":"Google Meet","selected_slot":when,"simulated":True})
                    action=self._queue(c,lead,item.key,"booking_confirmation",f"DEMO ONLY: Google Meet consultation preference DEMO-{slot} ({when}) recorded. No real calendar meeting has been created.")
                    return finish()
            if follow_up and follow_up[1] == "booking_invite":
                raise Conflict("This booking offer is no longer available")
            if row["status"]=="Booking Pending":
                c.execute("UPDATE appointments SET status='cancelled',updated_at=? WHERE lead_id=? AND status='offered'",(now(),lead))
            if row["status"]=="Delivery Pending":
                c.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE lead_id=? AND status IN ('pending','failed')",(now(),lead))
            self.crm.transition(c,lead,"Qualifying",item.key)
            outcome=self.extractor(item.message,self.settings)
            q=outcome.data
            # Carry forward prior known fields for a reply to clarification, never for a different identity.
            old=Qualification.model_validate(json.loads(row["qualification"]))
            if row["status"]=="Waiting Reply":
                fields=q.model_dump(); ev=fields["evidence"]
                for f in ("need","budget","timeline","authority","need_detail","budget_detail","timeline_detail","company","location"):
                    if fields[f] in (None,"unknown") and getattr(old,f) not in (None,"unknown"):
                        fields[f]=getattr(old,f)
                        if f in old.evidence: ev[f]=old.evidence[f]
                q=Qualification.model_validate(fields)
            c.execute("UPDATE leads SET qualification=?,last_message_hash=?,updated_at=? WHERE id=?",(encode(q.model_dump()),bodyhash,now(),lead))
            self.crm.log(c,lead,item.key,"qualification",{"model":outcome.model,"prompt":outcome.prompt,"output":q.model_dump(),"attempts":outcome.attempts,"degraded":outcome.degraded})
            if outcome.degraded: self.crm.error(c,lead,item.key,"llm",{"attempts":outcome.attempts,"fallback":"offline; review required"})
            reachable=bool(row["email"] or row["phone"] or row["handle"])
            assessment=assess(q,reachable,degraded=outcome.degraded)
            self._store_score(c,lead,assessment)
            self.crm.transition(c,lead,"Scored",item.key)
            prior_clarify=c.execute("SELECT 1 FROM outbox WHERE lead_id=? AND kind='clarification'",(lead,)).fetchone()
            if outcome.degraded or not reachable or assessment.confidence<.60:
                self.crm.transition(c,lead,"Handed Over",item.key); action="handover"
                c.execute("UPDATE leads SET owner='human-queue' WHERE id=?",(lead,))
            elif assessment.grade=="Hot":
                self.crm.transition(c,lead,"Booking Pending",item.key)
                if self.settings.consultation_url:
                    msg="Thank you for your enquiry. Please choose a consultation through our approved scheduler: "+self.settings.consultation_url
                else:
                    ist=timezone(timedelta(hours=5,minutes=30))
                    date=(datetime.now(ist)+timedelta(days=1)).date()
                    slot_a=f"{date} 10:00 IST"; slot_b=f"{date} 15:00 IST"
                    c.execute("INSERT INTO appointments VALUES(?,?,?,?,?,?,?) ON CONFLICT(lead_id) DO UPDATE SET slot_a=excluded.slot_a,slot_b=excluded.slot_b,selected_slot=NULL,status='offered',updated_at=excluded.updated_at",
                              (lead,"Google Meet",slot_a,slot_b,None,"offered",now()))
                    msg=f"Thank you for your enquiry. DEMO ONLY: simulated Google Meet consultation. Reply SELECT DEMO-A ({slot_a}) or SELECT DEMO-B ({slot_b}). No actual availability is promised."
                action=self._queue(c,lead,item.key,"booking_invite",msg)
            elif q.need!="out_of_scope" and assessment.missing and not prior_clarify and (q.need in ("defined","interest")):
                questions={"need":"What service or outcome are you looking for?","budget":"Do you have an estimated budget?","timeline":"When would you like to start?","authority":"Who will approve the project?","contact":"What is your preferred contact method?"}
                msg="Thanks for your enquiry. "+" ".join(questions[k] for k in assessment.missing[:2])
                self.crm.transition(c,lead,"Waiting Reply",item.key)
                action=self._queue(c,lead,item.key,"clarification",msg)
            elif assessment.grade=="Warm":
                self.crm.transition(c,lead,"Follow-up Sent",item.key)
                focus={"defined":"your project requirement","interest":"your interest in our services"}.get(q.need,"your enquiry")
                action=self._queue(c,lead,item.key,"warm_followup",f"Thank you for sharing {focus}. Would you like to discuss your scope and next steps with our team?")
            else:
                self.crm.transition(c,lead,"Parked",item.key); action="park"
            return finish()

    def _store_score(self,c,lead,a):
        c.execute("UPDATE leads SET assessment=?,score=?,reason=?,confidence=?,updated_at=? WHERE id=?",(encode(a.model_dump()),a.grade,a.reason,a.confidence,now(),lead))
    def _queue(self,c,lead,event,kind,message):
        row=self.crm.lead(c,lead)
        # Reserve cap across all attempted actions (including failed deliveries).
        reserved=c.execute("SELECT count(*) AS n FROM outbox WHERE lead_id=?",(lead,)).fetchone()["n"]
        if row["status"]=="Opted-out" or reserved>=self.settings.max_messages:
            self.crm.log(c,lead,event,"suppressed",{"reason":"consent or lifetime message cap","kind":kind})
            if row["status"] not in ("Opted-out","Booked","Handed Over","Closed"):
                self.crm.transition(c,lead,"Handed Over",event)
                c.execute("UPDATE leads SET owner='human-queue' WHERE id=?",(lead,))
            return "suppressed"
        aid=uid()
        c.execute("INSERT INTO outbox VALUES(?,?,?,?,?,?,?,?,?)",(aid,lead,event,kind,message,"pending",0,now(),now()))
        # Simulated adapter; never use a non-idempotent external sender here.
        result=self._dispatch(c,aid)
        if result=="delivery_failed":
            self.crm.transition(c,lead,"Delivery Pending",event)
        return result

    def _dispatch(self,c,aid):
        row=dict(c.execute("SELECT * FROM outbox WHERE id=?",(aid,)).fetchone())
        lead=self.crm.lead(c,row["lead_id"])
        if row["status"]=="sent": return row["kind"]
        if row["status"]=="cancelled" or lead["status"] in ("Opted-out","Handed Over","Closed"):
            c.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE id=?",(now(),aid));return "suppressed"
        for i in range(3):
            c.execute("UPDATE outbox SET attempts=attempts+1,updated_at=? WHERE id=?",(now(),aid))
            try:
                receipt=self.deliver(aid,row["kind"],row["message"])
            except Exception as exc:
                if i<2: self.sleep(.1*2**i)
                continue
            c.execute("UPDATE outbox SET status='sent',updated_at=? WHERE id=?",(now(),aid))
            c.execute("UPDATE leads SET message_count=message_count+1 WHERE id=?",(lead["id"],))
            self.crm.log(c,lead["id"],row["event_key"],"action",{"kind":row["kind"],"message":row["message"],"receipt":receipt})
            return row["kind"]
        c.execute("UPDATE outbox SET status='failed',updated_at=? WHERE id=?",(now(),aid))
        self.crm.error(c,lead["id"],row["event_key"],"delivery",{"outbox_id":aid,"kind":row["kind"],"retryable":True})
        return "delivery_failed"

    def retry_delivery(self,aid):
        with self.crm.transaction() as c:
            exists=c.execute("SELECT 1 FROM outbox WHERE id=?",(aid,)).fetchone()
            if not exists: raise KeyError(aid)
            result=self._dispatch(c,aid)
            if result not in ("delivery_failed",):
                r=dict(c.execute("SELECT * FROM outbox WHERE id=?",(aid,)).fetchone())
                current=self.crm.lead(c,r["lead_id"])
                if current["status"]=="Delivery Pending" and result!="suppressed":
                    self.crm.transition(c,r["lead_id"],{"clarification":"Waiting Reply","booking_invite":"Booking Pending","booking_confirmation":"Booked","warm_followup":"Follow-up Sent"}[r["kind"]],r["event_key"])
                c.execute("UPDATE errors SET status='resolved' WHERE stage='delivery' AND json_extract(detail,'$.outbox_id')=?",(aid,))
            return result

    def expire_waiting(self, hours=48):
        from datetime import datetime, timezone, timedelta
        if hours<0: raise ValueError("hours must be nonnegative")
        cutoff=(datetime.now(timezone.utc)-timedelta(hours=hours)).isoformat()
        with self.crm.transaction() as c:
            rows=c.execute("SELECT id FROM leads WHERE status='Waiting Reply' AND updated_at<=?",(cutoff,)).fetchall()
            for row in rows:
                self.crm.transition(c,row["id"],"Parked","clarification-expired")
                self.crm.log(c,row["id"],"clarification-expired","decision",{"action":"park","reason":"No reply; conservative existing score retained"})
            return len(rows)
