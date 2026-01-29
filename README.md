# Exchange Calculator (USD -> PYG)

Small Python CLI that estimates Paraguayan Guaraní (PYG) from a USD amount using multiple free FX sources, with an optional payout-range estimate to approximate what a local payout partner might deliver after spreads and fees.

## Features
- Tries multiple free FX sources and falls back automatically.
- Caches results to avoid hammering providers.
- Optional fee subtraction and payout-range estimate.
- Human-readable output or JSON output for scripting.

## Requirements
- Python 3.9+ (3.8 likely works; 3.9+ recommended)
- `requests`

Install deps:
```bash
python -m pip install requests
```

## Quick start
```bash
python exchange_calculator.py 100
```

## Usage
```bash
python exchange_calculator.py USD_AMOUNT [--fee-usd N] [--spread-low PCT] [--spread-high PCT] [--json]
```

### Options
- `--fee-usd`: fixed fee in USD to subtract before converting (default `0.0`)
- `--spread-low`: optimistic spread % for payout estimate (default `1.0`)
- `--spread-high`: pessimistic spread % for payout estimate (default `2.5`)
- `--cache-path`: custom cache file path (default `~/.cache/usd_pyg_multi_rate.json`)
- `--cache-max-age`: cache TTL in seconds (default `21600`, 6 hours)
- `--json`: machine-readable JSON output

## Examples

Estimate PYG for $100:
```bash
python exchange_calculator.py 100
```

Include a $3 fee and a wider payout range:
```bash
python exchange_calculator.py 250 --fee-usd 3 --spread-low 0.8 --spread-high 2.2
```

JSON output for scripts:
```bash
python exchange_calculator.py 75 --json
```

Example JSON (shape):
```json
{
  "input": {
    "usd": 100.0,
    "fee_usd": 0.0,
    "usd_net": 100.0
  },
  "reference_quote": {
    "pair": "USD/PYG",
    "rate_pyg_per_usd": 7300.12,
    "source": "open.er-api.com (ExchangeRate-API)",
    "timestamp_hint": "Sun, 28 Jan 2026 00:00:01 +0000"
  },
  "reference_estimate_pyg": 730012.0,
  "payout_estimate_range_pyg": {
    "low": 712761.7,
    "high": 722711.9,
    "assumed_spread_percent": { "low": 1.0, "high": 2.5 }
  },
  "meta": {
    "cached": false,
    "cache_path": "/home/user/.cache/usd_pyg_multi_rate.json",
    "attempts": [{ "source": "open.er-api.com", "ok": true }]
  }
}
```

## Data sources
The script attempts sources in this order:
1. ExchangeRate-API (open endpoint) via `https://open.er-api.com/v6/latest/USD`
2. exchangerate.host via `https://api.exchangerate.host/latest?base=USD&symbols=PYG`
3. UN Operational Rates of Exchange (monthly) via `https://treasury.un.org/operationalrates/OperationalRates.php`

If a source fails, the next one is tried automatically. The UN rate is a conservative fallback and may not reflect market mid rates.

## Notes and limitations
- Rates are only as fresh as the provider and cache TTL.
- Payout-range estimates are rough heuristics for local partner spreads; adjust `--spread-low` / `--spread-high` to fit your reality.
- If the provider changes its API or blocks requests, that source may fail until updated.

## Disclaimer
This was vibe-coded. Use at your own risk.

This tool is for informational purposes only and is not financial advice.
