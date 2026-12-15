"""Tests for attributed price-spread and route-cost calculations."""

from datetime import datetime, timedelta, timezone

import pytest

from pipeline.arbitrage import (
    ArbitrageInputError,
    evaluate_arbitrage_opportunities,
    synthetic_demo_market_inputs,
)


NOW = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)


def quote(market, price, *, observed_at=NOW, product="DEMO-PRODUCT"):
    return {
        "product": product,
        "market": market,
        "currency": "DEMO-CREDITS",
        "unit": "DEMO-UNIT",
        "price_per_unit": price,
        "observed_at": observed_at.isoformat(),
        "source": "synthetic test fixture",
        "is_synthetic": True,
    }


def route(
    origin,
    destination,
    cost,
    *,
    currency="DEMO-CREDITS",
    unit="DEMO-UNIT",
):
    return {
        "origin": origin,
        "destination": destination,
        "currency": currency,
        "unit": unit,
        "transport_cost_per_unit": cost,
        "source": "synthetic route fixture",
        "is_synthetic": True,
    }


def test_opportunity_includes_transport_cost_and_return():
    opportunities = evaluate_arbitrage_opportunities(
        [quote("A", 2.5), quote("B", 2.85)],
        [route("A", "B", 0.2)],
        now=NOW,
    )

    assert len(opportunities) == 1
    result = opportunities[0]
    assert result["gross_spread_per_unit"] == pytest.approx(0.35)
    assert result["estimated_net_margin_per_unit"] == pytest.approx(0.15)
    assert result["estimated_return_pct"] == pytest.approx(6.0)
    assert result["rank"] == 1
    assert result["data_classification"] == "SYNTHETIC DEMONSTRATION"


def test_opportunities_are_ranked_by_net_margin():
    quotes, routes = synthetic_demo_market_inputs(NOW)
    opportunities = evaluate_arbitrage_opportunities(
        quotes,
        routes,
        now=NOW,
    )

    assert [row["product"] for row in opportunities] == [
        "DEMO-PRODUCT-B",
        "DEMO-PRODUCT-A",
    ]
    assert [row["rank"] for row in opportunities] == [1, 2]


def test_synthetic_demo_inputs_accept_configured_prices_and_route_costs():
    quotes, routes = synthetic_demo_market_inputs(
        NOW,
        prices=(5.0, 6.0, 8.0, 9.0),
        route_costs=(0.25, 0.5),
    )

    assert [quote_row["price_per_unit"] for quote_row in quotes] == [
        5.0,
        6.0,
        8.0,
        9.0,
    ]
    assert [route_row["transport_cost_per_unit"] for route_row in routes] == [
        0.25,
        0.5,
    ]
    result = evaluate_arbitrage_opportunities(quotes, routes, now=NOW)
    assert [row["estimated_net_margin_per_unit"] for row in result] == [
        0.75,
        0.5,
    ]


def test_synthetic_demo_inputs_reject_wrong_dimensions():
    with pytest.raises(ArbitrageInputError, match="four values"):
        synthetic_demo_market_inputs(prices=(1.0, 2.0))

    with pytest.raises(ArbitrageInputError, match="two values"):
        synthetic_demo_market_inputs(route_costs=(0.1,))


def test_configured_thresholds_and_stale_quotes_filter_opportunities():
    quotes = [
        quote("A", 2.5),
        quote("B", 2.85),
        quote("C", 4.0, observed_at=NOW - timedelta(hours=25)),
    ]
    routes = [route("A", "B", 0.2), route("A", "C", 0.1)]

    assert evaluate_arbitrage_opportunities(
        quotes,
        routes,
        minimum_net_margin=0.16,
        now=NOW,
    ) == []
    assert evaluate_arbitrage_opportunities(
        quotes,
        routes,
        maximum_quote_age_hours=24,
        now=NOW,
    )[0]["destination"] == "B"


def test_ambiguous_route_inputs_are_rejected():
    quotes = [quote("A", 1.0), quote("B", 2.0)]
    routes = [route("A", "B", 0.0), route("A", "B", 0.1)]
    with pytest.raises(ArbitrageInputError):
        evaluate_arbitrage_opportunities(quotes, routes, now=NOW)


