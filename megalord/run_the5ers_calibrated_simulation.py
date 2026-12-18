"""The5ers-calibrated modeled-cost simulation.

Uses the current MT5 symbol specification snapshot plus official published
commission rules. It remains a modeled result because historical fills and
some percentage commission rates are unavailable.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from collections import Counter
import numpy as np
import pandas as pd
from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.simulator.master_engine import MegalordSimulator

ROOT=Path(__file__).resolve().parents[1]
EXCLUDE_CRYPTO_OIL='--exclude-crypto-oil' in sys.argv
EXCLUDE_HIGH_COST='--exclude-high-cost' in sys.argv
OUT=ROOT/('backtests/2026-12-02-the5ers-calibrated-high-cost-excluded' if EXCLUDE_HIGH_COST else ('backtests/2026-12-02-the5ers-calibrated-no-crypto-oil' if EXCLUDE_CRYPTO_OIL else 'backtests/2026-12-02-the5ers-calibrated'))
HIGH_COST_SYMBOLS={'GBPJPY','NZDJPY','EURJPY','AUDJPY','XAGUSD','XTIUSD','XBRUSD'}
ACCOUNT_EQUITY_USD=100_000.0
RISK_FRACTION=0.0075
RISK_CASH=ACCOUNT_EQUITY_USD*RISK_FRACTION
FALLBACK={'FOREX':{'spread_slippage_r':0.08,'commission_r':0.04},'COMMODITY':{'spread_slippage_r':0.12,'commission_r':0.05},'INDEX':{'spread_slippage_r':0.12,'commission_r':0.05},'CRYPTO':{'spread_slippage_r':0.18,'commission_r':0.08}}

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    specs=json.loads((ROOT/'backtests/2026-12-02-cost-adjusted/mt5_symbol_specs.json').read_text())['rows']
    specs={r['symbol']:r for r in specs if r.get('available')}
    signals=ProjectStreamLoader().load_all_signals(); cutoff=max(s.entry_time for s in signals)
    closed=[s for s in signals if s.exit_time is not None and s.exit_time<=cutoff]
    if EXCLUDE_CRYPTO_OIL:
        closed=[s for s in closed if MegalordRiskFirewall.resolve_asset_category(s.symbol) not in ('CRYPTO',) and 'XTI' not in s.symbol.upper() and 'OIL' not in s.symbol.upper()]
    if EXCLUDE_HIGH_COST:
        closed=[s for s in closed if MegalordRiskFirewall.resolve_asset_category(s.symbol) not in ('CRYPTO',) and s.symbol.upper() not in HIGH_COST_SYMBOLS and 'XTI' not in s.symbol.upper() and 'XBR' not in s.symbol.upper()]
    universe='FOREX/INDEX/METAL without crypto, oil and high-cost symbols' if EXCLUDE_HIGH_COST else ('FOREX + COMMODITY EXCLUDING CRYPTO AND OIL' if EXCLUDE_CRYPTO_OIL else 'ALL')
    report={'classification':'THE5ERS_CALIBRATED_MODELED_NET','universe':universe,'excluded_symbols':sorted(HIGH_COST_SYMBOLS) if EXCLUDE_HIGH_COST else [],'as_of_utc':cutoff.isoformat(),'account_equity_assumption_usd':ACCOUNT_EQUITY_USD,'risk_per_R_assumption_usd':RISK_CASH,'official_rules':{'forex_commission_usd_round_turn_per_lot':4.0,'indices_commission':'0','crypto_metals_oil_commission':'percentage_based_rate_not_published_in_public_faq'},'spec_snapshot':'../2026-12-02-cost-adjusted/mt5_symbol_specs.json','windows':{}}
    for name,days in [('1_month',30),('3_months',90),('1_year',365)]:
        start=cutoff-pd.Timedelta(days=days); source=[s for s in closed if start-pd.Timedelta(days=7)<=s.entry_time<=cutoff]
        res=MegalordSimulator().run_orchestration(source)
        inside=lambda x:start<=pd.Timestamp(x).tz_convert('UTC')<=cutoff
        trades=[t for t in res['executed_trades'] if inside(t['entry_time']) and t['exit_time'] is not None and pd.Timestamp(t['exit_time']).tz_convert('UTC')<=cutoff]
        rows=[]
        for t in trades:
            sym=t['symbol']; cat=MegalordRiskFirewall.resolve_asset_category(sym); sp=specs.get(sym,{})
            # Public FAQ gives exact FX commission, while percentage rates remain unknown.
            if cat=='FOREX': commission_r=0.04
            else: commission_r=FALLBACK[cat]['commission_r']
            # Use current MT5 swap points only as a calibrated carry proxy; unknown historical rates remain a limitation.
            entry=float(t.get('entry_price') or 0); stop=float(t.get('sl_price') or 0); risk=abs(entry-stop)
            hold=max(0.0,(pd.Timestamp(t['exit_time'])-pd.Timestamp(t['entry_time'])).total_seconds()/86400)
            swap_points=abs(float(sp.get('swap_long' if t['direction']=='LONG' else 'swap_short',0) or 0)); point=float(sp.get('point',0) or 0)
            carry_r=(swap_points*point*hold/max(risk,1e-12)) if risk>0 and point>0 else FALLBACK[cat].get('carry_per_day_r',0.01)*hold
            cost=FALLBACK[cat]['spread_slippage_r']+commission_r+carry_r
            rows.append({'signal_id':t['signal_id'],'symbol':sym,'engine':t['engine_name'],'category':cat,'gross_r':float(t['effective_r']),'hold_days':round(hold,4),'modeled_cost_r':round(cost,5),'net_r':round(float(t['effective_r'])-cost,5),'cost_basis': 'The5ers official FX commission; MT5 current swap snapshot; conservative spread/slippage and non-FX commission proxy'})
        vals=[r['net_r'] for r in rows]; wins=[v for v in vals if v>0]; losses=[v for v in vals if v<0]; eq=peak=dd=0
        for v in vals: eq+=v; peak=max(peak,eq); dd=max(dd,peak-eq)
        report['windows'][name]={'start_utc':start.isoformat(),'end_utc':cutoff.isoformat(),'trades':len(rows),'gross_r':round(sum(r['gross_r'] for r in rows),4),'modeled_cost_r':round(sum(r['modeled_cost_r'] for r in rows),4),'net_r':round(sum(vals),4),'win_rate_pct':round(100*len(wins)/len(vals),2) if vals else None,'profit_factor':round(sum(wins)/abs(sum(losses)),4) if losses else None,'max_drawdown_r':round(dd,4),'by_engine':dict(Counter(r['engine'] for r in rows)),'trades_detail':rows}
    (OUT/'results.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['# The5ers kalibreli maliyetli simülasyon','','Bu sonuç The5ers yayımlanmış kuralları ve MT5 sembol snapshotı ile kalibre edilmiş model netidir; broker ekstresi değildir.','', '| Dönem | İşlem | Brüt R | Maliyet R | Net R | Win rate | PF | Max DD R |','|---|---:|---:|---:|---:|---:|---:|---:|']
    for n in ('1_month','3_months','1_year'):
        w=report['windows'][n]; lines.append(f"| {n.replace('_',' ')} | {w['trades']} | {w['gross_r']:+.2f} | -{w['modeled_cost_r']:.2f} | {w['net_r']:+.2f} | {w['win_rate_pct']}% | {w['profit_factor']} | {w['max_drawdown_r']:.2f} |")
    lines += ['', 'Varsayımlar: 100.000 USD hesap, 0,75% = 750 USD/R; Forex komisyonu 4 USD/lot round trip; endeks komisyonu 0; kripto/metaller/petrol yüzde komisyon oranı yayımlanmadığı için konservatif proxy; spread/kayma proxy; swap mevcut MT5 snapshotından taşınmıştır. Tarihsel spread, tarihsel swap ve gerçek lot/fill yoktur.']
    (OUT/'README.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({n:{k:report['windows'][n][k] for k in ('trades','gross_r','modeled_cost_r','net_r','win_rate_pct','profit_factor','max_drawdown_r')} for n in report['windows']},indent=2))
if __name__=='__main__': main()
