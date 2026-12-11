import json
from pathlib import Path
ROOT=Path(r"C:\Users\piard\Desktop\MegalordProject\audit\forward")
sessions=["20261023T145626_540447Z","20261204T072135_883259Z","20261204T083322_923636Z","20261204T121234_815946Z"]
out=[]\nPath("audit_reports").mkdir(exist_ok=True)
for name in sessions:
    base=ROOT/name
    mp=base/"source_manifest.json"
    out.append(f"===== {name} =====")
    if not mp.exists():out.append("NO_SOURCE_MANIFEST");continue
    m=json.loads(mp.read_text(encoding="utf-8"))
    for original,meta in m.items():
        low=original.lower()
        if any(k in low for k in ("audit","tick","quote","mt5","broker_clock","forward_capture")):
            out.append(f"{original} | {meta.get('snapshot')} | {meta.get('sha256')}")
            if low.endswith("audit_begonya_classic_mt5.py"):
                p=base/meta.get("snapshot","")
                if p.exists():
                    out.append("----- BEGIN ARCHIVED audit_begonya_classic_mt5.py -----")
                    out.append(p.read_text(encoding="utf-8",errors="replace"))
                    out.append("----- END ARCHIVED audit_begonya_classic_mt5.py -----")
(Path("audit_reports/forward_source_manifest_relevant.txt")).write_text("\n".join(out),encoding="utf-8")
print(f"wrote source manifest review; lines={len(out)}")
