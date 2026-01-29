#!/usr/bin/env python3
"""
USD -> PYG estimator with multiple free sources + optional "expected payout range"
to approximate what you might receive via a local payout partner.

Sources attempted (in order):
1) ExchangeRate-API open endpoint (no API key): https://open.er-api.com/v6/latest/USD
2) exchangerate.host (may or may not be keyless depending on current policy): https://exchangerate.host
3) UN Operational Rates of Exchange (monthly; conservative fallback): https://treasury.un.org/operationalrates/

Usage:
  python usd_to_pyg_estimate.py 100
  python usd_to_pyg_estimate.py 100 --spread-low 0.8 --spread-high 2.2
  python usd_to_pyg_estimate.py 100 --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import requests


DEFAULT_CACHE_PATH = os.path.join(os.path.expanduser("~"), ".cache", "usd_pyg_multi_rate.json")


@dataclass
class RateQuote:
    pair: str
    rate: float               # PYG per 1 USD
    source: str
    timestamp_hint: str       # whatever the provider gives us, often UTC string


def _ensure_cache_dir(path: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)


def _read_cache(path: str, max_age_seconds: int) -> Optional[Dict[str, Any]]:
    try:
        age = time.time() - os.stat(path).st_mtime
        if age > max_age_seconds:
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(path: str, payload: Dict[str, Any]) -> None:
    _ensure_cache_dir(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _http_get_json(url: str, timeout: int = 10) -> Dict[str, Any]:
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "usd-pyg-estimator/1.0"})
    r.raise_for_status()
    return r.json()


def _http_get_text(url: str, timeout: int = 10) -> str:
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "usd-pyg-estimator/1.0"})
    r.raise_for_status()
    return r.text


def fetch_er_api() -> RateQuote:
    url = "https://open.er-api.com/v6/latest/USD"
    data = _http_get_json(url)
    if data.get("result") != "success":
        raise RuntimeError(f"open.er-api returned result={data.get('result')}")
    rates = data.get("rates") or {}
    if "PYG" not in rates:
        raise RuntimeError("open.er-api missing PYG")
    rate = float(rates["PYG"])
    ts = str(data.get("time_last_update_utc", "")) or "unknown"
    provider = str(data.get("provider", "ExchangeRate-API"))
    return RateQuote(pair="USD/PYG", rate=rate, source=f"open.er-api.com ({provider})", timestamp_hint=ts)


def fetch_exchangerate_host() -> RateQuote:
    # Common endpoints (policy might change, so we try a couple)
    # 1) latest?base=USD&symbols=PYG
    url = "https://api.exchangerate.host/latest?base=USD&symbols=PYG"
    data = _http_get_json(url)
    # Some variants return {"success":true,...}
    if data.get("success") is False:
        raise RuntimeError("exchangerate.host returned success=false")
    rates = data.get("rates") or {}
    if "PYG" not in rates:
        raise RuntimeError("exchangerate.host missing PYG")
    rate = float(rates["PYG"])
    ts = str(data.get("date", "")) or "unknown"
    return RateQuote(pair="USD/PYG", rate=rate, source="exchangerate.host", timestamp_hint=ts)


def fetch_un_operational_rate() -> RateQuote:
    """
    Scrape UN operational rates table for Paraguay.
    This is monthly and not a market mid rate, so treat as a last-resort fallback.
    """
    url = "https://treasury.un.org/operationalrates/OperationalRates.php"
    html = _http_get_text(url)

    # Look for a row that contains "Paraguay" then capture the numeric rate next to it.
    # The page format can change, so keep this permissive.
    m = re.search(r"Paraguay.*?Guarani.*?([0-9]{3,}(?:\.[0-9]+)?)", html, flags=re.IGNORECASE | re.DOTALL)
    if not m:
        raise RuntimeError("Could not find Paraguay rate on UN page")

    rate = float(m.group(1))
    # Try to find a date near the match (again permissive)
    date_m = re.search(r"Paraguay.*?([0-9]{1,2}\s+[A-Za-z]{3}\s+[0-9]{4})", html, flags=re.IGNORECASE | re.DOTALL)
    ts = date_m.group(1) if date_m else "unknown"
    return RateQuote(pair="USD/PYG", rate=rate, source="UN Operational Rates", timestamp_hint=ts)


def get_best_rate(cache_path: str, cache_max_age_seconds: int) -> Tuple[RateQuote, Dict[str, Any]]:
    """
    Returns best available quote plus a debug dict of attempts.
    Uses caching so repeated calls don't hammer providers.
    """
    cached = _read_cache(cache_path, cache_max_age_seconds)
    if cached and "quote" in cached:
        q = cached["quote"]
        quote = RateQuote(pair=q["pair"], rate=q["rate"], source=q["source"], timestamp_hint=q["timestamp_hint"])
        return quote, {"cached": True, "cache_path": cache_path, "attempts": cached.get("attempts", [])}

    attempts = []
    last_err = None

    for name, fn in [
        ("open.er-api.com", fetch_er_api),
        ("exchangerate.host", fetch_exchangerate_host),
        ("treasury.un.org", fetch_un_operational_rate),
    ]:
        try:
            quote = fn()
            attempts.append({"source": name, "ok": True})
            payload = {
                "quote": {
                    "pair": quote.pair,
                    "rate": quote.rate,
                    "source": quote.source,
                    "timestamp_hint": quote.timestamp_hint,
                },
                "attempts": attempts,
                "cached_at_unix": time.time(),
            }
            _write_cache(cache_path, payload)
            return quote, {"cached": False, "cache_path": cache_path, "attempts": attempts}
        except Exception as e:
            attempts.append({"source": name, "ok": False, "error": str(e)})
            last_err = e

    raise RuntimeError(f"All sources failed. Last error: {last_err}")


def main() -> int:
    p = argparse.ArgumentParser(description="Estimate PYG from USD using free FX sources.")
    p.add_argument("usd", type=float, help="Amount in USD")
    p.add_argument("--fee-usd", type=float, default=0.0, help="Optional fixed fee in USD to subtract before converting")
    p.add_argument("--spread-low", type=float, default=1.0, help="Low spread percent for payout estimate range")
    p.add_argument("--spread-high", type=float, default=2.5, help="High spread percent for payout estimate range")
    p.add_argument("--cache-path", default=DEFAULT_CACHE_PATH, help="Cache file path")
    p.add_argument("--cache-max-age", type=int, default=6 * 60 * 60, help="Cache max age in seconds (default 6 hours)")
    p.add_argument("--json", action="store_true", help="Output JSON")
    args = p.parse_args()

    usd_in = float(args.usd)
    fee_usd = float(args.fee_usd)
    usd_net = usd_in - fee_usd
    if usd_net <= 0:
        raise SystemExit("Net USD must be > 0 after fees.")

    quote, meta = get_best_rate(args.cache_path, args.cache_max_age)

    ref_pyg = usd_net * quote.rate

    # Payout partner usually gives you fewer PYG per USD than a clean reference rate.
    # So estimate range by reducing the effective rate by spread%.
    low = ref_pyg * (1.0 - (args.spread_high / 100.0))   # worse payout
    high = ref_pyg * (1.0 - (args.spread_low / 100.0))  # better payout

    out = {
        "input": {"usd": usd_in, "fee_usd": fee_usd, "usd_net": usd_net},
        "reference_quote": {
            "pair": quote.pair,
            "rate_pyg_per_usd": quote.rate,
            "source": quote.source,
            "timestamp_hint": quote.timestamp_hint,
        },
        "reference_estimate_pyg": ref_pyg,
        "payout_estimate_range_pyg": {
            "low": low,
            "high": high,
            "assumed_spread_percent": {"low": args.spread_low, "high": args.spread_high},
        },
        "meta": meta,
    }

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"Reference USD/PYG: {quote.rate:.6f}  source: {quote.source}")
        if quote.timestamp_hint:
            print(f"Provider time hint: {quote.timestamp_hint}")
        print(f"USD input: {usd_in:.2f}")
        if fee_usd:
            print(f"Fee (USD): {fee_usd:.2f}")
        print(f"USD net: {usd_net:.2f}")
        print(f"Reference estimate: {ref_pyg:,.0f} PYG")
        print(f"Expected payout range: {low:,.0f} to {high:,.0f} PYG")
        print()
        print("Tip: if you later enter the actual PYG credited, you can compute your true effective rate as PYG_received / USD_net.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

