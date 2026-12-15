"""Price-spread evaluation for explicitly attributed quote and route inputs."""

import math
from datetime import datetime, timezone
from decimal import Decimal


class ArbitrageInputError(ValueError):
    """Raised when price or route input is incomplete or ambiguous."""


def _finite_number(value, name, *, allow_zero):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float, Decimal))
    ):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ArbitrageInputError(
            "{} must be a finite {} number.".format(name, qualifier)
        )
    try:
        number = float(value)
    except (OverflowError, ValueError) as error:
        raise ArbitrageInputError(
            "{} must be a finite number.".format(name)
        ) from error
    if (
        not math.isfinite(number)
        or number < 0
        or (not allow_zero and number == 0)
    ):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ArbitrageInputError(
            "{} must be a finite {} number.".format(name, qualifier)
        )
    return number


def _aware_datetime(value, name):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ArbitrageInputError(
                "{} must be an ISO 8601 timestamp.".format(name)
            ) from error
    else:
        raise ArbitrageInputError(
            "{} must be an ISO 8601 timestamp.".format(name)
        )

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ArbitrageInputError(
            "{} must include a timezone.".format(name)
        )
    return parsed.astimezone(timezone.utc)


def _required_text(record, field, record_name):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ArbitrageInputError(
            "{} requires a non-empty {}.".format(record_name, field)
        )
    return value.strip()


def evaluate_arbitrage_opportunities(
    quotes,
    routes,
    minimum_net_margin=0.0,
    minimum_return_pct=0.0,
    maximum_quote_age_hours=24.0,
    now=None,
):
    """Rank directed buy/sell opportunities after supplied route costs.

    Quotes and route costs must include source attribution and an explicit
    ``is_synthetic`` flag. This evaluates supplied inputs; it does not verify
    that an external source is authoritative or that a route is feasible.
    """
    if not isinstance(quotes, (list, tuple)) or not isinstance(routes, (list, tuple)):
        raise ArbitrageInputError("quotes and routes must be lists or tuples.")

    minimum_net_margin = _finite_number(
        minimum_net_margin, "minimum_net_margin", allow_zero=True
    )
    minimum_return_pct = _finite_number(
        minimum_return_pct, "minimum_return_pct", allow_zero=True
    )
    maximum_quote_age_hours = _finite_number(
        maximum_quote_age_hours, "maximum_quote_age_hours", allow_zero=False
    )
    current_time = _aware_datetime(
        now if now is not None else datetime.now(timezone.utc), "now"
    )

    fresh_quotes = {}
    for index, quote in enumerate(quotes):
        record_name = "quote {}".format(index)
        if not isinstance(quote, dict):
            raise ArbitrageInputError(record_name + " must be a dictionary.")
        product = _required_text(quote, "product", record_name)
        market = _required_text(quote, "market", record_name)
        currency = _required_text(quote, "currency", record_name)
        unit = _required_text(quote, "unit", record_name)
        source = _required_text(quote, "source", record_name)
        if not isinstance(quote.get("is_synthetic"), bool):
            raise ArbitrageInputError(
                record_name + " requires a boolean is_synthetic flag."
            )
        price = _finite_number(
            quote.get("price_per_unit"),
            record_name + ".price_per_unit",
            allow_zero=False,
        )
        observed_at = _aware_datetime(
            quote.get("observed_at"), record_name + ".observed_at"
        )
        age_hours = (current_time - observed_at).total_seconds() / 3600
        if age_hours < 0:
            raise ArbitrageInputError(record_name + " is dated in the future.")
        if age_hours > maximum_quote_age_hours:
            continue

        key = (product, currency, unit, market)
        candidate = {
            "product": product,
            "market": market,
            "currency": currency,
            "unit": unit,
            "source": source,
            "is_synthetic": quote["is_synthetic"],
            "price_per_unit": price,
            "observed_at": observed_at,
            "age_hours": age_hours,
        }
        existing = fresh_quotes.get(key)
        candidate_tiebreak = (
            candidate["source"].casefold(),
            candidate["source"],
            candidate["price_per_unit"],
            candidate["is_synthetic"],
        )
        if existing is None or candidate["observed_at"] > existing["observed_at"]:
            fresh_quotes[key] = candidate
        elif candidate["observed_at"] == existing["observed_at"]:
            existing_tiebreak = (
                existing["source"].casefold(),
                existing["source"],
                existing["price_per_unit"],
                existing["is_synthetic"],
            )
            if candidate_tiebreak < existing_tiebreak:
                fresh_quotes[key] = candidate

    route_costs = {}
    for index, route in enumerate(routes):
        record_name = "route {}".format(index)
        if not isinstance(route, dict):
            raise ArbitrageInputError(record_name + " must be a dictionary.")
        origin = _required_text(route, "origin", record_name)
        destination = _required_text(route, "destination", record_name)
        currency = _required_text(route, "currency", record_name)
        source = _required_text(route, "source", record_name)
        unit = _required_text(route, "unit", record_name)
        if not isinstance(route.get("is_synthetic"), bool):
            raise ArbitrageInputError(
                record_name + " requires a boolean is_synthetic flag."
            )
        if origin == destination:
            raise ArbitrageInputError(
                record_name + " origin and destination must differ."
            )
        cost = _finite_number(
            route.get("transport_cost_per_unit"),
            record_name + ".transport_cost_per_unit",
            allow_zero=True,
        )
        key = (origin, destination, currency, unit)
        if key in route_costs:
            raise ArbitrageInputError(
                "Only one route cost per directed route, currency, and unit "
                "is supported."
            )
        route_costs[key] = {
            "cost": cost,
            "source": source,
            "is_synthetic": route["is_synthetic"],
            "unit": unit,
        }

    by_market_product = {}
    for quote in fresh_quotes.values():
        key = (quote["product"], quote["currency"], quote["unit"])
        by_market_product.setdefault(key, []).append(quote)

    opportunities = []
    for (product, currency, unit), product_quotes in by_market_product.items():
        for buy_quote in product_quotes:
            for sell_quote in product_quotes:
                if buy_quote["market"] == sell_quote["market"]:
                    continue
                route = route_costs.get(
                    (
                        buy_quote["market"],
                        sell_quote["market"],
                        currency,
                        unit,
                    )
                )
                if route is None:
                    route = route_costs.get(
                        (
                            buy_quote["market"],
                            sell_quote["market"],
                            currency,
                            None,
                        )
                    )
                if route is None:
                    continue

                gross_spread = (
                    sell_quote["price_per_unit"]
                    - buy_quote["price_per_unit"]
                )
                net_margin = gross_spread - route["cost"]
                return_pct = net_margin / buy_quote["price_per_unit"] * 100
                if (
                    net_margin < minimum_net_margin
                    or return_pct < minimum_return_pct
                ):
                    continue

                synthetic = (
                    buy_quote["is_synthetic"]
                    or sell_quote["is_synthetic"]
                    or route["is_synthetic"]
                )
                opportunities.append(
                    {
                        "product": product,
                        "currency": currency,
                        "unit": unit,
                        "origin": buy_quote["market"],
                        "destination": sell_quote["market"],
                        "buy_price_per_unit": buy_quote["price_per_unit"],
                        "sell_price_per_unit": sell_quote["price_per_unit"],
                        "gross_spread_per_unit": gross_spread,
                        "transport_cost_per_unit": route["cost"],
                        "route_cost_unit": route["unit"],
                        "estimated_net_margin_per_unit": net_margin,
                        "estimated_return_pct": return_pct,
                        "quote_age_hours": max(
                            buy_quote["age_hours"], sell_quote["age_hours"]
                        ),
                        "data_classification": (
                            "SYNTHETIC DEMONSTRATION"
                            if synthetic
                            else "EXTERNAL INPUT — SOURCE NOT VERIFIED"
                        ),
                        "buy_quote_source": buy_quote["source"],
                        "sell_quote_source": sell_quote["source"],
                        "route_cost_source": route["source"],
                    }
                )

    opportunities.sort(
        key=lambda item: (
            -item["estimated_net_margin_per_unit"],
            -item["estimated_return_pct"],
            item["product"],
            item["origin"],
            item["destination"],
        )
    )
    for rank, opportunity in enumerate(opportunities, start=1):
        opportunity["rank"] = rank
    return opportunities


