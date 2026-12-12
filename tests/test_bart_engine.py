import numpy as np
import pandas as pd
import pytest

from bart_engine import BartSettings, _wilder_atr, detect_bart_patterns, latest_signal


def sample_candles(n=500):
    rng = np.random.default_rng(7)
    close = 100 + np.cumsum(rng.normal(0, 1.2, n))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0.1, 1.0, n)
    low = np.minimum(open_, close) - rng.uniform(0.1, 1.0, n)
    index = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close},
        index=index,
    )


def test_default_settings_match_source_script():
    cfg = BartSettings()
    assert cfg.median_lookback == 25
    assert cfg.atr_length == 100
    assert cfg.sensitivity == 1.0
    assert cfg.range_to_edges_threshold == 2.0
    assert cfg.invert is False
    assert cfg.mode == "Bartify"


def test_reject_invalid_settings():
    with pytest.raises(ValueError):
        BartSettings(median_lookback=1)
    with pytest.raises(ValueError):
        BartSettings(sensitivity=-1)


def test_detector_returns_stable_schema():
    result = detect_bart_patterns(sample_candles())
    expected = {
        "bar_index", "timestamp", "direction", "state", "detection_close",
        "pivot_close", "pattern_low", "pattern_high", "pattern_range",
        "edge_distance", "inverted", "mode",
    }
    assert set(result.columns) == expected
    assert set(result["direction"].unique()).issubset({"BULLISH", "BEARISH"})


def test_empty_input_returns_empty_events():
    empty = pd.DataFrame(columns=["open", "high", "low", "close"])
    assert detect_bart_patterns(empty).empty


def test_missing_ohlc_is_rejected():
    with pytest.raises(ValueError):
        detect_bart_patterns(pd.DataFrame({"close": [1, 2, 3]}))


def test_atr_has_no_value_before_seed_window():
    frame = sample_candles(120)
    atr = _wilder_atr(frame, 100)
    assert atr.iloc[:99].isna().all()
    assert np.isfinite(atr.iloc[99])


def test_latest_signal_is_none_or_dictionary():
    value = latest_signal(sample_candles())
    assert value is None or isinstance(value, dict)
