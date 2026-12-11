from __future__ import annotations
import json, os, hashlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(os.environ.get("MEGALORD_AUDIT_ROOT",r"C:\Users\piard\Desktop\MegalordProject\audit"))
OUT=Path(os.environ.get("GITHUB_WORKSPACE","."))/"audit_reports"
OUT.mkdir(parents=True,exist_ok=True)

def load_json(p):
    try:return json.loads(p.read_text(encoding="utf-8"))
    except Exception:return None

def safe_source_hashes(p):
    data=load_json(p)
    if not isinstance(data,dict):return {}
    found={}
    for path,meta in data.items():
        low=str(path).lower()
        if any(low.endswith(x) for x in ("broker_clock.py","forward_capture.py")) and isinstance(meta,dict):
            found[Path(path).name]=meta.get("sha256")
    return found

def main():
    if not ROOT.is_dir():raise SystemExit(f"Audit directory not found: {ROOT}")
    sessions=[]
    for base in (ROOT/"forward",):
        if not base.exists():continue
        for session in sorted(x for x in base.iterdir() if x.is_dir()):
            item={"session":session.name,"files":{}}
            for name in ("protocol.json","status.json","source_manifest.json"):
                p=session/name
                if not p.exists():continue
                data=load_json(p)
                if name=="protocol.json" and isinstance(data,dict):
                    item["protocol"]={k:data.get(k) for k in ("started_at","stage","collection_cutoff","interval_seconds","orders_enabled","broker_demo_started","net_edge_proven","live_approved")}
                elif name=="status.json" and isinstance(data,dict):
                    item["status"]={k:data.get(k) for k in ("observed_at","stage","broker_server","reported_epoch_offset_seconds","recording","source_pipeline_ready","observed_unique_source_signals","errors")}
                elif name=="source_manifest.json":
                    item["source_hashes"]=safe_source_hashes(p)
                item["files"][name]=True
            # Read JSONL summaries without retaining arbitrary payloads.
            for name in ("tick_manifest.jsonl","health.jsonl"):
                p=session/name
                if not p.exists():continue
                count=0;offsets=Counter();recording=Counter();errors=0;first=last=None
                with p.open("r",encoding="utf-8") as f:
                    for line in f:
                        try:row=json.loads(line)
                        except Exception:continue
                        count+=1
                        at=row.get("observed_at") or row.get("query_to")
                        if at:first=first or at;last=at
                        if row.get("reported_epoch_offset_seconds") is not None:offsets[str(row["reported_epoch_offset_seconds"])]+=1
                        if row.get("recording") is not None:recording[str(row["recording"])]+=1
                        if row.get("errors"):errors+=len(row["errors"]) if isinstance(row["errors"],list) else 1
                item[name]={"records":count,"first_timestamp":first,"last_timestamp":last,"offset_counts":dict(offsets),"recording_counts":dict(recording),"error_count":errors}
            if item["files"] or "tick_manifest.jsonl" in item or "health.jsonl" in item:sessions.append(item)
    # Capture directories may be nested in additional run folders; also list their parquet paths from metadata audit.
    report={"generated_utc":datetime.now(timezone.utc).isoformat(),"root":str(ROOT),"sessions":sessions,
            "interpretation":"Only allowlisted metadata keys and source hashes are emitted; no credentials, account IDs, or arbitrary source payloads are copied."}
    (OUT/"forward_session_metadata_reconciliation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    lines=["# Forward Session Metadata Reconciliation","",f"Generated UTC: {report['generated_utc']}"]
    for s in sessions:
        lines += ["",f"## {s['session']}"]
        if s.get("protocol"):lines.append(f"- Protocol: {s['protocol']}")
        if s.get("status"):lines.append(f"- Status: {s['status']}")
        if s.get("source_hashes"):lines.append(f"- Frozen source hashes: {s['source_hashes']}")
        for k in ("tick_manifest.jsonl","health.jsonl"):
            if k in s:lines.append(f"- {k}: {s[k]}")
    lines += ["","## Interpretation",report["interpretation"]]
    (OUT/"forward_session_metadata_reconciliation.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"sessions_found":len(sessions),"sessions":sessions},indent=2),flush=True)
if __name__=="__main__":main()
