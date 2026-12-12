"""Live multi-market range and early-direction scanner."""
from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from early_patterns import scan_structure

st.set_page_config(page_title="Market Structure Scanner", page_icon="📡", layout="wide")
st.title("📡 Market Structure Scanner")
st.caption("Live range setup · Early directional pressure · Confirmed breakout")
st.warning("Early signals are provisional structure readings, not guaranteed predictions. A range can break either way.")

CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
FX = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
METALS = ["XAUUSD"]
BQI = "https://biquote.io/api"
BINANCE = "https://fapi.binance.com/fapi/v1/klines"

@st.cache_data(ttl=12, show_spinner=False)
def fetch_biquote(symbol: str, interval: str):
    r = requests.get(f"{BQI}/{symbol}/ohlc", params={"interval": interval, "limit": 300}, timeout=15)
    r.raise_for_status()
    payload = r.json()
    bars = payload.get("bars", []) if isinstance(payload, dict) else payload
    if not bars:
        raise RuntimeError("No OHLC bars returned")
    df = pd.DataFrame(bars).rename(columns={"openTime":"timestamp", "tickVolume":"volume"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    for c in ["open","high","low","close"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "isOpen" not in df.columns:
        df["isOpen"] = False
    if "volume" not in df.columns:
        df["volume"] = 0
    return df.dropna(subset=["open","high","low","close"]).sort_values("timestamp").reset_index(drop=True)

def _normalize_perp_rows(rows, source):
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"{source} returned no candles")
    df = pd.DataFrame(rows, columns=["open_ms","open","high","low","close","volume","extra"])
    df["timestamp"] = pd.to_datetime(pd.to_numeric(df.open_ms), unit="ms", utc=True)
    for c in ["open","high","low","close","volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["timestamp","open","high","low","close"]).sort_values("timestamp").reset_index(drop=True)
    # The newest candle is still forming until its interval has elapsed.
    interval_mins = {"15m":15,"30m":30,"1h":60,"4h":240,"6h":360,"1d":1440}
    mins = interval_mins.get(source.split("|")[-1], 30)
    df["isOpen"] = False
    if not df.empty:
        df.loc[df.index[-1], "isOpen"] = pd.Timestamp.now(tz="UTC") < df.timestamp.iloc[-1] + pd.Timedelta(minutes=mins)
    return df[["timestamp","open","high","low","close","volume","isOpen"]]

@st.cache_data(ttl=8, show_spinner=False)
def fetch_perp(symbol: str, interval: str):
    """Use the same Bybit linear perpetual feed pattern as the working BLUE WHALE PRO scanner."""
    errors = []
    bybit_interval = {"15m":"15","30m":"30","1h":"60","4h":"240","6h":"360","1d":"D"}.get(interval)
    if bybit_interval is None:
        raise ValueError(f"Unsupported perpetual interval: {interval}")
    try:
        response = requests.get(
            "https://api.bybit.com/v5/market/kline",
            params={"category":"linear","symbol":symbol,"interval":bybit_interval,"limit":300},
            headers={"User-Agent":"Mozilla/5.0 BLUE-WHALE-PRO"},
            timeout=20
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("retCode") != 0:
            raise RuntimeError(f"Bybit API: {payload.get('retMsg', 'Unknown API error')}")
        rows = payload.get("result", {}).get("list", [])
        if not rows:
            raise RuntimeError("Bybit returned no candle data for this symbol/interval.")
        # Bybit returns newest-first; normalize to chronological order.
        rows = list(reversed(rows))
        frame = _normalize_perp_rows(rows, f"Bybit|{interval}")
        return frame, "Bybit USDT Linear Perpetual (BLUE WHALE data feed)"
    except Exception as exc:
        errors.append(f"Bybit: {exc}")

    # Gate.io public USDT perpetual futures is an independent third provider.
    gate_interval = {"15m":"15m","30m":"30m","1h":"1h","4h":"4h","1d":"1d"}.get(interval)
    if gate_interval:
        for host in ["https://api.gateio.ws", "https://fx-api.gateio.ws"]:
            try:
                response = requests.get(
                    host + "/api/v4/futures/usdt/candlesticks",
                    params={"contract":symbol.replace("USDT","_USDT"),"interval":gate_interval,"limit":300},
                    headers={"Accept":"application/json","User-Agent":"Mozilla/5.0 Market-Structure-Scanner"},
                    timeout=20
                )
                response.raise_for_status()
                rows = response.json()
                if not isinstance(rows, list) or not rows:
                    raise RuntimeError("Gate.io returned no futures candles")
                frame = pd.DataFrame(rows)
                frame["timestamp"] = pd.to_datetime(pd.to_numeric(frame["t"]), unit="s", utc=True)
                for col in ["o","h","l","c","v"]:
                    frame[col] = pd.to_numeric(frame[col], errors="coerce")
                frame = frame.rename(columns={"o":"open","h":"high","l":"low","c":"close","v":"volume"})
                frame = frame.sort_values("timestamp").dropna(subset=["open","high","low","close"]).reset_index(drop=True)
                mins = {"15m":15,"30m":30,"1h":60,"4h":240,"1d":1440}[interval]
                frame["isOpen"] = False
                if not frame.empty:
                    frame.loc[frame.index[-1],"isOpen"] = pd.Timestamp.now(tz="UTC") < frame.timestamp.iloc[-1] + pd.Timedelta(minutes=mins)
                return frame[["timestamp","open","high","low","close","volume","isOpen"]], "Gate.io USDT Perpetual (third provider)"
            except Exception as exc:
                errors.append(f"Gate.io {host}: {exc}")

    # Binance USD-M is retained as the final provider.
    try:
        r = requests.get(BINANCE, params={"symbol":symbol,"interval":interval,"limit":300},
                         headers={"User-Agent":"Mozilla/5.0 Market-Structure-Scanner"}, timeout=15)
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list) or not rows:
            raise RuntimeError("No Binance USD-M candles returned")
        compact = [[row[0],row[1],row[2],row[3],row[4],row[5],row[6]] for row in rows]
        frame = _normalize_perp_rows(compact, f"Binance|{interval}")
        return frame, "Binance USD-M Perpetual (secondary fallback)"
    except Exception as exc:
        errors.append(f"Binance: {exc}")
    raise RuntimeError("Both perpetual providers failed. " + " | ".join(errors))

def resample_ohlc(df, rule):
    x = df.set_index("timestamp").resample(rule, label="left", closed="left").agg(
        {"open":"first","high":"max","low":"min","close":"last","volume":"sum"})
    x = x.dropna().reset_index()
    if not x.empty:
        minutes = int(pd.Timedelta(rule).total_seconds() // 60)
        end = x["timestamp"].iloc[-1] + pd.Timedelta(minutes=minutes)
        x["isOpen"] = False
        x.loc[x.index[-1], "isOpen"] = pd.Timestamp.now(tz="UTC") < end
    return x

def load_market(market, symbol, tf):
    if market == "Crypto Perpetual":
        if tf == "45m":
            raw, provider = fetch_perp(symbol, "15m")
            return resample_ohlc(raw, "45min"), provider
        if tf == "6h":
            raw, provider = fetch_perp(symbol, "1h")
            return resample_ohlc(raw, "6h"), provider
        return fetch_perp(symbol, tf)
    native = {"15m":"15m","30m":"30m","45m":"15m","1h":"1h","4h":"4h","6h":"1h","1d":"1d"}[tf]
    df = fetch_biquote(symbol, native)
    if tf == "45m": df = resample_ohlc(df, "45min")
    if tf == "6h": df = resample_ohlc(df, "6h")
    return df, "Biquote MT5 indicative feed"

with st.sidebar:
    st.header("Scanner controls")
    market = st.selectbox("Market", ["Crypto Perpetual", "Gold", "Forex"])
    symbols = CRYPTO if market == "Crypto Perpetual" else METALS if market == "Gold" else FX
    symbol = st.selectbox("Chart instrument", symbols)
    watchlist = st.multiselect("Scan watchlist", symbols, default=symbols)
    timeframe = st.selectbox("Timeframe", ["15m","30m","45m","1h","4h","6h","1d"], index=1)
    auto = st.toggle("Auto refresh (15 sec)", value=True)
    st.caption("Crypto uses perpetual contracts. Gold/Forex use indicative MT5 quotes.")
    st.button("Refresh now", type="primary", use_container_width=True)

@st.fragment(run_every=15 if auto else None)
def live_panel():
    rows, frames, providers, errors = [], {}, {}, {}
    for item in watchlist:
        try:
            candles, provider = load_market(market, item, timeframe)
            if candles.empty:
                raise RuntimeError("No candles returned")
            result = scan_structure(candles)
            frames[item], providers[item] = candles, provider
            latest = candles.iloc[-1]
            rows.append({
                "Instrument": item, "Status": result["status"], "Direction": result.get("direction") or "—",
                "Last price": float(latest.close), "Range low": result.get("range_low"),
                "Range high": result.get("range_high"), "Swings": result.get("swings", 0),
                "Provider": provider, "Candle time (UTC)": pd.to_datetime(latest.timestamp, utc=True).strftime("%d %b %H:%M")
            })
        except Exception as exc:
            errors[item] = str(exc)
            rows.append({"Instrument":item,"Status":"FEED ERROR","Direction":"—","Last price":None,
                         "Range low":None,"Range high":None,"Swings":0,"Provider":"Unavailable","Candle time (UTC)":str(exc)[:70]})
    if rows:
        table = pd.DataFrame(rows)
        st.subheader("Live watchlist")
        st.dataframe(table, use_container_width=True, hide_index=True)
    if errors:
        for item, error in errors.items():
            st.error(f"{item}: {error}")
    if symbol not in frames:
        st.info("Select an available instrument in the watchlist to see its chart.")
        return
    candles = frames[symbol]
    result = scan_structure(candles)
    last_time = pd.to_datetime(candles.iloc[-1].timestamp, utc=True)
    age = max(0, int((pd.Timestamp.now(tz="UTC") - last_time).total_seconds()))
    a,b,c,d = st.columns(4)
    a.metric("Instrument", symbol)
    b.metric("Latest close", f"{float(candles.iloc[-1].close):,.5f}")
    c.metric("Structure", result["status"])
    d.metric("Swing turns", str(result["swings"]))
    st.caption(f"Feed: {providers[symbol]} · Latest candle: {last_time.strftime('%d %b %Y %H:%M UTC')} · Candle age: {age}s")
    if result.get("range_low") is not None:
        x,y,z = st.columns(3)
        x.metric("Range low", f"{result['range_low']:,.5f}")
        y.metric("Range high", f"{result['range_high']:,.5f}")
        z.metric("Range / ATR", str(result.get("range_width_atr","—")))
    if result["status"].startswith("EARLY"):
        st.warning(f"⚠️ {result['status']}: {result['detail']}")
    elif result["status"] in ("SETUP","BREAKOUT WATCH","BREAKDOWN WATCH","CONFIRMED BREAKOUT","CONFIRMED BREAKDOWN"):
        st.info(f"🔎 {result['status']}: {result['detail']}")
    else:
        st.caption(result["detail"])
    chart = go.Figure(go.Candlestick(x=candles.timestamp, open=candles.open, high=candles.high,
                                     low=candles.low, close=candles.close, name=symbol))
    if result.get("range_low") is not None:
        chart.add_hline(y=result["range_low"], line_dash="dot", annotation_text="Prior range low")
        chart.add_hline(y=result["range_high"], line_dash="dot", annotation_text="Prior range high")
    chart.update_layout(height=540, xaxis_rangeslider_visible=False, title=f"{symbol} · {timeframe} · {market}")
    st.plotly_chart(chart, use_container_width=True)
    st.subheader("Selected instrument alert")
    st.write({"Instrument":symbol, "Market":market, "Timeframe":timeframe, "Alert":result["status"],
              "Direction":result.get("direction"), "Price":result.get("last_closed"),
              "Range low":result.get("range_low"), "Range high":result.get("range_high"),
              "Details":result["detail"]})
    st.caption("Early alerts are provisional. Confirmed breakout/breakdown requires a fully closed candle outside the preceding range.")

live_panel()
st.divider()
st.caption("Crypto: Binance USD-M perpetual candles. Gold/Forex: Biquote MT5 indicative quotes, not exchange-official prices. If a provider is blocked or stale, the app reports an error instead of fabricating live data.")
