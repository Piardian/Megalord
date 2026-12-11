import json,hashlib
from pathlib import Path
root=Path(r"C:\Users\piard\Desktop\MegalordProject\audit\forward")
sessions=["20261023T145626_540447Z","20261204T121234_815946Z","20261204T083322_923636Z","20261204T072135_883259Z"]
out=Path("audit_reports/source_snapshot_clock_review.txt")
out.parent.mkdir(exist_ok=True)
parts=[]
for session in sessions:
    base=root/session
    manifest=json.loads((base/"source_manifest.json").read_text(encoding="utf-8"))
    parts.append(f"===== SESSION {session} =====")
    for original,meta in manifest.items():
        if original=="POLICY" or not original.lower().endswith(("broker_clock.py","forward_capture.py","audit_begonya_classic_mt5.py")):continue
        snap=base/meta.get("snapshot","")
        if not snap.exists():
            parts.append(f"SNAPSHOT_MISSING {original} {meta.get('snapshot')}")
            continue
        raw=snap.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        parts.append(f"===== SOURCE {original} SHA256={digest} MATCH={digest==meta.get('sha256')} =====")
        parts.append(raw.decode("utf-8",errors="replace"))
(Path(out)).write_text("\n".join(parts),encoding="utf-8")
print(f"Wrote {out}; sessions={len(sessions)}; source_sections={sum(x.count('===== SOURCE ') for x in parts)}")
