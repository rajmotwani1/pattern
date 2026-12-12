"""Python port of the supplied LuxAlgo Bart Pattern Detector (Pine Script v5).

Keeps the source script's defaults and signal rules: median lookback, ATR(100)
edge detection, edge-distance threshold, centred sample points, and the
original/inverted transition condition. This detects chart patterns; it does
not place trades or define exits.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Literal, Optional
import numpy as np
import pandas as pd

Mode = Literal["Simple", "Bartify"]


@dataclass(frozen=True)
class BartSettings:
    median_lookback: int = 25
    sensitivity: float = 1.0
    range_to_edges_threshold: float = 2.0
    invert: bool = False
    mode: Mode = "Bartify"
    atr_length: int = 100

    def __post_init__(self) -> None:
        if self.median_lookback < 2:
            raise ValueError("median_lookback must be at least 2")
        if self.atr_length < 2:
            raise ValueError("atr_length must be at least 2")
        if self.sensitivity < 0:
            raise ValueError("sensitivity cannot be negative")
        if self.range_to_edges_threshold < 0:
            raise ValueError("range_to_edges_threshold cannot be negative")
        if self.mode not in ("Simple", "Bartify"):
            raise ValueError("mode must be 'Simple' or 'Bartify'")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BartSignal:
    bar_index: int
    timestamp: object
    direction: Literal["BULLISH", "BEARISH"]
    state: int
    detection_close: float
    pivot_close: float
    pattern_low: float
    pattern_high: float
    pattern_range: float
    edge_distance: float
    inverted: bool
    mode: str

    def to_dict(self) -> dict:
        return asdict(self)


def _wilder_atr(frame: pd.DataFrame, length: int) -> pd.Series:
    """ATR using TradingView ta.atr's True Range + Wilder RMA initialization."""
    high = frame["high"].astype(float)
    low = frame["low"].astype(float)
    close = frame["close"].astype(float)
    previous_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()],
        axis=1,
    ).max(axis=1, skipna=True)

    values = true_range.to_numpy(dtype=float)
    result = np.full(len(values), np.nan, dtype=float)
    valid = np.flatnonzero(np.isfinite(values))
    if len(valid) < length:
        return pd.Series(result, index=frame.index, name="atr")

    seed_end = int(valid[length - 1])
    seed_start = int(valid[0])
    result[seed_end] = float(np.mean(values[seed_start:seed_end + 1]))
    for i in range(seed_end + 1, len(values)):
        if np.isfinite(values[i]) and np.isfinite(result[i - 1]):
            result[i] = (result[i - 1] * (length - 1) + values[i]) / length
    return pd.Series(result, index=frame.index, name="atr")


def _linear_median(series: pd.Series, length: int) -> pd.Series:
    """50th percentile with linear interpolation, matching Pine's percentile call."""
    return series.rolling(length, min_periods=length).quantile(0.5, interpolation="linear")


def detect_bart_patterns(candles: pd.DataFrame,
                         settings: Optional[BartSettings] = None) -> pd.DataFrame:
    """Return Bart pattern events from chronological OHLC candles.

    Required columns: open, high, low, close. A datetime index is recommended.
    Input should be oldest-to-newest. If a timestamp column exists it is used;
    otherwise the DataFrame index is retained as the event timestamp.
    """
    cfg = settings or BartSettings()
    columns = list(BartSignal.__dataclass_fields__.keys())
    required = {"open", "high", "low", "close"}
    missing = required.difference(candles.columns)
    if missing:
        raise ValueError(f"Missing OHLC columns: {sorted(missing)}")
    if candles.empty:
        return pd.DataFrame(columns=columns)

    frame = candles.copy()
    for column in required:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["open", "high", "low", "close"])
    if frame.empty:
        return pd.DataFrame(columns=columns)
    if not frame.index.is_monotonic_increasing:
        frame = frame.sort_index()

    close = frame["close"]
    median = _linear_median(close, cfg.median_lookback)
    median_change = median.diff()
    atr = _wilder_atr(frame, cfg.atr_length) * cfg.sensitivity
    half = cfg.median_lookback // 2
    pivot_close = close.shift(half)
    pivot_index = pd.Series(np.arange(len(frame)), index=frame.index).shift(half)
    timestamps = (frame["timestamp"] if "timestamp" in frame.columns
                  else pd.Series(frame.index, index=frame.index))

    samples: list[float] = []
    edge_moves: list[float] = []
    state = 0
    previous_state = 0
    events: list[BartSignal] = []

    for pos in range(len(frame)):
        change = median_change.iloc[pos]
        atr_value = atr.iloc[pos]
        current_close = float(close.iloc[pos])

        if pd.notna(change) and pd.notna(atr_value):
            if change > atr_value:
                state = 1
            elif change < -atr_value:
                state = 0
            else:
                state = previous_state

            edge = change > atr_value or change < -atr_value
            if edge:
                edge_moves.insert(0, float(abs(change)))

            condition = (state != previous_state) if cfg.invert else (state < previous_state)
            if condition and samples and len(edge_moves) >= 2:
                sample_range = max(samples) - min(samples)
                denominator = edge_moves[0] + edge_moves[1]
                distance = sample_range / denominator if denominator > 0 else np.inf
                pivot = pivot_close.iloc[pos]
                pivot_bar = pivot_index.iloc[pos]

                if (pd.notna(pivot) and pd.notna(pivot_bar)
                        and distance < cfg.range_to_edges_threshold):
                    is_extreme = (
                        (state == 0 and float(pivot) < min(samples))
                        or (state == 1 and float(pivot) > max(samples))
                    )
                    if is_extreme:
                        low_value = float(min(samples))
                        high_value = float(max(samples))
                        events.append(BartSignal(
                            bar_index=int(pivot_bar),
                            timestamp=timestamps.iloc[pos],
                            direction="BULLISH" if state == 1 else "BEARISH",
                            state=state,
                            detection_close=current_close,
                            pivot_close=float(pivot),
                            pattern_low=low_value,
                            pattern_high=high_value,
                            pattern_range=high_value - low_value,
                            edge_distance=float(distance),
                            inverted=cfg.invert,
                            mode=cfg.mode,
                        ))

            if edge:
                samples.clear()

        # Pine appends close[median_lookback / 2] after the edge logic.
        pivot = pivot_close.iloc[pos]
        if pd.notna(pivot):
            samples.append(float(pivot))
        previous_state = state

    return pd.DataFrame([event.to_dict() for event in events], columns=columns)


def latest_signal(candles: pd.DataFrame,
                  settings: Optional[BartSettings] = None) -> Optional[dict]:
    """Return the latest detected event for a dashboard, or None."""
    events = detect_bart_patterns(candles, settings)
    if events.empty:
        return None
    return events.iloc[-1].to_dict()
