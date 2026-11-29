import os
from datetime import UTC, date, datetime
from typing import Any

import pandas as pd
import requests

EIA_BASE_URL = "https://api.eia.gov/v2"
BRENT_SERIES = "RBRTE"
EXPECTED_UNITS = "$/BBL"
REQUEST_TIMEOUT_SECONDS = 30
OUTPUT_COLUMNS = ["date", "series", "price_usd"]


def fetch_brent_prices(start: date, end: date, api_key: str) -> dict[str, Any]:
    """Fetch daily Brent spot prices from the EIA API for a date range.

    Both bounds are inclusive. The API key is sent in a header so it never
    appears in URLs or error messages.

    Args:
        start: First date of the range (inclusive).
        end: Last date of the range (inclusive).
        api_key: EIA Open Data API key.

    Returns:
        The raw JSON response as a dictionary.

    Raises:
        ValueError: If start is after end.
        requests.HTTPError: If the API returns an error status.
        RuntimeError: If the API returns an error message in the body.
    """

    if start > end:
        raise ValueError(f"start {start} must not be after end {end}")

    url = f"{EIA_BASE_URL}/petroleum/pri/spt/data/"
    params = {
        "frequency": "daily",
        "data[0]": "value",
        "facets[series][]": BRENT_SERIES,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
    }
    headers = {"X-Api-Key": api_key}

    response = requests.get(
        url, params=params, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
    )
    response.raise_for_status()

    return response.json()


def parse_brent_prices(payload: dict[str, Any]) -> pd.DataFrame:
    """Turn the EIA spot price response into one row per date.

    Args:
        payload: Raw JSON returned by fetch_brent_prices.

    Returns:
        DataFrame with columns date, series and price_usd, sorted by date.
        Empty (with the same columns) if the response has no data.

    Raises:
        ValueError: If any record comes in units other than $/BBL.
    """

    records = payload["response"]["data"]
    if not records:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    df = pd.DataFrame(records)
    unexpected_units = df.loc[df["units"] != EXPECTED_UNITS, "units"].unique()
    if len(unexpected_units) > 0:
        raise ValueError(f"Unexpected units in EIA response: {len(unexpected_units)}")
    df = df.rename(columns={"period": "date", "value": "price_usd"})[OUTPUT_COLUMNS]
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    df["price_usd"] = pd.to_numeric(df["price_usd"])
    return df.sort_values("date").reset_index(drop=True)


def extract_brent_prices(start: date, end: date) -> pd.DataFrame:
    """Fetch and parse Brent prices, adding the extraction timestamp.

    Reads the API key from the EIA_API_KEY environment variable.

    Args:
        start: First date of the range (inclusive).
        end: Last date of the range (inclusive).

    Returns:
        Parsed prices with an extra extracted_at column in UTC.
    """

    api_key = os.environ["EIA_API_KEY"]
    df = parse_brent_prices(fetch_brent_prices(start, end, api_key=api_key))
    df["extracted_at"] = datetime.now(UTC)
    return df
