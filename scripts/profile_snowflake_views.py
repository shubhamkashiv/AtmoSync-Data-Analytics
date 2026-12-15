"""Profile the registered Snowflake summary views for dashboard planning."""

from __future__ import annotations

import json
import re

from sqlalchemy import text

from superset.app import create_app


VIEWS = (
    "CITY_WEATHER_SUMMARY",
    "COUNTRY_WEATHER_SUMMARY",
    "SHIPMENT_OVERVIEW",
    "SHIPMENT_RISK_SUMMARY",
    "SHIPMENT_ZONE_SUMMARY",
)
IDENTIFIER = re.compile(r"^[A-Z_][A-Z0-9_$]*$")
NUMERIC = re.compile(r"(DECIMAL|NUMERIC|NUMBER|FLOAT|DOUBLE|REAL|INT)", re.IGNORECASE)


def quote_identifier(value: str) -> str:
    if not IDENTIFIER.fullmatch(value):
        raise ValueError(f"Unexpected Snowflake identifier: {value!r}")
    return f'"{value}"'


app = create_app()

with app.app_context():
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db
    from superset.models.core import Database

    database = db.session.query(Database).filter_by(database_name="AtmoSync Snowflake").one()
    datasets = {
        dataset.table_name: dataset
        for dataset in db.session.query(SqlaTable)
        .filter_by(database_id=database.id, schema="ANALYTICS")
        .all()
    }
    missing = sorted(set(VIEWS).difference(datasets))
    if missing:
        raise RuntimeError(f"Snowflake datasets are not registered: {', '.join(missing)}")

    profile = {}
    with database.get_sqla_engine(schema="ANALYTICS", nullpool=True) as engine:
        with engine.connect() as connection:
            for view_name in VIEWS:
                dataset = datasets[view_name]
                columns = list(dataset.columns)
                select_parts = ["COUNT(*) AS __ROW_COUNT"]
                for column in columns:
                    name = column.column_name
                    identifier = quote_identifier(name)
                    select_parts.extend(
                        [
                            f"COUNT({identifier}) AS {quote_identifier(name + '__NONNULL')}",
                            f"COUNT(DISTINCT {identifier}) AS {quote_identifier(name + '__DISTINCT')}",
                        ]
                    )
                    if NUMERIC.search(column.type or ""):
                        select_parts.extend(
                            [
                                f"MIN({identifier}) AS {quote_identifier(name + '__MIN')}",
                                f"MAX({identifier}) AS {quote_identifier(name + '__MAX')}",
                                f"AVG({identifier}) AS {quote_identifier(name + '__AVG')}",
                                f"COUNT_IF({identifier} = 0) AS {quote_identifier(name + '__ZERO')}",
                                f"COUNT_IF({identifier} < 0) AS {quote_identifier(name + '__NEGATIVE')}",
                            ]
                        )

                query = (
                    f"SELECT {', '.join(select_parts)} "
                    f'FROM "ATMOSYNC_DB"."ANALYTICS".{quote_identifier(view_name)}'
                )
                result = connection.execute(text(query)).mappings().one()
                row = {str(name).upper(): value for name, value in result.items()}
                row_count = int(row["__ROW_COUNT"])
                details = []
                for column in columns:
                    name = column.column_name
                    nonnull = int(row[name + "__NONNULL"])
                    distinct = int(row[name + "__DISTINCT"])
                    item = {
                        "name": name,
                        "type": column.type,
                        "nonnull": nonnull,
                        "nulls": row_count - nonnull,
                        "distinct": distinct,
                    }
                    if NUMERIC.search(column.type or ""):
                        item.update(
                            {
                                "min": str(row[name + "__MIN"]) if row[name + "__MIN"] is not None else None,
                                "max": str(row[name + "__MAX"]) if row[name + "__MAX"] is not None else None,
                                "avg": str(row[name + "__AVG"]) if row[name + "__AVG"] is not None else None,
                                "zero_count": int(row[name + "__ZERO"] or 0),
                                "negative_count": int(row[name + "__NEGATIVE"] or 0),
                            }
                        )
                    details.append(item)

                categorical = [
                    column.column_name
                    for column in columns
                    if not NUMERIC.search(column.type or "")
                    or column.column_name == "RISK_LEVEL"
                ]
                categories = {}
                for name in categorical:
                    identifier = quote_identifier(name)
                    categories[name] = [
                        {"value": result[0], "rows": int(result[1])}
                        for result in connection.execute(
                            text(
                                f'SELECT {identifier}, COUNT(*) FROM "ATMOSYNC_DB"."ANALYTICS".'
                                f'{quote_identifier(view_name)} GROUP BY {identifier} '
                                f'ORDER BY COUNT(*) DESC NULLS LAST LIMIT 8'
                            )
                        )
                    ]

                profile[view_name] = {
                    "rows": row_count,
                    "columns": details,
                    "top_categories": categories,
                }

    print(json.dumps(profile, indent=2, default=str))