def synthetic_demo_market_inputs(now=None, prices=None, route_costs=None):
    """Return fictional, configurable price and route examples for demonstration."""
    observed_at = _aware_datetime(
        now if now is not None else datetime.now(timezone.utc), "now"
    ).isoformat()
    if prices is None:
        prices = (2.50, 2.85, 4.10, 4.75)
    if route_costs is None:
        route_costs = (0.20, 0.45)
    if not isinstance(prices, (list, tuple)) or len(prices) != 4:
        raise ArbitrageInputError("prices must contain exactly four values.")
    if not isinstance(route_costs, (list, tuple)) or len(route_costs) != 2:
        raise ArbitrageInputError(
            "route_costs must contain exactly two values."
        )
    prices = [
        _finite_number(value, "demo price", allow_zero=False)
        for value in prices
    ]
    route_costs = [
        _finite_number(value, "demo route cost", allow_zero=True)
        for value in route_costs
    ]
    label = "synthetic demo fixture; not a market source"
    quotes = [
        {
            "product": "DEMO-PRODUCT-A",
            "market": "DEMO-MARKET-01",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "price_per_unit": prices[0],
            "observed_at": observed_at,
            "source": label,
            "is_synthetic": True,
        },
        {
            "product": "DEMO-PRODUCT-A",
            "market": "DEMO-MARKET-02",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "price_per_unit": prices[1],
            "observed_at": observed_at,
            "source": label,
            "is_synthetic": True,
        },
        {
            "product": "DEMO-PRODUCT-B",
            "market": "DEMO-MARKET-03",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "price_per_unit": prices[2],
            "observed_at": observed_at,
            "source": label,
            "is_synthetic": True,
        },
        {
            "product": "DEMO-PRODUCT-B",
            "market": "DEMO-MARKET-04",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "price_per_unit": prices[3],
            "observed_at": observed_at,
            "source": label,
            "is_synthetic": True,
        },
    ]
    routes = [
        {
            "origin": "DEMO-MARKET-01",
            "destination": "DEMO-MARKET-02",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "transport_cost_per_unit": route_costs[0],
            "source": label,
            "is_synthetic": True,
        },
        {
            "origin": "DEMO-MARKET-03",
            "destination": "DEMO-MARKET-04",
            "currency": "DEMO-CREDITS",
            "unit": "DEMO-UNIT",
            "transport_cost_per_unit": route_costs[1],
            "source": label,
            "is_synthetic": True,
        },
    ]
    return quotes, routes
