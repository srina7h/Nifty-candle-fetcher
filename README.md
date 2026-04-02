# Nifty-candle-fetcher
# NSE / TradingView Intraday OHLC Downloader

This script asks you for:

- source
- exchange
- symbol(s)
- from year
- to year
- candle interval in minutes

It then downloads OHLC data and saves CSV files in `./output`.

## Why TradingView is used

You asked for data from NSE website or TradingView, whichever is valid.

- NSE's public website is good for live/current-day chart data
- NSE does **not** expose a dependable free public historical intraday API by year
- So for `from year -> to year` intraday history, this script uses TradingView

## Supported intervals

- `1`
- `5`
- `10`
- `15`
- `30`
- `45`
- `60`
- `D` (daily)

`10` minute candles are created by resampling `5` minute candles.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python3 nifty_ohlc_fetcher.py
```

## Example inputs

- source: `tradingview`
- exchange: `NSE`
- symbols: `NIFTY, RELIANCE, HDFCBANK`
- from year: `2024`
- to year: `2025`
- minutes: `5`

## Output

CSV files are written like:

```text
output/NSE_NIFTY_5min_2024_2025.csv
```
