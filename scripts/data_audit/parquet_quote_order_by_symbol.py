import json, os, re
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
ROOT=Path(os.environ.get("MEGALORD_AUDIT_ROOT",r"C:\Users\piard\Desktop\MegalordProject\audit"))
OUT=Path(os.environ.get("GITHUB_WORKSPACE","."))/"audit_reports"
OUT.mkdir(parents=True,exist_ok=True)
BATCH=250000
def nums(batch,name):
    return np.asarray(batch.column(batch.schema.get_field_index(name)).to_numpy(zero_copy_only=False),dtype=np.float64)
def infer_symbol(path):
    m=re.search(r"(BTCUSD|NAS100|USDJPY|EURUSD|GBPUSD|XAUUSD|AUDUSD|BTCEUR|ETHUSD|LTCUSD|XRPUSD|DOGUSD|ETHEUR|CADCHF|SOLUSD)",path.name.upper())
    return m.group(1) if m else "UNKNOWN"
def main():
    if not ROOT.is_dir():raise SystemExit(f"Missing {ROOT}")
    paths=[]
    for p in ROOT.rglob("*.parquet"):
        try:
            if {"bid","ask"}.issubset(set(pq.read_schema(p).names)):paths.append(p)
        except Exception:pass
    files=[]; agg=defaultdict(Counter); flag_counts=Counter(); extra_flag_bits=Counter()
    total=Counter()
    for idx,p in enumerate(sorted(paths),1):
        pf=pq.ParquetFile(p); names=pf.schema_arrow.names
        tcol=next((x for x in ("utc_time_msc","time_msc","time","timestamp") if x in names),None)
        if not tcol:
            files.append({"path":str(p.relative_to(ROOT)),"status":"NO_TIMESTAMP"});continue
        prev={}; file_order=Counter(); file_rows=0; file_symbols=Counter()
        for batch in pf.iter_batches(batch_size=BATCH,columns=[x for x in ("bid","ask",tcol,"symbol","flags") if x in names]):
            t=nums(batch,tcol)
            if "symbol" in names:
                syms=np.asarray(batch.column(batch.schema.get_field_index("symbol")).to_pylist(),dtype=object)
            else:
                syms=np.array([infer_symbol(p)]*batch.num_rows,dtype=object)
            for sym in np.unique(syms):
                mask=(syms==sym)&np.isfinite(t)
                vals=t[mask]
                if not vals.size:continue
                key=str(sym); file_symbols[key]+=int(vals.size)
                if key in prev:
                    file_order["out_of_order"]+=int(vals[0]<prev[key])
                    file_order["duplicate_adjacent"]+=int(vals[0]==prev[key])
                if vals.size>1:
                    dif=np.diff(vals)
                    file_order["out_of_order"]+=int((dif<0).sum())
                    file_order["duplicate_adjacent"]+=int((dif==0).sum())
                prev[key]=float(vals[-1])
            if "flags" in names:
                f=np.asarray(batch.column(batch.schema.get_field_index("flags")).to_numpy(zero_copy_only=False),dtype=np.int64)
                # MQL5 standard tick event flags occupy bits 2,4,8,16,32,64.
                for val,cnt in zip(*np.unique(f,return_counts=True)):
                    flag_counts[str(int(val))]+=int(cnt)
                    extra_flag_bits[str(int(val)&~126)]+=int(cnt) if (int(val)&~126) else 0
            file_rows+=batch.num_rows
        for sym,n in file_symbols.items():
            agg[sym]["rows"]+=n
        for k,v in file_order.items():
            agg["ALL"]["rows"]+=0
            agg["ALL"][k]+=v;total[k]+=v
        files.append({"path":str(p.relative_to(ROOT)),"rows":file_rows,"symbol_rows":dict(file_symbols),**dict(file_order)})
        if idx%500==0:print(f"Checked {idx}/{len(paths)}",flush=True)
    report={"generated_utc":datetime.now(timezone.utc).isoformat(),"files_found":len(paths),
            "files":files,"summary":{"rows_by_symbol":{k:v["rows"] for k,v in agg.items() if k!="ALL"},
            "out_of_order_by_symbol":{k:v["out_of_order"] for k,v in agg.items() if k!="ALL"},
            "total_out_of_order_within_symbol":total["out_of_order"],
            "total_adjacent_duplicate_timestamps_within_symbol":total["duplicate_adjacent"],
            "tick_flag_value_frequency":flag_counts.most_common(30),
            "nonstandard_flag_bits_frequency":extra_flag_bits.most_common(10)},
            "method":"Chronology is checked separately within each symbol in each Parquet file; cross-symbol concatenation order is not treated as time disorder."}
    (OUT/"parquet_quote_order_by_symbol.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    lines=["# Quote Chronology by Symbol","",f"Generated UTC: {report['generated_utc']}",f"- Files: {len(paths)}",
           f"- Out-of-order transitions within symbol: {total['out_of_order']:,}",
           f"- Adjacent duplicate timestamps within symbol: {total['duplicate_adjacent']:,}","",
           "## Out-of-order counts by symbol"]
    for k,v in sorted(agg.items()):
        if k!="ALL" and v["out_of_order"]:lines.append(f"- {k}: {v['out_of_order']:,}")
    lines += ["","## Method",report["method"],"","## Most common tick flag values"]
    lines += [f"- {k}: {v:,}" for k,v in flag_counts.most_common(15)]
    lines += ["","## Nonstandard bits (outside standard MQL5 tick flag mask 126)"]
    lines += [f"- {k}: {v:,}" for k,v in extra_flag_bits.most_common(10)]
    (OUT/"parquet_quote_order_by_symbol.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps(report["summary"],indent=2),flush=True)
if __name__=="__main__":main()
