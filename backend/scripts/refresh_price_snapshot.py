"""Refresh the offline price snapshot from the AWS Price List API (Slice 5c).

Usage: uv run python scripts/refresh_price_snapshot.py
(with credentials allowed pricing:GetProducts)
Writes src/study_planner_api/model_prices_snapshot.json; review the diff before committing.
"""

import json
import sys
from pathlib import Path

import boto3

from study_planner_api.model_catalog import CATALOG, PRICING_REGION, PriceListPrices

SNAPSHOT = Path(__file__).resolve().parents[1] / "src" / "study_planner_api"
SNAPSHOT = SNAPSHOT / "model_prices_snapshot.json"


def main() -> int:
    table = PriceListPrices(lambda: boto3.client("pricing", region_name=PRICING_REGION)).prices()
    missing = [m.model_id for m in CATALOG if m.model_id not in table.prices]
    snapshot = {
        "source": "AWS Price List API, region us-east-2, standard on-demand; recorded "
        f"{table.as_of}. Refresh with scripts/refresh_price_snapshot.py.",
        "as_of": table.as_of,
        "prices": {model_id: price.__dict__ for model_id, price in table.prices.items()},
    }
    SNAPSHOT.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(f"wrote {len(table.prices)} prices as of {table.as_of}; missing: {missing or 'none'}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
