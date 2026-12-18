import argparse,json, pathlib
from .config import Settings
from .workflow import Workflow
def main():
    p=argparse.ArgumentParser(description="LeadPilot utility commands")
    p.add_argument("command",choices=["replay","expire"])
    p.add_argument("--hours",type=int,default=48)
    args=p.parse_args()
    w=Workflow(Settings.env())
    if args.command=="expire":
        print({"parked":w.expire_waiting(args.hours)}); return
    path=pathlib.Path(w.settings.db_path+".deadletter.jsonl")
    # Rename snapshot so new failures can append to another file. Failed replays remain in snapshot.
    snapshot=path.with_suffix(".replay")
    if not snapshot.exists():
        if not path.exists(): print("No CRM dead letters"); return
        path.rename(snapshot)
    remaining=[]
    for line in snapshot.read_text(encoding="utf-8").splitlines():
        try:
            item=json.loads(line)
            print(w.ingest(item["source"],item["payload"])["action"])
        except Exception: remaining.append(line)
    if remaining: snapshot.write_text("\n".join(remaining)+"\n", encoding="utf-8")
    else: snapshot.unlink()
if __name__=="__main__": main()
