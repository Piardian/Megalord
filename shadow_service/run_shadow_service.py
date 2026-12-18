"""Megalord Faz 3 - 30/70 Kendi Kendini Iyilestiren Golge Takip Servisi (LIVE_DEPLOY_APPROVED: FALSE)."""
import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT = Path(r"c:\Users\piard\Desktop\MegalordProject")
LOG_DIR = ROOT / "shadow_logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOCK_FILE = LOG_DIR / "shadow_service.lock"
LEDGER_FILE = LOG_DIR / "phase3_30_70_ledger.jsonl"
SUMMARY_CSV = LOG_DIR / "phase3_30_70_summary.csv"
HEALTH_FILE = LOG_DIR / "health.json"
ERROR_LOG = LOG_DIR / "service_errors.log"
ALERT_FILE = LOG_DIR / "ALERT_REQUIRED.txt"

CARRY_COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]
INITIAL_CAPITAL = 10000.0
ROT_BUDGET = 3000.0
CARRY_BUDGET = 7000.0


def _pid_alive(pid: int) -> bool:
    try:
        out = subprocess.check_output(["tasklist", "/FI", f"PID eq {pid}", "/NH"], text=True, stderr=subprocess.DEVNULL)
        return str(pid) in out
    except Exception:
        return False


def acquire_lock() -> bool:
    if LOCK_FILE.exists():
        try:
            old_pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
            if _pid_alive(old_pid):
                return False
        except Exception:
            pass
        LOCK_FILE.unlink(missing_ok=True)
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_lock():
    LOCK_FILE.unlink(missing_ok=True)


def write_health(status: str, consecutive_failures: int, snapshot: dict | None, next_action: str):
    payload = {
        "last_run_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "consecutive_failures": consecutive_failures,
        "last_valid_snapshot": snapshot,
        "next_expected_action": next_action,
    }
    HEALTH_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    if consecutive_failures >= 3:
        ALERT_FILE.write_text(
            f"ALERT: Shadow service failed {consecutive_failures} consecutive times at {payload['last_run_utc']}.\nCheck {ERROR_LOG}\n",
            encoding="utf-8",
        )
    elif ALERT_FILE.exists():
        ALERT_FILE.unlink(missing_ok=True)


def fetch_market_snapshot() -> dict:
    # Read-only Binance Spot/Futures public market data
    prices = {}
    fund_7d_ann = {}
    for sym in CARRY_COINS:
        r_p = requests.get("https://api.binance.com/api/v3/ticker/price", params={"symbol": sym}, timeout=10)
        r_p.raise_for_status()
        px = float(r_p.json()["price"])
        if math.isnan(px) or px <= 0:
            raise ValueError(f"Invalid price for {sym}: {px}")
        prices[sym] = px

        r_f = requests.get("https://fapi.binance.com/fapi/v1/fundingRate", params={"symbol": sym, "limit": 21}, timeout=10)
        r_f.raise_for_status()
        rates = [float(x["fundingRate"]) for x in r_f.json()]
        if len(rates) < 21:
            raise ValueError(f"Insufficient funding history for {sym}")
        ann = (sum(rates) / 7.0) * 365.0
        fund_7d_ann[sym] = round(ann * 100.0, 2)
    return {"prices": prices, "fund_7d_ann_pct": fund_7d_ann}


def already_logged(period_key: str) -> bool:
    if not LEDGER_FILE.exists():
        return False
    with open(LEDGER_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    if json.loads(line).get("period_key") == period_key:
                        return True
                except Exception:
                    continue
    return False


def run_cycle():
    if not acquire_lock():
        print("LOCKED: Another instance is running.")
        return 0

    prev_failures = 0
    if HEALTH_FILE.exists():
        try:
            prev_failures = int(json.loads(HEALTH_FILE.read_text(encoding="utf-8")).get("consecutive_failures", 0))
        except Exception:
            prev_failures = 0

    try:
        backoffs = [30, 120, 300, 900]
        snap = None
        for attempt in range(5):
            try:
                snap = fetch_market_snapshot()
                break
            except Exception as e:
                if attempt < 4:
                    write_health("RETRYING", prev_failures + 1, None, f"Retry in {backoffs[attempt]}s: {e}")
                    time.sleep(backoffs[attempt])
                else:
                    raise

        now_utc = datetime.now(timezone.utc)
        period_key = now_utc.strftime("%Y-%m-%d")
        if already_logged(period_key):
            write_health("OK", 0, {"period_key": period_key, "idempotent_skip": True}, "Next hourly check")
            print(f"IDEMPOTENT_OK: {period_key} already logged.")
            return 0

        # 30/70 Strategy Evaluation (Read-Only Paper)
        active_carry = {s: v for s, v in snap["fund_7d_ann_pct"].items() if v >= 5.0}
        carry_slot_usd = (CARRY_BUDGET * 0.5) / 8.0  # 0.5x effective carry, 1/8 per coin
        carry_deployed_usd = len(active_carry) * carry_slot_usd
        carry_cash_usd = CARRY_BUDGET - carry_deployed_usd

        record = {
            "period_key": period_key,
            "week": "W00" if not LEDGER_FILE.exists() else f"W{sum(1 for _ in open(LEDGER_FILE, encoding='utf-8')):02d}",
            "timestamp_utc": now_utc.isoformat(),
            "live_deploy_approved": False,
            "nominal_equity_usd": INITIAL_CAPITAL,
            "rot_budget_usd": ROT_BUDGET,
            "rot_status": "CASH_WAIT_FIRST_BUSINESS_DAY",
            "carry_budget_usd": CARRY_BUDGET,
            "carry_active_coins": active_carry,
            "carry_deployed_usd": round(carry_deployed_usd, 2),
            "carry_cash_usd": round(carry_cash_usd, 2),
            "fund_7d_ann_pct": snap["fund_7d_ann_pct"],
            "prices": snap["prices"],
            "est_cost_bps": 0.0,
            "net_funding_usd": 0.0,
            "drawdown_pct": 0.0,
            "drift_pct": 0.0,
        }
        with open(LEDGER_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        write_header = not SUMMARY_CSV.exists()
        with open(SUMMARY_CSV, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["period_key", "week", "equity_usd", "carry_active_n", "carry_deployed_usd", "carry_cash_usd", "dd_pct"])
            w.writerow([period_key, record["week"], INITIAL_CAPITAL, len(active_carry), round(carry_deployed_usd, 2), round(carry_cash_usd, 2), 0.0])

        write_health("OK", 0, {"period_key": period_key, "week": record["week"], "carry_active": len(active_carry)}, "Next hourly check")
        print(f"LOGGED_{record['week']}: equity=${INITIAL_CAPITAL:.2f} | carry_active={len(active_carry)}/8 | deployed=${carry_deployed_usd:.2f}")
        return 0
    except Exception as e:
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now(timezone.utc).isoformat()}] {e}\n")
        write_health("DATA_ERROR", prev_failures + 1, None, "Retry on next hourly tick")
        return 0  # clean exit for Task Scheduler
    finally:
        release_lock()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--status", action="store_true")
    p.add_argument("--summary", action="store_true")
    args = p.parse_args()
    if args.status:
        print(HEALTH_FILE.read_text(encoding="utf-8") if HEALTH_FILE.exists() else "NO_HEALTH_FILE")
        return 0
    if args.summary:
        print(SUMMARY_CSV.read_text(encoding="utf-8") if SUMMARY_CSV.exists() else "NO_SUMMARY_CSV")
        return 0
    return run_cycle()


if __name__ == "__main__":
    sys.exit(main())
