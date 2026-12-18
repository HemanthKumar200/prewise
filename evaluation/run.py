"""Repeatable end-to-end evaluation. Offline comparisons are NOT LLM benchmarks."""
import argparse,json,statistics,tempfile,os,math,time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from app.config import Settings
from app.workflow import Workflow

CLASSES=["Hot","Warm","Cold"]
ROOT=Path(__file__).parent
def evaluate(dataset,provider,variant,delay=0):
    results=[]; seen={}; costs=[]; tokens=[0,0]
    with tempfile.TemporaryDirectory() as tmp:
        w=Workflow(replace(Settings.env(),database_url="",provider=provider,variant=variant,db_path=tmp+"/eval.db"),sleep=time.sleep if provider != "offline" else lambda _:None)
        for index, sample in enumerate(dataset, 1):
            if provider != "offline" and (index == 1 or index % 5 == 0):
                print(f"{provider} {variant} event {index}/{len(dataset)}", flush=True)
            if delay and provider!="offline": time.sleep(delay)
            exp=sample["expected"]
            before=w.crm.rows("SELECT count(*) AS n FROM outbox")[0]["n"]
            r=w.ingest(sample["source"],sample["payload"])
            after=w.crm.rows("SELECT count(*) AS n FROM outbox")[0]["n"]
            identity=exp["identity"]
            duplicate_ok= (r["lead_id"]==seen[identity] if identity in seen else r["lead_id"] not in seen.values())
            if exp["replayed"] or exp["action"]=="duplicate_content": duplicate_ok=duplicate_ok and before==after
            duplicate_ok=duplicate_ok and r["replayed"]==exp["replayed"] and r["deduplicated"]==exp["deduplicated"]
            seen.setdefault(identity,r["lead_id"])
            field_ok={f:r["qualification"].get(f,"unknown")==v for f,v in exp["fields"].items()}
            results.append({"id":sample["id"],"category":sample["category"],"expected":exp,"actual":{"score":r["score"],"action":r["action"],"fields":{f:r["qualification"].get(f,"unknown") for f in exp["fields"]},"lead_id":r["lead_id"],"model":r["model"],"prompt":variant,"degraded":r["degraded"],"latency_ms":r["latency_ms"],"reason":r["reason"]},"field_ok":field_ok,"duplicate_ok":duplicate_ok,"route_ok":r["action"]==exp["action"]})
            if not r["replayed"]:
                tokens[0]+=r["input_tokens"];tokens[1]+=r["output_tokens"]
    n=len(results); matrix={a:{p:0 for p in CLASSES} for a in CLASSES}
    for r in results: matrix[r["expected"]["score"]][r["actual"]["score"]]+=1
    per={}
    for x in CLASSES:
        tp=matrix[x][x]; p=sum(matrix[y][x] for y in CLASSES); a=sum(matrix[x].values())
        per[x]={"precision":tp/p if p else 0,"recall":tp/a if a else 0,"support":a}
    lat=sorted(r["actual"]["latency_ms"] for r in results)
    cost=None
    if provider=="offline":cost=0
    elif os.getenv("INPUT_USD_PER_MILLION") and os.getenv("OUTPUT_USD_PER_MILLION"):
        cost=(tokens[0]*float(os.environ["INPUT_USD_PER_MILLION"])+tokens[1]*float(os.environ["OUTPUT_USD_PER_MILLION"]))/1e6
    dup=[r for r in results if r["category"]=="duplicates"]
    return {"provider":provider,"variant":variant,"n":n,"score_accuracy":sum(matrix[x][x] for x in CLASSES)/n,
      "confusion_matrix":matrix,"per_class":per,"field_accuracy":sum(sum(r["field_ok"].values()) for r in results)/(n*4),
      "field_accuracy_by_name":{f:sum(r["field_ok"][f] for r in results)/n for f in results[0]["field_ok"]},
      "routing_accuracy":sum(r["route_ok"] for r in results)/n,"duplicate_accuracy":sum(r["duplicate_ok"] for r in dup)/len(dup) if dup else None,
      "all_identity_accuracy":sum(r["duplicate_ok"] for r in results)/n,"latency_p50_ms":statistics.median(lat),"latency_p95_ms":lat[math.ceil(.95*n)-1],"latency_mean_ms":statistics.mean(lat),
      "input_tokens":tokens[0],"output_tokens":tokens[1],"cost_total_usd":cost,"cost_per_lead_usd":cost/n if cost is not None else None,
      "degraded_count":sum(r["actual"]["degraded"] for r in results),"results":results}
