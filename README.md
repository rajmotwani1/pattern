# Bart Pattern Pro

A Python detection and research engine based on the LuxAlgo Bart Pattern Detector Pine Script v5 supplied for this project.

## Current scope

- Original Bart pattern rules and default inputs are represented in `bart_engine.py`.
- Configurable median lookback, ATR sensitivity, edge threshold, inverted mode, and visual mode metadata.
- Historical event extraction and forward excursion diagnostics.
- Alert event schema with stable IDs and in-process de-duplication.
- Default market groups and requested timeframes in `config.py`.
- Streamlit historical-check UI in `streamlit_app.py`, using Binance USDⓈ-M Futures klines for perpetual crypto symbols.

## Streamlit deployment

In Streamlit Community Cloud, set **Main file path** to:

    streamlit_app.py

Do not use `main.py` as the Streamlit entry point; it is a command-line CSV utility and requires a CSV argument.

The app defaults to BTCUSDT perpetual, 30m, 1 Dec 2026 07:30 to 3 Dec 2026 09:30 IST. It fetches 300 warm-up candles before the selected window, detects confirmed patterns, and plots the selected candles. Binance API access can vary by server region; an OHLC CSV upload is provided as a fallback.

## Original detector defaults

| Setting | Default |
| --- | ---: |
| Median lookback | 25 |
| ATR length | 100 |
| Edge sensitivity | 1.0 |
| Range-to-edges threshold | 2.0 |
| Inverted patterns | Off |
| Display mode | Bartify |

The detector returns the common pattern event. The Pine script's box and zig-zag drawing are chart-rendering concerns and are not part of the Python signal engine.

## Install

    python -m venv .venv
    # Windows: .venv\\Scripts\\activate
    # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt

## Input data

CSV files must contain timestamp, open, high, low, close. Candles must be chronological (oldest first). A timestamp column is recommended.

## Run CLI locally

    python main.py candles.csv --symbol BTCUSDT --timeframe 30m

## Run Streamlit locally

    streamlit run streamlit_app.py

## Use detector as a library

    import pandas as pd
    from bart_engine import BartSettings, detect_bart_patterns

    candles = pd.read_csv("candles.csv")
    signals = detect_bart_patterns(candles, BartSettings())
    print(signals)

## Important signal semantics

- The original Pine script has a centred sample using close[median_lookback / 2]. The event is only known after subsequent bars satisfy the edge-transition condition.
- A live, still-forming candle can change before it closes. Early alerts must therefore be treated as provisional and may be updated or cancelled.
- Confirmed alerts should be generated from closed candles. Historical backtests should use confirmed events to avoid treating future information as available at the pivot candle.
- No stop-loss, target, trade outcome, or win rate is assumed. Excursion metrics are descriptive only.

## Planned integrations

1. Public crypto spot and perpetual market data adapters beyond the historical-check screen.
2. Validated XAUUSD and forex quote providers.
3. Timeframe aggregation, including 45-minute candles where not native.
4. Live scanner orchestration and early/confirmed alert lifecycle.
5. Persistent signal history and dashboard/browser sound integration.
6. One-year backtest, last-three-days, previous-day, and today's views.

Free data availability, symbol coverage, rate limits, and historical depth vary by provider. The app must show the provider and last-update time for each feed rather than claiming all instruments are real-time.
