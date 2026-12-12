# Market Structure Scanner

A live market-structure dashboard with early range setup, early directional pressure and breakout monitoring.

## Streamlit deployment
Set **Main file path** to `live_app.py`.

## Markets
- BTCUSDT, ETHUSDT, SOLUSDT on Bybit USDT Linear Perpetual candles, using the same public Kline endpoint and User-Agent header as the existing BLUE WHALE PRO scanner.
- Binance USD-M Perpetual is a secondary fallback only.
- XAUUSD and selected Forex pairs through Biquote's indicative MT5 feed.
- 15m, 30m, 45m, 1h, 4h, 6h, 1d. 45m and 6h are aggregated from smaller candles where needed.

## Alert stages
- SETUP: compact range with multiple alternating swing turns.
- EARLY LONG / EARLY SHORT: provisional pressure from swing progression and range location.
- BREAKOUT WATCH / BREAKDOWN WATCH: price is testing a range edge; close confirmation is pending.
- CONFIRMED BREAKOUT / CONFIRMED BREAKDOWN: a fully closed candle finishes outside the prior range.
- The current implementation is a live dashboard scanner with 15-second refresh. Browser sound, durable multi-symbol alert history, push notifications and historical one-year backtests are not yet implemented.

## Data integrity
- Crypto Perpetual provider order: Bybit USDT Linear, Gate.io USDT Perpetual, then Binance USD-M. Gate.io is an independent third provider using its documented public futures candlestick endpoint.
- Biquote provides indicative MT5-sourced prices and OHLC candles for Gold/Forex. These are not exchange-official quotes and may differ from a user's broker.
- The scanner shows provider and candle timestamp. Early structure signals are heuristic and provisional; they do not predict or guarantee a breakout.

## Run locally
```bash
pip install -r requirements.txt
streamlit run live_app.py
```
