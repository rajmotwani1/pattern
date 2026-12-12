"""Streamlit UI for Bart Pattern Pro (Binance USD-M perpetual candles)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo
from zipfile import ZipFile
from zipfile import BadZipFile
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

from bart_engine import BartSettings, detect_bart_patterns

IST = ZoneInfo("Asia/Kolkata")
BINANCE_KLINES = "https://fapi.binance.com/fapi/v1/klines"
INTERVALS = {"15m": 15, "30m": 30, "45m": 45, "1h": 60, "4h": 240, "6h": 360, "1d": 1440}
COLUMNS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
           "quote_volume", "trade_count", "taker_buy_base", "taker_buy_quote", "ignore"]


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_binance_vision_day(symbol: str, interval: str, day: str) -> pd.DataFrame:
    """Read one official Binance USD-M Futures daily kline ZIP archive."""
    filename = f"{symbol}-{interval}-{day}.zip"
    url = f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/{interval}/{filename}"
    response = requests.get(url, timeout=30)
    if response.status_code != 200:
        raise RuntimeError(f"Binance historical archive returned HTTP {response.status_code} for {filename}")
    with ZipFile(BytesIO(response.content)) as archive:
        csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not csv_names:
            raise RuntimeError(f"No CSV file found inside {filename}")
        payload = BytesIO(archive.read(csv_names[0]))
        frame = pd.read_csv(payload)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    if "open_time" not in frame.columns:
        payload.seek(0)
        frame = pd.read_csv(payload, header=None, names=COLUMNS)
    frame["timestamp"] = pd.to_datetime(pd.to_numeric(frame["open_time"], errors="coerce"), unit="ms", utc=True, errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame[["timestamp", "open", "high", "low", "close", "volume"]].dropna(subset=["timestamp", "open", "high", "low", "close"])


def fetch_binance_vision_range(symbol: str, interval: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    """Fetch daily public archives over the requested period plus warm-up."""
    first_day = pd.to_datetime(start_ms, unit="ms", utc=True).date()
    last_day = pd.to_datetime(end_ms, unit="ms", utc=True).date()
    days = pd.date_range(first_day, last_day, freq="D")
    frames = [fetch_binance_vision_day(symbol, interval, day.strftime("%Y-%m-%d")) for day in days]
    if not frames:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    return pd.concat(frames, ignore_index=True).drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)


@st.cache_data(ttl=60, show_spinner=False)
def fetch_binance_futures(symbol: str, interval: str, start_ms: int, end_ms: int) -> tuple[pd.DataFrame, str]:
    """Use Futures REST API first; fall back to Binance's public historical ZIP archive."""
    rows = []
    cursor = start_ms
    interval_ms = INTERVALS[interval] * 60_000
    session = requests.Session()
    try:
        while cursor <= end_ms:
            response = session.get(BINANCE_KLINES, params={"symbol": symbol, "interval": interval, "startTime": cursor, "endTime": end_ms, "limit": 1500}, timeout=25)
            if response.status_code != 200:
                raise RuntimeError(f"Binance Futures API returned HTTP {response.status_code}: {response.text[:300]}")
            batch = response.json()
            if not batch:
                break
            rows.extend(batch)
            next_cursor = int(batch[-1][0]) + interval_ms
            if next_cursor <= cursor:
                break
            cursor = next_cursor
            if len(batch) < 1500:
                break
        frame = pd.DataFrame(rows, columns=COLUMNS) if rows else pd.DataFrame(columns=COLUMNS)
        if frame.empty:
            raise RuntimeError("Binance Futures REST API returned no candles.")
        frame["timestamp"] = pd.to_datetime(frame["open_time"], unit="ms", utc=True)
        for col in ["open", "high", "low", "close", "volume"]:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        frame = frame[["timestamp", "open", "high", "low", "close", "volume"]]
        return frame.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True), "Binance USDⓈ-M Futures REST API"
    except Exception as rest_error:
        try:
            archive_frame = fetch_binance_vision_range(symbol, interval, start_ms, end_ms)
            if archive_frame.empty:
                raise RuntimeError("The historical archive returned no candles.")
            return archive_frame, "Binance public USDⓈ-M Futures historical archive"
        except Exception as archive_error:
            raise RuntimeError(f"REST API failed ({rest_error}); public archive fallback also failed ({archive_error}). Upload an OHLC CSV if the archive host is also unavailable.") from archive_error

