"""Slice 5c: the curated model catalog and its live prices (AC-02 to AC-04)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from study_planner_api.model_catalog import (
    CATALOG,
    ModelPrice,
    PriceListPrices,
    SnapshotPrices,
    UnknownModelError,
    catalog_model,
    default_model,
    plan_cost_micro_usd,
    priced_models,
    prices_factory,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price_list_us_east_2.json"
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


class PricingClient:
    """Answers GetProducts from the recorded rows, filtering like the real API."""

    def __init__(self, fail: bool = False) -> None:
        self.rows = json.loads(FIXTURE.read_text())
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def get_products(self, **request: Any) -> dict[str, Any]:
        self.calls.append(request)
        if self.fail:
            raise RuntimeError("pricing endpoint down")
        wanted = {f["Field"]: f["Value"] for f in request["Filters"]}
        found = []
        for raw in self.rows.get(request["ServiceCode"], []):
            attributes = json.loads(raw)["product"]["attributes"]
            if all(attributes.get(field) == value for field, value in wanted.items()):
                found.append(raw)
        return {"PriceList": found}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


def test_the_catalog_has_seven_models_one_default_and_unique_ids() -> None:
    ids = [model.model_id for model in CATALOG]

    assert len(ids) == 7 and len(set(ids)) == 7
    assert default_model().model_id == "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert sum(model.open_weights for model in CATALOG) == 5
    assert catalog_model("deepseek.v3.2").label == "DeepSeek v3.2"
    with pytest.raises(UnknownModelError):
        catalog_model("anthropic.claude-sonnet-4-6")


def test_live_prices_are_read_per_model_and_normalised_to_per_million() -> None:
    client = PricingClient()
    prices = PriceListPrices(lambda: client, Clock())

    table = prices.prices()

    assert table.as_of == "2026-11-22"
    assert table.prices["us.anthropic.claude-haiku-4-5-20251001-v1:0"] == ModelPrice(1.10, 5.50)
    assert table.prices["openai.gpt-oss-120b-1:0"] == ModelPrice(0.15, 0.60)
    assert len(client.calls) == 14
    first = client.calls[0]
    assert first["ServiceCode"] == "AmazonBedrockFoundationModels"
    assert {f["Field"] for f in first["Filters"]} == {"regionCode", "model", "usagetype"}


def test_prices_are_cached_for_a_day_then_refreshed() -> None:
    client, clock = PricingClient(), Clock()
    prices = PriceListPrices(lambda: client, clock)

    prices.prices()
    clock.now += timedelta(hours=23)
    prices.prices()
    assert len(client.calls) == 14
    clock.now += timedelta(hours=2)
    prices.prices()
    assert len(client.calls) == 28


def test_a_failed_refresh_keeps_the_last_prices(caplog: pytest.LogCaptureFixture) -> None:
    client, clock = PricingClient(), Clock()
    prices = PriceListPrices(lambda: client, clock)
    prices.prices()
    clock.now += timedelta(days=2)
    client.fail = True

    table = prices.prices()

    assert table.as_of == "2026-11-22" and len(table.prices) == 7
    assert "model_prices_refresh_failed" in caplog.text


def test_with_no_prices_at_all_every_model_is_unknown() -> None:
    table = PriceListPrices(lambda: PricingClient(fail=True), Clock()).prices()

    assert table.prices == {} and table.as_of is None


def test_a_filter_that_matches_nothing_or_too_much_is_unknown() -> None:
    client = PricingClient()
    client.rows["AmazonBedrock"] = [r for r in client.rows["AmazonBedrock"] if "Qwen3" not in r]
    duplicate = next(r for r in client.rows["AmazonBedrock"] if "DeepSeek v3.2" in r)
    client.rows["AmazonBedrock"].append(duplicate)

    table = PriceListPrices(lambda: client, Clock()).prices()

    assert "qwen.qwen3-235b-a22b-2507-v1:0" not in table.prices
    assert "deepseek.v3.2" not in table.prices
    assert "moonshotai.kimi-k2.5" in table.prices


def test_the_offline_snapshot_matches_the_recorded_live_prices() -> None:
    live = PriceListPrices(lambda: PricingClient(), Clock()).prices()
    snapshot = SnapshotPrices().prices()

    assert snapshot.prices == live.prices
    assert snapshot.as_of == "2026-11-22"


def test_models_are_sorted_by_estimated_plan_cost_highest_first_unknown_last() -> None:
    table = SnapshotPrices().prices()
    table.prices.pop("moonshotai.kimi-k2.5")

    ranked = priced_models(table)

    assert [m.model.label for m in ranked] == [
        "Claude Haiku 4.5",
        "DeepSeek v3.2",
        "Mistral Large 3",
        "Nova 2 Lite",
        "Qwen3 235B",
        "gpt-oss-120b",
        "Kimi K2.5",
    ]
    assert ranked[0].estimated_plan_micro_usd == 14_300
    assert ranked[-1].price is None and ranked[-1].estimated_plan_micro_usd is None


def test_the_cost_of_a_plan_is_tokens_times_prices() -> None:
    price = ModelPrice(1.10, 5.50)

    assert plan_cost_micro_usd(price, 7_700, 1_000) == 13_970
    assert plan_cost_micro_usd(price, None, 1_000) is None
    assert plan_cost_micro_usd(None, 7_700, 1_000) is None


def test_the_backend_is_chosen_from_configuration() -> None:
    assert isinstance(prices_factory({})(), SnapshotPrices)
    assert isinstance(prices_factory({"PRICES_BACKEND": "aws"})(), PriceListPrices)
    with pytest.raises(ValueError, match="PRICES_BACKEND"):
        prices_factory({"PRICES_BACKEND": "guess"})


def test_logs_name_the_model_when_a_price_is_missing(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="study_planner_api")
    client = PricingClient()
    client.rows["AmazonBedrock"] = []

    PriceListPrices(lambda: client, Clock()).prices()

    assert "model_price_missing model_id=openai.gpt-oss-120b-1:0" in caplog.text
