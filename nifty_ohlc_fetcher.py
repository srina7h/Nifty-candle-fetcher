#!/usr/bin/env python3
"""
Interactive downloader for NSE/TradingView intraday OHLC data.

Primary source:
- TradingView via the `tvDatafeed` package, because NSE's public
  website does not provide a dependable free historical intraday API by year.

What it does:
- Prompts for source, symbols, from year, to year, and interval minutes
- Downloads data for NSE symbols
- Supports intervals: 1, 5, 10, 15, 30, 45, 60 minutes, and D (daily)
- Builds 10-minute candles by resampling 5-minute candles
- Saves one CSV per symbol under ./output

Limitation:
- TradingView's free API returns at most ~5000 bars per request.
  For 5-min candles that is roughly 3 months of trading data.
  Requesting a longer date range will only return the most recent data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pandas as pd
from tvDatafeed import Interval, TvDatafeed


SUPPORTED_INTERVALS = (1, 5, 10, 15, 30, 45, 60, "D")
MAX_BARS = 5000  # Hard limit of the TvDatafeed API
OUTPUT_DIR = Path("output")


@dataclass
class UserInput:
    source: str
    exchange: str
    symbols: list[str]
    from_year: int
    to_year: int
    interval: int | str  # minutes (int) or "D" for daily


INTERVAL_MAP = {
    1: Interval.in_1_minute,
    5: Interval.in_5_minute,
    15: Interval.in_15_minute,
    30: Interval.in_30_minute,
    45: Interval.in_45_minute,
    60: Interval.in_1_hour,
    "D": Interval.in_daily,
}


def prompt_non_empty(message: str, default: str | None = None) -> str:
    while True:
        prompt = f"{message} [{default}]: " if default else f"{message}: "
        value = input(prompt).strip()
        if value:
            return value
        if default is not None:
            return default
        print("Please enter a value.")


def prompt_year(message: str, default: int | None = None) -> int:
    while True:
        raw = prompt_non_empty(message, str(default) if default else None)
        try:
            year = int(raw)
            if 1990 <= year <= datetime.now().year:
                return year
        except ValueError:
            pass
        print("Enter a valid year, for example 2024.")


def prompt_interval() -> int | str:
    allowed = ", ".join(str(v) for v in SUPPORTED_INTERVALS)
    while True:
        raw = prompt_non_empty(f"Enter interval ({allowed})", "5").strip().upper()
        if raw == "D":
            return "D"
        try:
            minutes = int(raw)
            if minutes in SUPPORTED_INTERVALS:
                return minutes
        except ValueError:
            pass
        print(f"Choose one of: {allowed}")


def prompt_symbols() -> list[str]:
    while True:
        raw = prompt_non_empty(
            "Enter symbol(s), comma separated. Examples: NIFTY, RELIANCE, HDFCBANK"
        )
        symbols = [normalize_symbol(part) for part in raw.split(",") if part.strip()]
        if symbols:
            return symbols
        print("Enter at least one symbol.")


def normalize_symbol(symbol: str) -> str:
    cleaned = " ".join(symbol.strip().upper().split())
    aliases = {
        "NIFTY 50": "NIFTY",
        "NIFTY50": "NIFTY",
        "NIFTY BANK": "BANKNIFTY",
    }
    return aliases.get(cleaned, cleaned)


def collect_user_input() -> UserInput:
    print("\nNSE / TradingView Intraday OHLC Downloader")
    print("-" * 42)
    print("Source note: TradingView is the practical option for historical intraday data.")
    print("NSE website public endpoints are mainly suitable for live/current-day chart data.\n")

    source = prompt_non_empty("Choose source (tradingview/nse)", "tradingview").lower()
    if source not in {"tradingview", "nse"}:
        print("Unknown source. Falling back to tradingview.")
        source = "tradingview"
    if source == "nse":
        print("NSE historical intraday by year is not reliably available publicly.")
        print("Using TradingView instead.\n")
        source = "tradingview"

    exchange = prompt_non_empty("Enter exchange", "NSE").upper()
    symbols = prompt_symbols()
    current_year = datetime.now().year
    from_year = prompt_year("Enter FROM year", current_year)
    to_year = prompt_year("Enter TO year", current_year)

    if from_year > to_year:
        from_year, to_year = to_year, from_year
        print(f"Swapped years to keep range valid: {from_year} -> {to_year}")

    interval = prompt_interval()
    return UserInput(
        source=source,
        exchange=exchange,
        symbols=symbols,
        from_year=from_year,
        to_year=to_year,
        interval=interval,
    )


def bars_needed(from_year: int, to_year: int, interval: int | str) -> int:
    if interval == "D":
        # ~252 trading days/year
        years = to_year - from_year + 1
        estimated = years * 252 + 100
    else:
        start = pd.Timestamp(f"{from_year}-01-01 00:00:00")
        end = pd.Timestamp(f"{to_year}-12-31 23:59:59")
        total_minutes = max(int((end - start).total_seconds() // 60), 1)
        estimated = total_minutes // interval

    # Keep a floor so shorter ranges still fetch enough candles,
    # but cap at MAX_BARS (API hard limit).
    return min(max(estimated + 1000, 5000), MAX_BARS)


def trim_to_year_range(df: pd.DataFrame, from_year: int, to_year: int) -> pd.DataFrame:
    start = pd.Timestamp(f"{from_year}-01-01 00:00:00")
    end = pd.Timestamp(f"{to_year}-12-31 23:59:59")
    filtered = df.loc[(df.index >= start) & (df.index <= end)].copy()
    filtered.index.name = "datetime"
    return filtered


def resample_ohlc(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    # Label candles at the start of each bucket for cleaner CSV output.
    aggregated = (
        df.resample(rule, label="left", closed="left")
        .agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            }
        )
        .dropna(subset=["open", "high", "low", "close"])
    )
    aggregated.index.name = "datetime"
    return aggregated


def fetch_from_tradingview(
    tv: TvDatafeed, symbol: str, exchange: str, from_year: int, to_year: int, interval: int | str
) -> pd.DataFrame:
    # For 10-min candles, fetch 5-min and resample
    effective_interval = 5 if interval == 10 else interval
    tv_interval = INTERVAL_MAP.get(effective_interval)
    if tv_interval is None:
        raise ValueError(f"Unsupported interval: {interval}")

    n_bars = bars_needed(from_year, to_year, effective_interval)
    df = tv.get_hist(symbol=symbol, exchange=exchange, interval=tv_interval, n_bars=n_bars)
    if df is None or df.empty:
        raise ValueError(
            f"No data returned for {exchange}:{symbol}. Check symbol name and TradingView availability."
        )

    if "symbol" in df.columns:
        df = df.drop(columns=["symbol"])

    df.index = pd.to_datetime(df.index).tz_localize(None)
    df = trim_to_year_range(df, from_year, to_year)

    if not df.empty:
        actual_start_year = df.index.min().year
        if actual_start_year > from_year:
            print(
                f"  ⚠ Warning: TradingView only returned data from {actual_start_year} "
                f"(requested from {from_year}). The free API is limited to ~{MAX_BARS} bars."
            )

    if interval == 10:
        df = resample_ohlc(df, "10min")

    return df


def ensure_output_dir() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def export_csv(df: pd.DataFrame, symbol: str, exchange: str, interval: int | str, from_year: int, to_year: int) -> Path:
    ensure_output_dir()
    interval_label = "daily" if interval == "D" else f"{interval}min"
    filename = f"{exchange}_{symbol}_{interval_label}_{from_year}_{to_year}.csv"
    destination = OUTPUT_DIR / filename
    df.to_csv(destination)
    return destination


def print_summary(results: Iterable[tuple[str, Path, int]]) -> None:
    print("\nSaved files")
    print("-" * 42)
    for symbol, path, rows in results:
        print(f"{symbol}: {rows} rows -> {path.resolve()}")


def main() -> None:
    user_input = collect_user_input()
    tv = TvDatafeed()
    saved: list[tuple[str, Path, int]] = []

    for symbol in user_input.symbols:
        interval_label = "daily" if user_input.interval == "D" else f"{user_input.interval} minute(s)"
        print(f"\nFetching {user_input.exchange}:{symbol} at {interval_label}...")
        try:
            df = fetch_from_tradingview(
                tv=tv,
                symbol=symbol,
                exchange=user_input.exchange,
                from_year=user_input.from_year,
                to_year=user_input.to_year,
                interval=user_input.interval,
            )
            if df.empty:
                print(f"No rows found inside the selected year range for {symbol}.")
                continue

            csv_path = export_csv(
                df=df,
                symbol=symbol,
                exchange=user_input.exchange,
                interval=user_input.interval,
                from_year=user_input.from_year,
                to_year=user_input.to_year,
            )
            saved.append((symbol, csv_path, len(df)))
        except Exception as exc:  # noqa: BLE001
            print(f"Failed for {symbol}: {exc}")

    if saved:
        print_summary(saved)
    else:
        print("\nNo files were saved.")


if __name__ == "__main__":
    main()