def load_uploaded_csv(upload) -> pd.DataFrame:
    frame = pd.read_csv(upload)
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    required = {"open", "high", "low", "close"}
    if not required.issubset(frame.columns):
        raise ValueError("CSV must contain open, high, low and close columns.")
    if "timestamp" not in frame.columns:
        raise ValueError("CSV must also contain a timestamp column.")
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"])
    for col in ["open", "high", "low", "close"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame.dropna(subset=["open", "high", "low", "close"]).sort_values("timestamp").reset_index(drop=True)


def make_chart(candles: pd.DataFrame, signals: pd.DataFrame, title: str):
    chart = go.Figure()
    chart.add_trace(go.Candlestick(
        x=candles["timestamp"], open=candles["open"], high=candles["high"],
        low=candles["low"], close=candles["close"], name="BTCUSDT Perpetual",
    ))
    if not signals.empty:
        bullish = signals[signals["direction"] == "BULLISH"]
        bearish = signals[signals["direction"] == "BEARISH"]
        if not bullish.empty:
            chart.add_trace(go.Scatter(
                x=pd.to_datetime(bullish["timestamp"], utc=True), y=bullish["detection_close"],
                mode="markers", name="Bullish Bart (confirmed)",
                marker={"symbol": "triangle-up", "size": 13},
                hovertemplate="Bullish confirmed<br>%{x}<br>Close: %{y}<extra></extra>",
            ))
        if not bearish.empty:
            chart.add_trace(go.Scatter(
                x=pd.to_datetime(bearish["timestamp"], utc=True), y=bearish["detection_close"],
                mode="markers", name="Bearish Bart (confirmed)",
                marker={"symbol": "triangle-down", "size": 13},
                hovertemplate="Bearish confirmed<br>%{x}<br>Close: %{y}<extra></extra>",
            ))
    chart.update_layout(
        title=title, xaxis_title="Candle open time (UTC)",
        yaxis_title="Price (USDT)", xaxis_rangeslider_visible=False,
        height=650, legend_orientation="h",
    )
    return chart


st.set_page_config(page_title="Bart Pattern Pro", page_icon="📊", layout="wide")
st.title("📊 Bart Pattern Pro")
st.caption("Original LuxAlgo Bart detector · Confirmed historical signals · Binance USDⓈ-M perpetual data")

with st.sidebar:
    st.header("Scanner settings")
    symbol = st.selectbox("Perpetual symbol", ["BTCUSDT", "ETHUSDT", "SOLUSDT"], index=0)
    timeframe = st.selectbox("Timeframe", list(INTERVALS), index=1)
    st.markdown("---")
    st.subheader("Historical window (IST)")
    start_date = st.date_input("Start date", value=date(2026, 12, 1))
    start_time = st.time_input("Start time", value=time(7, 30))
    end_date = st.date_input("End date", value=date(2026, 12, 3))
    end_time = st.time_input("End time", value=time(9, 30))
    st.markdown("---")
    st.subheader("Original LuxAlgo inputs")
    lookback = st.number_input("Median lookback", min_value=2, max_value=200, value=25)
    sensitivity = st.number_input("ATR sensitivity", min_value=0.0, max_value=10.0, value=1.0, step=0.1)
    threshold = st.number_input("Range-to-edges threshold", min_value=0.0, max_value=20.0, value=2.0, step=0.1)
    run = st.button("Fetch candles & check patterns", type="primary", use_container_width=True)
    uploaded = st.file_uploader("Or upload OHLC CSV", type=["csv"])

st.info("BTCUSDT on Binance USDⓈ-M Futures is the perpetual market commonly shown as BTCUSDT.P on TradingView. Times in the controls are IST; candle timestamps in the chart are UTC.")

if run or uploaded is not None:
    try:
        start_local = datetime.combine(start_date, start_time).replace(tzinfo=IST)
        end_local = datetime.combine(end_date, end_time).replace(tzinfo=IST)
        if start_local >= end_local:
            st.error("Start date/time must be earlier than end date/time.")
            st.stop()
        interval_ms = INTERVALS[timeframe] * 60_000
        start_ms = int((start_local.astimezone(ZoneInfo("UTC")).timestamp() * 1000)) - 300 * interval_ms
        # Include the candle whose open time equals the selected end time.
        end_ms = int((end_local.astimezone(ZoneInfo("UTC")).timestamp() * 1000)) + interval_ms - 1

        with st.spinner("Loading historical candles and calculating Bart patterns..."):
            if uploaded is not None:
                all_candles = load_uploaded_csv(uploaded)
                source = "Uploaded CSV"
            else:
                all_candles, source = fetch_binance_futures(symbol, timeframe, start_ms, end_ms)

            if all_candles.empty:
                st.warning("No candles returned for this selection.")
                st.stop()
            all_candles["timestamp"] = pd.to_datetime(all_candles["timestamp"], utc=True)
            settings = BartSettings(
                median_lookback=int(lookback),
                sensitivity=float(sensitivity),
                range_to_edges_threshold=float(threshold),
            )
            all_candles = all_candles.sort_values("timestamp").reset_index(drop=True)
            all_signals = detect_bart_patterns(all_candles, settings)

            start_utc = pd.Timestamp(start_local).tz_convert("UTC")
            end_utc = pd.Timestamp(end_local).tz_convert("UTC")
            chart_candles = all_candles[
                (all_candles["timestamp"] >= start_utc) &
                (all_candles["timestamp"] <= end_utc)
            ].copy()
            if not all_signals.empty:
                signal_times = pd.to_datetime(all_signals["timestamp"], utc=True)
                signals = all_signals[(signal_times >= start_utc) & (signal_times <= end_utc)].copy()
            else:
                signals = all_signals

        if chart_candles.empty:
            st.warning("No candles fall inside the selected window. Check the date/time or data source.")
            st.stop()

        expected_warmup = 300
        actual_before = int((all_candles["timestamp"] < start_utc).sum())
        if actual_before < expected_warmup:
            st.warning(f"Only {actual_before} warm-up candles were available before the selected start. Signal matching may differ from TradingView; use a CSV with at least 300 earlier candles for a stronger comparison.")

        bullish_count = int((signals["direction"] == "BULLISH").sum()) if not signals.empty else 0
        bearish_count = int((signals["direction"] == "BEARISH").sum()) if not signals.empty else 0
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Candles in window", f"{len(chart_candles):,}")
        c2.metric("Confirmed Bart patterns", f"{len(signals):,}")
        c3.metric("Bullish", f"{bullish_count:,}")
        c4.metric("Bearish", f"{bearish_count:,}")

        st.caption(f"Data source: {source} · Loaded {len(all_candles):,} candles including warm-up · Settings: median {lookback}, ATR(100) × {sensitivity}, threshold {threshold}")
        st.plotly_chart(make_chart(chart_candles, signals, f"{symbol} Perpetual · {timeframe} · Selected period"), use_container_width=True)

        st.subheader("Confirmed pattern details")
        if signals.empty:
            st.success("No confirmed Bart patterns detected in this period with the selected settings.")
        else:
            display = signals.copy()
            display["confirmation_time_IST"] = pd.to_datetime(display["timestamp"], utc=True).dt.tz_convert("Asia/Kolkata").dt.strftime("%d %b %Y %H:%M")
            cols = ["confirmation_time_IST", "direction", "detection_close", "pivot_close",
                    "pattern_low", "pattern_high", "edge_distance", "bar_index"]
            st.dataframe(display[cols], use_container_width=True, hide_index=True)
            st.download_button("Download detected signals CSV", data=display.to_csv(index=False).encode("utf-8"),
                               file_name=f"{symbol}_{timeframe}_bart_signals.csv", mime="text/csv")
        st.caption("Signal time is the confirmation/detection candle, not the earlier centred pivot candle. These are pattern detections, not trade entries or win-rate results.")
    except Exception as exc:
        message = str(exc)
        st.error(f"Could not complete the scan: {message}")
        if "451" in message or "403" in message:
            st.info("The market-data host may be blocked from the app's server region. Try the CSV upload with Binance Futures historical klines; the detector itself can still be checked.")
else:
    st.warning("Choose the market and period, then click **Fetch candles & check patterns**. The default window is 1 Dec 2026 07:30 to 3 Dec 2026 09:30 IST on 30m.")
    st.markdown("**CSV format:** timestamp, open, high, low, close (volume optional). Include at least 300 candles before the selected start for warm-up.")
