"""Default watchlists and timeframe definitions for Bart Pattern Pro."""
TIMEFRAMES_MINUTES = {"15m": 15, "30m": 30, "45m": 45, "1h": 60, "4h": 240, "6h": 360, "1d": 1440}
CRYPTO_SPOT_DEFAULTS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
CRYPTO_PERPETUAL_DEFAULTS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
FOREX_DEFAULTS = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"]
METALS_DEFAULTS = ["XAUUSD"]
DEFAULT_MARKET_GROUPS = {
    "crypto_spot": CRYPTO_SPOT_DEFAULTS,
    "crypto_perpetual": CRYPTO_PERPETUAL_DEFAULTS,
    "forex": FOREX_DEFAULTS,
    "metals": METALS_DEFAULTS,
}
DEFAULT_BART_SETTINGS = {
    "median_lookback": 25, "sensitivity": 1.0,
    "range_to_edges_threshold": 2.0, "invert": False,
    "mode": "Bartify", "atr_length": 100,
}
