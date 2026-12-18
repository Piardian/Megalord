import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
windows = json.loads((root / 'megalord_2025_verified_3months.json').read_text(encoding='utf-8'))
checklist = json.loads(Path(r'C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\evidence\replay\research-dataset.json').read_text(encoding='utf-8'))
resolved = [x for x in checklist if x.get('outcomeIsResolved') and x.get('entryTriggered')]
card = {
    'status': 'PARTIAL_HISTORICAL_CARD',
    'method': 'signals regenerated from OHLC; no recorded trade ledger used',
    'common_2025_scope': {
        'windows': windows,
        'trades': sum(x['executed_trades'] for x in windows),
        'gross_r': sum(x['net_r'] for x in windows),
        'costs_r': None,
        'net_r': None,
        'reason': 'The5ers costs cannot be reconstructed from these R-only records without per-symbol lot/notional and spread-at-fill data.'
    },
    'checklist_separate_2026_slice': {
        'trades': len(resolved),
        'wins': sum(float(x.get('realizedR', 0)) > 0 for x in resolved),
        'gross_r': sum(float(x.get('realizedR', 0)) for x in resolved),
        'win_rate_pct': round(100 * sum(float(x.get('realizedR', 0)) > 0 for x in resolved) / len(resolved), 2) if resolved else None,
        'period': 'available short slices in Nov-Dec 2026',
        'not_combined_with_2025': True,
    },
    'not_included': {
        'reading': 'no verified Megalord historical adapter',
        'convexity_v2': 'macro gate only',
        'pragma_november': 'invalid duplicate/non-increasing M1 timestamps',
    },
    'verdict': 'No full all-engine, cost-inclusive net profitability claim is justified yet.'
}
out = root / 'megalord_current_report_card.json'
out.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding='utf-8')
print(out)
print(json.dumps({k: card[k] for k in ('status','common_2025_scope','checklist_separate_2026_slice','verdict')}, ensure_ascii=False, indent=2))
