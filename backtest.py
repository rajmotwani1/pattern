"""Historical signal extraction and post-signal excursion statistics."""
from __future__ import annotations
import pandas as pd
from bart_engine import BartSettings, detect_bart_patterns


def run_backtest(candles: pd.DataFrame, settings: BartSettings | None = None) -> pd.DataFrame:
    """Detect all historical events in the supplied candle history."""
    return detect_bart_patterns(candles, settings)


def add_forward_excursions(candles: pd.DataFrame, signals: pd.DataFrame,
                           horizons: tuple[int, ...] = (1, 3, 5, 10, 20)) -> pd.DataFrame:
    """Add maximum favourable/adverse percentage movement after confirmation.

    These are diagnostics, not trade returns: no entry fill, costs, stop, or exit
    is assumed. Signal timestamps identify the confirmation candle.
    """
    if signals.empty:
        return signals.copy()
    required = {"high", "low", "close"}
    if not required.issubset(candles.columns):
        raise ValueError("candles must contain high, low and close columns")
    frame = candles.reset_index(drop=True)
    rows = []
    for _, signal in signals.iterrows():
        stamp = signal["timestamp"]
        if "timestamp" in candles.columns:
            matches = candles.index[candles["timestamp"] == stamp]
            pos = int(candles.index.get_loc(matches[-1])) if len(matches) else int(signal["bar_index"])
        else:
            try:
                pos = int(candles.index.get_loc(stamp))
            except (KeyError, TypeError):
                pos = int(signal["bar_index"])
        entry = float(signal["detection_close"])
        future = {}
        for horizon in horizons:
            window = frame.iloc[pos + 1:pos + 1 + horizon]
            if window.empty or entry == 0:
                future[f"mfe_{horizon}"] = None
                future[f"mae_{horizon}"] = None
            elif signal["direction"] == "BULLISH":
                future[f"mfe_{horizon}"] = (float(window.high.max()) / entry - 1) * 100
                future[f"mae_{horizon}"] = (float(window.low.min()) / entry - 1) * 100
            else:
                future[f"mfe_{horizon}"] = (1 - float(window.low.min()) / entry) * 100
                future[f"mae_{horizon}"] = (1 - float(window.high.max()) / entry) * 100
        rows.append(future)
    return pd.concat([signals.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
