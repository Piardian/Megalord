from __future__ import annotations
import json, os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq

ROOT = Path(os.environ.get("MEGALORD_AUDIT_ROOT", r"C:\Users\piard\Desktop\MegalordProject\audit"))
OUT = Path(os.environ.get("GITHUB_WORKSPACE", ".")) / "audit_reports"
OUT.mkdir(parents=True, exist_ok=True)
BATCH = 250_000

def nums(batch, name):
    return np.asarray(batch.column(batch.schema.get_field_index(name)).to_numpy(zero_copy_only=False), dtype=np.float64)

def inspect(path):
    pf = pq.ParquetFile(path)
    names = pf.schema_arrow.names
    cols = [c for c in ("bid","ask","time_msc","utc_time_msc","time","timestamp","flags") if c in names]
    ts_name = next((c for c in ("utc_time_msc","time_msc","time","timestamp") if c in names), None)
    if not ts_name:
        return {"path":str(path.relative_to(ROOT)),"rows":pf.metadata.num_rows,"status":"NO_TIMESTAMP"}
    total = Counter()
    spreads, deltas = [], []
    flag_locked = Counter()
    sample_locked, sample_crossed = [], []
    prev = None
    ts_min = ts_max = None
    for batch in pf.iter_batches(batch_size=BATCH, columns=cols):
        b_arr, a_arr = batch.column(batch.schema.get_field_index("bid")), batch.column(batch.schema.get_field_index("ask"))
        total["null_bid"] += b_arr.null_count
        total["null_ask"] += a_arr.null_count
        b, a = nums(batch,"bid"), nums(batch,"ask")
        valid = np.isfinite(b) & np.isfinite(a)
        total["nonfinite"] += int((~valid).sum())
        total["nonpositive"] += int(((b <= 0) | (a <= 0)).sum())
        cross = valid & (a < b)
        locked = valid & (a == b)
        total["crossed"] += int(cross.sum())
        total["locked"] += int(locked.sum())
        spreads.append((a[valid]-b[valid]).astype(float,copy=False))
        if "flags" in names:
            f = np.asarray(batch.column(batch.schema.get_field_index("flags")).to_numpy(zero_copy_only=False))
            if locked.any():
                flag_locked.update(map(str, f[locked][:100000].tolist()))
        for ix in np.flatnonzero(locked)[:max(0,3-len(sample_locked))]:
            if len(sample_locked)<3:
                sample_locked.append({"bid":float(b[ix]),"ask":float(a[ix]),"flags":int(f[ix]) if "flags" in names else None})
        for ix in np.flatnonzero(cross)[:max(0,3-len(sample_crossed))]:
            if len(sample_crossed)<3:
                sample_crossed.append({"bid":float(b[ix]),"ask":float(a[ix]),"flags":int(f[ix]) if "flags" in names else None})
        t = nums(batch,ts_name)
        tv = t[np.isfinite(t)]
        if tv.size:
            ts_min = float(tv.min()) if ts_min is None else min(ts_min,float(tv.min()))
            ts_max = float(tv.max()) if ts_max is None else max(ts_max,float(tv.max()))
            if prev is not None:
                total["out_of_order"] += int(tv[0] < prev)
                total["duplicate_adjacent"] += int(tv[0] == prev)
            if tv.size>1:
                dif=np.diff(tv)
                total["out_of_order"] += int((dif<0).sum())
                total["duplicate_adjacent"] += int((dif==0).sum())
            prev=float(tv[-1])
        if "time_msc" in names and "utc_time_msc" in names:
            d=nums(batch,"utc_time_msc")-nums(batch,"time_msc")
            d=d[np.isfinite(d)]
            if d.size: deltas.append(d)
    sp=np.concatenate(spreads) if spreads else np.array([])
    sp=sp[np.isfinite(sp)]
    spread_stats={}
    if sp.size:
        z=np.percentile(sp,[0,50,95,99,100])
        spread_stats={"min":float(z[0]),"median":float(z[1]),"p95":float(z[2]),"p99":float(z[3]),"max":float(z[4])}
    delta_stats={}
    if deltas:
        d=np.concatenate(deltas)
        z=np.percentile(d,[0,50,95,100])
        delta_stats={"min_ms":float(z[0]),"median_ms":float(z[1]),"p95_ms":float(z[2]),"max_ms":float(z[3]),"count":int(d.size)}
    return {"path":str(path.relative_to(ROOT)),"rows":pf.metadata.num_rows,"status":"OK",
            "timestamp_column":ts_name,"timestamp_min_raw":ts_min,"timestamp_max_raw":ts_max,
            **dict(total),"spread":spread_stats,"time_alignment_utc_minus_broker_ms":delta_stats,
            "locked_flags_top":flag_locked.most_common(8),"locked_sample":sample_locked,"crossed_sample":sample_crossed}

def main():
    if not ROOT.is_dir(): raise SystemExit(f"Audit directory not found: {ROOT}")
    paths=[]
    for p in ROOT.rglob("*.parquet"):
        try:
            if {"bid","ask"}.issubset(set(pq.read_schema(p).names)): paths.append(p)
        except Exception: pass
    results=[]
    for i,p in enumerate(sorted(paths),1):
        try: results.append(inspect(p))
        except Exception as e: results.append({"path":str(p.relative_to(ROOT)),"status":"ERROR","error":f"{type(e).__name__}: {e}"})
        if i%250==0: print(f"Deep diagnostics {i}/{len(paths)}",flush=True)
    ok=[x for x in results if x.get("status")=="OK"]
    keys=["null_bid","null_ask","nonfinite","nonpositive","crossed","locked","out_of_order","duplicate_adjacent"]
    summary={"quote_files":len(paths),"files_ok":len(ok),"errors":len(results)-len(ok),"rows":sum(x.get("rows",0) for x in ok)}
    summary.update({k:sum(x.get(k,0) for x in ok) for k in keys})
    report={"generated_utc":datetime.now(timezone.utc).isoformat(),"summary":summary,"files":results,
            "limitations":["Flag meanings are not interpreted without broker/platform specification.",
                           "Timestamp delta is reported as raw utc_time_msc minus time_msc; source metadata must establish semantics.",
                           "Locked quotes can be valid in some markets, but extreme concentration requires investigation.",
                           "No replay, broker connection, trading action, or source-file modification."]}
    (OUT/"parquet_quote_deep_diagnostics.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    lines=["# Parquet Quote Deep Diagnostics","",f"Generated UTC: {report['generated_utc']}","## Summary"]
    lines += [f"- {k}: {v:,}" for k,v in summary.items()]
    lines += ["","## Files with anomalies"]
    for x in ok:
        if x.get("crossed",0) or x.get("nonpositive",0) or x.get("out_of_order",0) or x.get("locked",0):
            lines.append(f"- {x['path']} | rows={x['rows']} | locked={x.get('locked',0)} | crossed={x.get('crossed',0)} | out_of_order={x.get('out_of_order',0)} | utc-broker(ms)={x.get('time_alignment_utc_minus_broker_ms',{})}")
    lines += ["","## Limitations"]+[f"- {v}" for v in report["limitations"]]
    (OUT/"parquet_quote_deep_diagnostics.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps(summary,indent=2),flush=True)
if __name__=="__main__": main()
