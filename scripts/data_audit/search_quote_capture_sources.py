import re
from pathlib import Path
ROOT=Path(r"C:\Users\piard\Desktop\MegalordProject")
SKIP={".git","audit","node_modules",".venv","venv","__pycache__","dist","build",".next"}
EXT={".py",".ps1",".ts",".tsx",".js",".cjs",".mjs",".json",".yaml",".yml",".toml"}
PAT=re.compile(r"tick_probe|quotes[/\\]lifecycle|aligned[/\\]quotes|quote[_ -]?lifecycle|copy_ticks_range|copy_ticks\(|CopyTicksRange|CopyTicks\(",re.I)
matches=[]; scanned=0
for p in ROOT.rglob("*"):
    if not p.is_file() or p.suffix.lower() not in EXT:continue
    rel=p.relative_to(ROOT)
    if any(part in SKIP for part in rel.parts):continue
    try:
        if p.stat().st_size>2_000_000:continue
        lines=p.read_text(encoding="utf-8",errors="ignore").splitlines()
    except Exception:continue
    scanned+=1
    for n,line in enumerate(lines,1):
        if PAT.search(line):
            safe=line.strip()
            if re.search(r"(token|password|secret|api[_-]?key)\s*[:=]",safe,re.I):
                safe="[REDACTED MATCHING LINE]"
            matches.append({"path":str(rel),"line":n,"text":safe[:500]})
            if len(matches)>=500:break
    if len(matches)>=500:break
out=Path("audit_reports/quote_capture_source_search.txt")
out.parent.mkdir(exist_ok=True)
out.write_text(f"Scanned files: {scanned}\nMatches: {len(matches)}\n\n"+"\n".join(f"{x['path']}:{x['line']}: {x['text']}" for x in matches),encoding="utf-8")
print(f"Scanned {scanned} source files; found {len(matches)} matching lines.")
