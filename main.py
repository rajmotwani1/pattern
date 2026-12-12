"""Small command-line entry point for validating the Bart engine locally."""
from __future__ import annotations
import argparse
import pandas as pd
from bart_engine import BartSettings, detect_bart_patterns


def main() -> None:
    parser = argparse.ArgumentParser(description="Bart Pattern Pro signal detector")
    parser.add_argument("csv", help="CSV containing timestamp, open, high, low, close")
    parser.add_argument("--symbol", default="UNKNOWN")
    parser.add_argument("--timeframe", default="15m")
    parser.add_argument("--lookback", type=int, default=25)
    parser.add_argument("--sensitivity", type=float, default=1.0)
    parser.add_argument("--threshold", type=float, default=2.0)
    args = parser.parse_args()
    candles = pd.read_csv(args.csv)
    if "timestamp" in candles.columns:
        candles["timestamp"] = pd.to_datetime(candles["timestamp"], utc=True)
        candles = candles.set_index("timestamp", drop=False)
    settings = BartSettings(median_lookback=args.lookback,
                            sensitivity=args.sensitivity,
                            range_to_edges_threshold=args.threshold)
    signals = detect_bart_patterns(candles, settings)
    if signals.empty:
        print(f"No Bart patterns found for {args.symbol} ({args.timeframe}).")
        return
    signals.insert(0, "timeframe", args.timeframe)
    signals.insert(0, "symbol", args.symbol)
    print(signals.to_string(index=False))


if __name__ == "__main__":
    main()