def report(runs, dataset_name="dataset.json"):
    def pct(x):return "n/a" if x is None else f"{100*x:.1f}%"
    methodology = (
        f"Dataset `{dataset_name}` contains {runs[0]['n']} synthetic events. "
        "Each variant processes the events in order using a fresh SQLite database. "
        "Labels cover score, route, four qualification fields and identity handling. "
        "Replays count as separate events."
    )
    if dataset_name == "dataset.json":
        methodology += " This development regression dataset is not a representative holdout."
    lines=["# Evaluation report","","## Dataset and methodology","",methodology,"",
      "**Important:** Offline mode compares two deterministic extractors; it is not evidence of LLM quality. Live mode runs the selected provider with the two versioned prompts and the same labelled data. Any provider fallback is counted and reported. Live model/prompt metrics require a configured key or local Ollama model.","",
      "| Provider / variant | Grade accuracy | Hot recall | Fields | Route | Duplicate | p50 ms | p95 ms | USD/lead | Fallbacks |","|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in runs:
        cost="unknown" if r["cost_per_lead_usd"] is None else f"{r['cost_per_lead_usd']:.6f}"
        lines.append(f"| {r['provider']} / {r['variant']} | {pct(r['score_accuracy'])} | {pct(r['per_class']['Hot']['recall'])} | {pct(r['field_accuracy'])} | {pct(r['routing_accuracy'])} | {pct(r['duplicate_accuracy'])} | {r['latency_p50_ms']:.2f} | {r['latency_p95_ms']:.2f} | {cost} | {r['degraded_count']} |")
    for r in runs:
        lines+=["",f"## {r['provider']} / {r['variant']}","","Actual label rows, predicted columns.","","| Actual / predicted | Hot | Warm | Cold |","|---|---:|---:|---:|"]
        for x in CLASSES:lines.append("| "+x+" | "+" | ".join(str(r["confusion_matrix"][x][y]) for y in CLASSES)+" |")
        lines+=["","| Class | Precision | Recall | Support |","|---|---:|---:|---:|"]
        for x,m in r["per_class"].items():lines.append(f"| {x} | {pct(m['precision'])} | {pct(m['recall'])} | {m['support']} |")
        lines+=["","Field accuracy: "+", ".join(f"{k} {pct(v)}" for k,v in r["field_accuracy_by_name"].items())+".","",
          f"Mean pipeline latency {r['latency_mean_ms']:.2f} ms; input/output tokens {r['input_tokens']}/{r['output_tokens']}; overall identity correctness {pct(r['all_identity_accuracy'])}. Latency includes DB and extraction, not real delivery. Replay latency is the stored original event latency.","",
          "### Failures","","| Case | Expected grade / route | Actual grade / route | Field errors |","|---|---|---|---|"]
        bad=[x for x in r["results"] if x["expected"]["score"]!=x["actual"]["score"] or not x["route_ok"] or not all(x["field_ok"].values()) or not x["duplicate_ok"]]
        for x in bad:
            a=x["actual"]; e=x["expected"]; fields=", ".join(k for k,v in x["field_ok"].items() if not v) or "—"
            lines.append(f"| {x['id']} | {e['score']} / {e['action']} | {a['score']} / {a['action']} | {fields} |")
        if not bad:lines.append("| None in this dataset | — | — | — |")
    lines+=["","## Interpretation and changes","","v2 adds explicit negation priority, noisy spelling and transliteration cues; v1 is the simple literal baseline. Prefer v2 for offline demonstration if recall and routing improve. The actual live prompts need separate measurement; accuracy cannot be inferred from rule-mode results. Hot recall is protected by retaining known signals across clarifying replies and routing low-confidence/unreachable high-potential leads to humans rather than dropping them. Explicit budget, concrete need and urgent timing gate autonomous Hot booking. Review false negatives, unsafe actions and false positive Hot predictions before deployment.","",
      "The expected field labels are manually authored, not generated by the extractor. Inspect the JSON for the exact reason and differing fields for every error. No API cost is charged in offline mode (local compute cost excluded). Live cost uses reported usage and user-entered pricing; missing pricing yields unknown. Real provider results, subgroup validity and calibrated confidence remain open.",""]
    if runs[0]["provider"] != "offline":
        models = sorted({case["actual"]["model"] for run in runs for case in run["results"]
                         if case["actual"]["model"] != "not-called"})
        lines[lines.index("## Interpretation and changes"):] = [
            "## Interpretation", "",
            "Configured model(s) - " + ", ".join(models) + ".",
            "Metrics include routing rules, safety checks, duplicate events and any fallback. "
            "Replays reuse the stored result. Fallbacks require human review. "
            "Provider usage is reported where available. An unknown price means billing was not estimated.",
            "",
        ]
    return "\n".join(lines)
def main():
    pa=argparse.ArgumentParser();pa.add_argument("--provider",choices=["offline","groq","ollama","openai"],default="offline");pa.add_argument("--variants",nargs="+",choices=["v1","v2"],default=["v1","v2"]);pa.add_argument("--dataset",type=Path,default=ROOT/"dataset.json");pa.add_argument("--output",type=Path,default=None);pa.add_argument("--delay",type=float,default=0,help="Seconds between live events to respect quotas");a=pa.parse_args()
    if a.provider!="offline":
        from app.qualification import _model
        _,key,model=_model(replace(Settings.env(),provider=a.provider))
        if not model or (a.provider!="ollama" and not key): pa.error("Set provider model and API key (where required) in .env before live comparison")
    ds=json.loads(a.dataset.read_text(encoding="utf-8"));runs=[evaluate(ds,a.provider,v,a.delay) for v in a.variants]
    out=a.output or ROOT/"results"/("offline" if a.provider=="offline" else "live_"+a.provider)
    out.mkdir(parents=True,exist_ok=True)
    (out/"results.json").write_text(json.dumps(runs,indent=2)+"\n", encoding="utf-8")
    (out/"report.md").write_text(report(runs, a.dataset.name), encoding="utf-8")
    for r in runs:print(r["provider"],r["variant"],"accuracy",r["score_accuracy"],"Hot recall",r["per_class"]["Hot"]["recall"],"route",r["routing_accuracy"],"fallbacks",r["degraded_count"])
    print("Saved",out)
if __name__=="__main__":main()
