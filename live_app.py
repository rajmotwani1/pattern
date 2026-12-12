"""Live multi-market range and early-direction scanner."""
from __future__ import annotations
from datetime import datetime, timezone
import time
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from early_patterns import scan_structure

st.set_page_config(page_title="Market Structure Scanner", page_icon="📡", layout="wide")
st.title("📡 Market Structure Scanner")
st.caption("Live range setup · Early directional pressure · Confirmed breakout | No indicator branding")
st.warning("Early signals are provisional structure readings, not guaranteed predictions. A range can break either way.")

CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
FX = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
METALS = ["XAUUSD"]
BQI = "https://biquote.io/api"
BINANCE = "https://fapi.binance.com/fapi/v1/klines"
BASE_INTERVALS = {"15m":"15m", "30m":"30m", "1h":"1h", "4h":"4h", "1d":"1d"}

@st.cache_data(ttl=12, show_spinner=False)
def fetch_biquote(symbol: str, interval: str):
    r = requests.get(f"{BQI}/{symbol}/ohlc", params={"interval": interval, "limit": 300}, timeout=15)
    r.raise_for_status()
    payload = r.json()
    bars = payload.get("bars", payload if isinstance(payload, list) else [])
    if not bars:
        raise RuntimeError("No OHLC bars returned")
    df = pd.DataFrame(bars)
    df = df.rename(columns={"openTime":"timestamp", "tickVolume":"volume"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    for c in ["open","high","low","close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["isOpen"] = df.get("isOpen", False)
    return df.dropna(subset=["open","high","low","close"]).sort_values("timestamp").reset_index(drop=True)

@st.cache_data(ttl=8, show_spinner=False)
def fetch_perp(symbol: str, interval: str):
    r = requests.get(BINANCE, params={"symbol":symbol,"interval":interval,"limit":300}, timeout=15)
    r.raise_for_status()
    rows = r.json()
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("No Binance perpetual candles returned")
    df = pd.DataFrame(rows, columns=["open_ms","open","high","low","close","volume","close_ms","qv","trades","tb","tq","ignore"])
    df["timestamp"] = pd.to_datetime(df.open_ms, unit="ms", utc=True)
    for c in ["open","high","low","close","volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["isOpen"] = pd.Timestamp.now(tz="UTC") < pd.to_datetime(df.close_ms, unit="ms", utc=True)
    return df[["timestamp","open","high","low","close","volume","isOpen"]]

def resample_ohlc(df, rule):
    x = df.set_index("timestamp").resample(rule, label="left", closed="left").agg(
        {"open":"first","high":"max","low":"min","close":"last","volume":"sum"})
    x = x.dropna().reset_index()
    if not x.empty:
        bucket_minutes = int(pd.Timedelta(rule).total_seconds() // 60)
        bucket_end = x["timestamp"].iloc[-1] + pd.Timedelta(minutes=bucket_minutes)
        x["isOpen"] = False
        x.loc[x.index[-1], "isOpen"] = pd.Timestamp.now(tz="UTC") < bucket_end
    return x

def load_market(market, symbol, tf):
    if market == "Crypto Perpetual":
        if tf == "45m":
            raw = fetch_perp(symbol, "15m")
            return resample_ohlc(raw, "45min"), "Binance USD-M Perpetual"
        if tf == "6h":
            raw = fetch_perp(symbol, "1h")
            return resample_ohlc(raw, "6h"), "Binance USD-M Perpetual"
        return fetch_perp(symbol, tf), "Binance USD-M Perpetual"
    native = {"15m":"15m","30m":"30m","45m":"15m","1h":"1h","4h":"4h","6h":"1h","1d":"1d"}[tf]
    df = fetch_biquote(symbol, native)
    if tf == "45m": df = resample_ohlc(df, "45min")
    if tf == "6h": df = resample_ohlc(df, "6h")
    return df, "Biquote MT5 indicative feed"

with st.sidebar:
    st.header("Scanner controls")
    market = st.selectbox("Market", ["Crypto Perpetual", "Gold", "Forex"])
    symbols = CRYPTO if market == "Crypto Perpetual" else METALS if market == "Gold" else FX
    symbol = st.selectbox("Instrument", symbols)
    timeframe = st.selectbox("Timeframe", ["15m","30m","45m","1h","4h","6h","1d"], index=1)
    auto = st.toggle("Auto refresh (15 sec)", value=True)
    st.caption("Crypto symbols are perpetual contracts. Gold/Forex quotes are indicative MT5 feed prices.")
    scan_now = st.button("Refresh now", type="primary", use_container_width=True)

@st.fragment(run_every=15 if auto else None)
def live_panel():
    try:
        with st.spinner("Fetching latest market candles…"):
            candles, provider = load_market(market, symbol, timeframe)
        result = scan_structure(candles)
        last_time = pd.to_datetime(candles.iloc[-1].timestamp, utc=True)
        stale_seconds = max(0, (pd.Timestamp.now(tz="UTC") - last_time).total_seconds())
        a,b,c,d = st.columns(4)
        a.metric("Instrument", symbol)
        b.metric("Latest close", f"{float(candles.iloc[-1].close):,.5f}")
        c.metric("Structure", result["status"])
        d.metric("Swing turns", str(result["swings"]))
        st.caption(f"Feed: {provider} · Latest candle: {last_time.strftime('%d %b %Y %H:%M UTC')} · Candle age: {int(stale_seconds)} sec")
        if result.get("range_low") is not None:
            x,y,z = st.columns(3)
            x.metric("Range low", f"{result['range_low']:,.5f}")
            y.metric("Range high", f"{result['range_high']:,.5f}")
            z.metric("Range / ATR", str(result.get("range_width_atr","—")))
        status = result["status"]
        if status.startswith("EARLY"):
            st.warning(f"⚠️ {status}: {result['detail']}")
        elif status in ("SETUP","BREAKOUT WATCH","BREAKDOWN WATCH"):
            st.info(f"🔎 {status}: {result['detail']}")
        else:
            st.success(f"Monitoring: {result['detail']}")
        chart = go.Figure(go.Candlestick(x=candles.timestamp, open=candles.open, high=candles.high,
                                         low=candles.low, close=candles.close, name=symbol))
        if result.get("range_low") is not None:
            chart.add_hline(y=result["range_low"], line_dash="dot", annotation_text="Range low")
            chart.add_hline(y=result["range_high"], line_dash="dot", annotation_text="Range high")
        chart.update_layout(height=540, xaxis_rangeslider_visible=False, title=f"{symbol} · {timeframe} · {market}")
        st.plotly_chart(chart, use_container_width=True)
        st.subheader("Latest alert")
        st.write({"Instrument":symbol, "Market":market, "Timeframe":timeframe,
                  "Alert":status, "Direction":result.get("direction"),
                  "Price":result.get("last_closed"), "Range low":result.get("range_low"),
                  "Range high":result.get("range_high"), "Details":result["detail"]})
        st.caption("The scanner evaluates candle structure. Early alerts can change; confirmed breakout requires a fully closed candle outside the range.")
    except Exception as exc:
        st.error(f"Feed unavailable: {exc}")
        st.info("No synthetic or cached live price is shown. Check provider availability and retry.")

live_panel()
st.divider()
st.caption("Data note: Binance USD-M candles are perpetual market data. Gold/Forex use indicative MT5 quotes and are not exchange-official prices.")
