"""The curated model catalog and its prices (Slice 5c).

`model_catalog.json` is the single source of truth: this module reads it for the dropdown and the
API's allow-list, and Terraform reads the same file for the app role's InvokeModel permissions.
Every listed model passed the capability probe (scripts/model_probe.py): Converse tool use and
Strands structured output.

Prices come from the AWS Price List API (PRICES_BACKEND=aws, in --cloud) or from a dated snapshot
of the same rows (the default, for --fake, --local and tests). Each model's standard on-demand
input and output price is the one row matching its (model display name, usage type) filter.
"""

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.resources import files
from typing import Any

import boto3

logger = logging.getLogger("study_planner_api")

PRICE_TTL = timedelta(hours=24)
PRICING_REGION = (
    "us-east-1"  # the Price List API is served from us-east-1, eu-central-1, ap-south-1
)
_UNITS = {"1K tokens": Decimal(1000), "1M tokens": Decimal(1)}  # to USD per million tokens


class UnknownModelError(LookupError):
    """The model is not in the curated catalog."""


@dataclass(frozen=True)
class PriceFilter:
    service_code: str
    model: str
    input_usagetype: str
    output_usagetype: str


@dataclass(frozen=True)
class CatalogModel:
    model_id: str  # what Converse is called with: an inference profile or a base model ID
    label: str
    provider: str
    open_weights: bool
    default: bool
    native_structured_output: bool  # Bedrock outputConfig works (probe, Slice 5d)
    foundation_model: str
    regions: tuple[str, ...]
    price: PriceFilter


@dataclass(frozen=True)
class ModelPrice:
    input_per_million: float
    output_per_million: float


@dataclass(frozen=True)
class PriceTable:
    prices: dict[str, ModelPrice]
    as_of: str | None


@dataclass(frozen=True)
class PricedModel:
    model: CatalogModel
    price: ModelPrice | None
    estimated_plan_micro_usd: int | None


def _load() -> tuple[dict[str, Any], tuple[CatalogModel, ...]]:
    raw = json.loads(files("study_planner_api").joinpath("model_catalog.json").read_text("utf-8"))
    models = tuple(
        CatalogModel(
            model_id=item["model_id"],
            label=item["label"],
            provider=item["provider"],
            open_weights=item["open_weights"],
            default=item["default"],
            native_structured_output=item["native_structured_output"],
            foundation_model=item["foundation_model"],
            regions=tuple(item["regions"]),
            price=PriceFilter(**item["price"]),
        )
        for item in raw["models"]
    )
    return raw, models


_RAW, CATALOG = _load()
REGION: str = _RAW["region"]
PLAN_INPUT_TOKENS: int = _RAW["plan_tokens"]["input"]
PLAN_OUTPUT_TOKENS: int = _RAW["plan_tokens"]["output"]


def default_model() -> CatalogModel:
    return next(model for model in CATALOG if model.default)


def catalog_model(model_id: str) -> CatalogModel:
    for model in CATALOG:
        if model.model_id == model_id:
            return model
    raise UnknownModelError(model_id)


def plan_cost_micro_usd(
    price: ModelPrice | None, input_tokens: int | None, output_tokens: int | None
) -> int | None:
    """Tokens times USD per million tokens is micro-dollars (whole numbers store cleanly)."""
    if price is None or input_tokens is None or output_tokens is None:
        return None
    return round(input_tokens * price.input_per_million + output_tokens * price.output_per_million)


def priced_models(table: PriceTable) -> list[PricedModel]:
    """Every catalog model with its price, most expensive estimated plan first, unknown last."""
    priced = [
        PricedModel(
            model,
            table.prices.get(model.model_id),
            plan_cost_micro_usd(
                table.prices.get(model.model_id), PLAN_INPUT_TOKENS, PLAN_OUTPUT_TOKENS
            ),
        )
        for model in CATALOG
    ]
    return sorted(
        priced,
        key=lambda p: (p.estimated_plan_micro_usd is None, -(p.estimated_plan_micro_usd or 0)),
    )


def _on_demand_usd_per_million(raw: str) -> Decimal:
    product = json.loads(raw)
    (term,) = product["terms"]["OnDemand"].values()
    (dimension,) = term["priceDimensions"].values()
    return Decimal(dimension["pricePerUnit"]["USD"]) * _UNITS[dimension["unit"]]


class PriceListPrices:
    """Live prices from pricing:GetProducts, cached for a day; the last good prices on failure."""

    def __init__(
        self,
        client: Callable[[], Any],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._clock = clock
        self._lock = threading.Lock()
        self._table = PriceTable({}, None)
        self._fetched: datetime | None = None

    def _price(self, client: Any, model: CatalogModel, usagetype: str) -> Decimal | None:
        filters = [
            {"Type": "TERM_MATCH", "Field": "regionCode", "Value": REGION},
            {"Type": "TERM_MATCH", "Field": "model", "Value": model.price.model},
            {"Type": "TERM_MATCH", "Field": "usagetype", "Value": usagetype},
        ]
        rows = client.get_products(ServiceCode=model.price.service_code, Filters=filters)
        found = rows.get("PriceList", [])
        return _on_demand_usd_per_million(found[0]) if len(found) == 1 else None

    def _fetch(self) -> dict[str, ModelPrice]:
        client = self._client()
        prices = {}
        for model in CATALOG:
            unit_in = self._price(client, model, model.price.input_usagetype)
            unit_out = self._price(client, model, model.price.output_usagetype)
            if unit_in is None or unit_out is None:
                logger.warning("model_price_missing model_id=%s", model.model_id)
                continue
            prices[model.model_id] = ModelPrice(float(round(unit_in, 6)), float(round(unit_out, 6)))
        return prices

    def prices(self) -> PriceTable:
        with self._lock:
            now = self._clock()
            if self._fetched is None or now - self._fetched >= PRICE_TTL:
                try:
                    fetched = self._fetch()
                    self._table = PriceTable(fetched, now.date().isoformat() if fetched else None)
                except Exception as error:
                    logger.warning(
                        "model_prices_refresh_failed error_type=%s", type(error).__name__
                    )
                self._fetched = now
            return self._table


class SnapshotPrices:
    """The dated snapshot of the same Price List rows, for offline modes and tests."""

    def prices(self) -> PriceTable:
        raw = json.loads(
            files("study_planner_api").joinpath("model_prices_snapshot.json").read_text("utf-8")
        )
        return PriceTable(
            {model_id: ModelPrice(**price) for model_id, price in raw["prices"].items()},
            raw["as_of"],
        )


def prices_factory(env: Mapping[str, str]) -> Callable[[], PriceListPrices | SnapshotPrices]:
    """Validate PRICES_BACKEND now; build the price source on first use."""
    backend = env.get("PRICES_BACKEND", "snapshot").strip()
    if backend == "snapshot":
        return SnapshotPrices
    if backend == "aws":
        return lambda: PriceListPrices(lambda: boto3.client("pricing", region_name=PRICING_REGION))
    raise ValueError(f"PRICES_BACKEND must be snapshot or aws; got '{backend}'")
