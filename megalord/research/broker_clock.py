"""Explicit correction for the empirically audited non-UTC broker feed.

The normal API contract is UTC. FivePercentOnline-Real reported epochs were
10800 seconds ahead on Oct22/23, confirmed independently over the month by BTC
returns. A fresh heartbeat must confirm this mapping on EVERY retrieval.
Unexpected clock/DST changes fail closed instead of silently changing offsets.
"""
import pandas as pd

AUDITED_OFFSETS = {'FivePercentOnline-Real': 10800}


def observed_offset_seconds(mt5, *, now=None):
    account = mt5.account_info() if hasattr(mt5, 'account_info') else None
    server = getattr(account, 'server', '')
    offset = AUDITED_OFFSETS.get(server, 0)
    if not offset:
        return 0
    # A continuously traded heartbeat avoids inferring an offset from stale FX
    # quotes at a weekend. No symbol selection or account mutation is performed.
    tick = mt5.symbol_info_tick('BTCUSD')
    clock = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz='UTC')
    if clock.tzinfo is None:
        raise ValueError('UTC-aware clock required')
    if tick is None or abs(float(tick.time)-clock.timestamp()-offset) > 60:
        raise ValueError('Audited broker clock not confirmed by a fresh heartbeat; data blocked')
    return offset


def observed_server_offset_seconds(mt5, *, symbols=(), now=None, max_age_seconds=120):
    """Calibrate a terminal's reported epoch against UTC using fresh quote ticks.

    Unlike ``observed_offset_seconds``, this does not assume a named broker's
    historical offset. It requires two independent fresh symbols to agree on
    the same 15-minute offset, and fails closed when the feed or local clock is
    stale/ambiguous. No symbol selection or account mutation is performed.
    """
    clock = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    if clock.tzinfo is None:
        raise ValueError("UTC-aware clock required")
    clock = clock.tz_convert("UTC")
    candidates = list(dict.fromkeys([*(str(s) for s in symbols), "EURUSD", "AUDJPY", "CHFJPY"]))
    samples = []
    for symbol in candidates:
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            continue
        raw_ms = getattr(tick, "time_msc", 0)
        reported = float(raw_ms) / 1000.0 if raw_ms else float(getattr(tick, "time", 0))
        if reported <= 0:
            continue
        observed = reported - clock.timestamp()
        offset = int(round(observed / 900.0) * 900)
        residual = observed - offset
        corrected_age = clock.timestamp() - (reported - offset)
        if abs(residual) <= 45 and 0 <= corrected_age <= float(max_age_seconds):
            samples.append((symbol, offset, corrected_age))
    offsets = {item[1] for item in samples}
    if len(samples) < 2 or len(offsets) != 1:
        raise ValueError(f"Broker clock offset not confirmed by fresh matching quotes; samples={samples}")
    offset = offsets.pop()
    if abs(offset) > 14 * 3600:
        raise ValueError(f"Implausible broker clock offset: {offset} seconds")
    return offset


def normalize_reported_frame(frame, offset_seconds, *, server=''):
    if frame.attrs.get('broker_clock_normalized'):
        raise ValueError('Broker timestamps already normalized')
    out=frame.copy()
    ix=pd.DatetimeIndex(out.index)
    if ix.tz is None:
        raise ValueError('Raw reported epochs must be explicitly UTC-labelled')
    out.index=ix-pd.Timedelta(seconds=offset_seconds)
    out.attrs.update(broker_clock_normalized=True,reported_epoch_offset_seconds=offset_seconds,broker_server=server)
    return out
