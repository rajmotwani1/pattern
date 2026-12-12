"""Early range-structure scanner. Signals are provisional until a candle closes outside the range."""
from __future__ import annotations
import numpy as np
import pandas as pd


def _atr(frame: pd.DataFrame, period: int = 14) -> float:
    h, l, c = frame.high.astype(float), frame.low.astype(float), frame.close.astype(float)
    prev = c.shift(1)
    tr = pd.concat([h-l, (h-prev).abs(), (l-prev).abs()], axis=1).max(axis=1)
    value = tr.rolling(period, min_periods=max(5, period // 2)).mean().iloc[-1]
    return float(value) if pd.notna(value) else float((h-l).tail(14).mean())


def scan_structure(candles: pd.DataFrame, window: int = 24) -> dict:
    """Detect a compact sideways range, its early directional pressure and close-confirmed break."""
    required = {"open", "high", "low", "close"}
    if candles is None or len(candles) < max(window, 20) or not required.issubset(candles.columns):
        return {"status": "WAITING", "direction": None, "range_low": None, "range_high": None,
                "detail": "Waiting for enough candles", "swings": 0}
    f = candles.tail(window + 2).copy().reset_index(drop=True)
    closed = f.iloc[:-1] if bool(f.iloc[-1].get("isOpen", False)) else f
    if len(closed) < window:
        return {"status": "WAITING", "direction": None, "range_low": None, "range_high": None,
                "detail": "Waiting for closed candles", "swings": 0}
    # Build the candidate range from candles before the latest closed candle.
    # The latest closed candle is then tested against that frozen range.
    base = closed.iloc[:-1].tail(window)
    test_bar = closed.iloc[-1]
    if len(base) < window:
        return {"status": "WAITING", "direction": None, "range_low": None, "range_high": None,
                "detail": "Waiting for range history", "swings": 0}
    hi, lo = float(base.high.max()), float(base.low.min())
    width = hi - lo
    atr = _atr(closed)
    if not np.isfinite(atr) or atr <= 0 or width <= 0:
        return {"status": "WAITING", "direction": None, "range_low": lo, "range_high": hi,
                "detail": "Insufficient volatility data", "swings": 0}
    # A compact range relative to recent volatility, with multiple alternating swing turns.
    highs = base.high.to_numpy(dtype=float)
    lows = base.low.to_numpy(dtype=float)
    pivot_highs = [i for i in range(1, len(base)-1) if highs[i] >= highs[i-1] and highs[i] > highs[i+1]]
    pivot_lows = [i for i in range(1, len(base)-1) if lows[i] <= lows[i-1] and lows[i] < lows[i+1]]
    swings = len(pivot_highs) + len(pivot_lows)
    compact = width / atr <= 8.0
    setup = compact and swings >= 4
    close = float(test_bar.close)
    location = (close - lo) / width
    # Directional pressure requires repeated swing progression plus close location confirmation.
    bearish_progress = len(pivot_highs) >= 3 and len(pivot_lows) >= 2
    bullish_progress = len(pivot_lows) >= 3 and len(pivot_highs) >= 2
    bearish_slope = bearish_progress and np.polyfit(pivot_highs[-3:], highs[pivot_highs[-3:]], 1)[0] < 0
    bullish_slope = bullish_progress and np.polyfit(pivot_lows[-3:], lows[pivot_lows[-3:]], 1)[0] > 0
    direction = None
    if setup and bearish_slope and location < 0.48:
        direction = "SHORT"
    elif setup and bullish_slope and location > 0.52:
        direction = "LONG"
    # Breakout confirmation uses the latest fully closed candle, never the forming candle.
    if close > hi:
        status, direction, detail = "CONFIRMED BREAKOUT", "LONG", "A closed candle finished above the prior range"
    elif close < lo:
        status, direction, detail = "CONFIRMED BREAKDOWN", "SHORT", "A closed candle finished below the prior range"
    elif close >= hi - 0.12 * atr:
        status, direction, detail = "BREAKOUT WATCH", "LONG", "Price is testing the range ceiling; close confirmation pending"
    elif close <= lo + 0.12 * atr:
        status, direction, detail = "BREAKDOWN WATCH", "SHORT", "Price is testing the range floor; close confirmation pending"
    elif direction:
        status, detail = f"EARLY {direction}", "Directional pressure inside the developing range"
    elif setup:
        status, detail = "SETUP", "Sideways range and alternating swings detected"
    else:
        status, detail = "WAITING", "No sufficiently compact swing range yet"
    return {"status": status, "direction": direction, "range_low": lo, "range_high": hi,
            "range_width_atr": round(width / atr, 2), "swings": swings,
            "detail": detail, "last_closed": close}


def classify_breakout(candles: pd.DataFrame, range_low: float, range_high: float) -> str | None:
    """Return confirmed direction only when the last candle is closed beyond the range."""
    if candles is None or candles.empty:
        return None
    row = candles.iloc[-1]
    if bool(row.get("isOpen", False)):
        return None
    close = float(row.close)
    if close > range_high:
        return "LONG"
    if close < range_low:
        return "SHORT"
    return None