def test_missing_quote_source_is_rejected():
    buy = quote("A", 1.0)
    sell = quote("B", 2.0)
    del buy["source"]

    with pytest.raises(ArbitrageInputError, match="source"):
        evaluate_arbitrage_opportunities(
            [buy, sell], [route("A", "B", 0.25)], now=NOW
        )


@pytest.mark.parametrize(
    "field,value",
    [("currency", "OTHER-CREDITS"), ("unit", "OTHER-UNIT")],
)
def test_incompatible_quote_units_or_currencies_do_not_create_opportunities(
    field, value
):
    buy = quote("A", 1.0)
    sell = quote("B", 2.0)
    sell[field] = value

    assert evaluate_arbitrage_opportunities(
        [buy, sell], [route("A", "B", 0.25)], now=NOW
    ) == []


def test_route_cost_unit_must_match_normalized_quote_unit():
    buy = quote("A", 10.0)
    sell = quote("B", 12.0)
    buy["unit"] = "kg"
    sell["unit"] = "kg"

    assert evaluate_arbitrage_opportunities(
        [buy, sell],
        [route("A", "B", 1.0, unit="tonne")],
        now=NOW,
    ) == []


def test_route_cost_without_unit_is_rejected():
    incomplete_route = route("A", "B", 0.25)
    del incomplete_route["unit"]

    with pytest.raises(ArbitrageInputError, match="unit"):
        evaluate_arbitrage_opportunities(
            [quote("A", 1.0), quote("B", 2.0)],
            [incomplete_route],
            now=NOW,
        )


def test_non_synthetic_inputs_are_never_claimed_to_be_verified():
    buy = quote("A", 1.0)
    sell = quote("B", 2.0)
    buy["is_synthetic"] = False
    sell["is_synthetic"] = False
    delivery = route("A", "B", 0.25)
    delivery["is_synthetic"] = False

    result = evaluate_arbitrage_opportunities(
        [buy, sell], [delivery], now=NOW
    )[0]

    assert result["data_classification"] == (
        "EXTERNAL INPUT — SOURCE NOT VERIFIED"
    )


def test_future_or_invalid_threshold_values_are_rejected():
    with pytest.raises(ArbitrageInputError, match="future"):
        evaluate_arbitrage_opportunities(
            [quote("A", 1.0, observed_at=NOW + timedelta(minutes=1))],
            [],
            now=NOW,
        )
    with pytest.raises(ArbitrageInputError, match="positive"):
        evaluate_arbitrage_opportunities(
            [], [], maximum_quote_age_hours=0, now=NOW
        )
    with pytest.raises(ArbitrageInputError, match="finite"):
        evaluate_arbitrage_opportunities(
            [], [], minimum_net_margin=10**1000, now=NOW
        )


def test_latest_fresh_quote_is_selected_for_same_market():
    older = quote(
        "A",
        2.0,
        observed_at=NOW - timedelta(minutes=10),
    )
    newer = quote(
        "A",
        2.5,
        observed_at=NOW - timedelta(minutes=5),
    )

    result = evaluate_arbitrage_opportunities(
        [older, newer, quote("B", 3.0)],
        [route("A", "B", 0.2)],
        now=NOW,
    )

    assert len(result) == 1
    assert result[0]["buy_price_per_unit"] == 2.5
    reversed_result = evaluate_arbitrage_opportunities(
        [newer, older, quote("B", 3.0)],
        [route("A", "B", 0.2)],
        now=NOW,
    )
    assert reversed_result == result


def test_same_timestamp_duplicate_quotes_use_deterministic_selection():
    first = quote("A", 2.5)
    first["source"] = "Z-source"

    second = quote("A", 2.0)
    second["source"] = "A-source"

    result = evaluate_arbitrage_opportunities(
        [first, second, quote("B", 3.0)],
        [route("A", "B", 0.2)],
        now=NOW,
    )

    assert len(result) == 1
    assert result[0]["buy_quote_source"] == "A-source"
    reversed_result = evaluate_arbitrage_opportunities(
        [second, first, quote("B", 3.0)],
        [route("A", "B", 0.2)],
        now=NOW,
    )
    assert reversed_result == result
