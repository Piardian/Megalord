import re
from pathlib import Path
ROOT=Path(r"C:\Users\piard\Desktop\MegalordProject")
relpaths=[
"megalord/research/megalord_broker_quote_observer.py",
"megalord/research/checklist_broker_tick_replay.py",
"megalord/research/run_b00_the5ers_shortonly_tick_replay.py",
"megalord/research/run_forward_portfolio.py",
]
out=Path("audit_reports/quote_capture_source_files.txt")
out.parent.mkdir(exist_ok=True)
parts=[]
for rel in relpaths:
    p=ROOT/rel
    parts.append(f"===== {rel} EXISTS={p.is_file()} =====")
    if not p.is_file():continue
    lines=p.read_text(encoding="utf-8",errors="replace").splitlines()
    for i,line in enumerate(lines,1):
        if re.search(r"(token|password|secret|api[_-]?key)\s*[:=]",line,re.I):
            line="[REDACTED]"
        parts.append(f"{i}: {line}")
(Path(out)).write_text("\n".join(parts),encoding="utf-8")
print(f"Extracted {sum(1 for x in parts if x.startswith('===== '))} source file sections.")
