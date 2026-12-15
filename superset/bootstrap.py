"""Initialize Superset admin, read-only data access, and AtmoSync dashboard."""

import json
import os
from uuid import uuid4


DATABASE_NAME = "AtmoSync PostgreSQL (read-only)"
DATASET_NAME = "mart_live_monitoring"
CHART_NAME = "AtmoSync Current Container Monitoring"
DASHBOARD_NAME = "AtmoSync Live Container Monitoring"
CHART_COLUMNS = [
    "container_id",
    "product",
    "origin",
    "destination",
    "last_reading_at",
    "temperature_c",
    "humidity_pct",
    "vibration_g",
    "operational_status",
]


def _dashboard_layout(chart_id, slice_name, chart_uuid=None):
    """Build the Superset v6 layout, including required row metadata."""
    chart_uuid = chart_uuid or str(uuid4())
    return {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {
            "id": "GRID_ID",
            "type": "GRID",
            "parents": ["ROOT_ID"],
            "children": ["ROW-1"],
        },
        "ROW-1": {
            "id": "ROW-1",
            "type": "ROW",
            "parents": ["ROOT_ID", "GRID_ID"],
            "children": ["CHART-1"],
            "meta": {},
        },
        "CHART-1": {
            "id": "CHART-1",
            "type": "CHART",
            "parents": ["ROOT_ID", "GRID_ID", "ROW-1"],
            "meta": {
                "chartId": chart_id,
                "sliceName": slice_name,
                "uuid": chart_uuid,
                "width": 12,
                "height": 50,
            },
        },
    }


def _append_chart_to_dashboard(layout_json, chart_id, slice_name, chart_uuid):
    """Append the managed monitoring chart without replacing other dashboard content."""
    layout = json.loads(layout_json) if isinstance(layout_json, str) else layout_json
    if not isinstance(layout, dict):
        raise RuntimeError("The existing Superset dashboard layout is invalid.")
    for component in layout.values():
        if (
            isinstance(component, dict)
            and component.get("type") == "CHART"
            and component.get("meta", {}).get("chartId") == chart_id
        ):
            return layout

    rows = [
        component
        for component in layout.values()
        if isinstance(component, dict) and component.get("type") == "ROW"
    ]
    if not rows:
        raise RuntimeError(
            "The existing Superset dashboard has no row for chart placement."
        )
    row = rows[0]
    row.setdefault("meta", {})
    chart_key = "CHART-ATMOSYNC-MONITOR"
    if chart_key in layout:
        raise RuntimeError(
            "The Superset dashboard already uses the managed chart layout key."
        )
    row.setdefault("children", []).append(chart_key)
    parents = row.get("parents", [])
    layout[chart_key] = {
        "id": chart_key,
        "type": "CHART",
        "parents": list(parents) + [row.get("id")],
        "meta": {
            "chartId": chart_id,
            "sliceName": slice_name,
            "uuid": chart_uuid,
            "width": 12,
            "height": 50,
        },
    }
    return layout


def _required_environment(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError("{} must be configured.".format(name))
    return value


def _provision_readonly_role():
    import psycopg2
    from psycopg2 import sql

    role_name = _required_environment("SUPERSET_DATA_USER")
    role_password = _required_environment("SUPERSET_DATA_PASSWORD")
    database_name = _required_environment("POSTGRES_DB")
    connection = psycopg2.connect(
        host=os.environ.get("DATABASE_HOST", "postgres"),
        port=int(os.environ.get("DATABASE_PORT", "5432")),
        dbname=database_name,
        user=_required_environment("POSTGRES_USER"),
        password=_required_environment("POSTGRES_PASSWORD"),
        connect_timeout=5,
    )
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT oid FROM pg_roles WHERE rolname = %s",
                (role_name,),
            )
            existing_role = cursor.fetchone()
            role_oid = existing_role[0] if existing_role is not None else None
            if role_oid is not None:
                cursor.execute(
                    "SELECT EXISTS ("
                    "SELECT 1 FROM pg_auth_members "
                    "WHERE roleid = %s OR member = %s"
                    ")",
                    (role_oid, role_oid),
                )
                if cursor.fetchone()[0]:
                    raise RuntimeError(
                        "The Superset reader role has unexpected role memberships."
                    )
                cursor.execute(
                    "SELECT EXISTS ("
                    "SELECT 1 FROM pg_class WHERE relowner = %s "
                    "UNION ALL SELECT 1 FROM pg_namespace WHERE nspowner = %s "
                    "UNION ALL SELECT 1 FROM pg_database WHERE datdba = %s"
                    ")",
                    (role_oid, role_oid, role_oid),
                )
                if cursor.fetchone()[0]:
                    raise RuntimeError(
                        "The Superset reader role owns database objects."
                    )
            if existing_role is None:
                cursor.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN PASSWORD %s NOSUPERUSER "
                        "NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION "
                        "NOBYPASSRLS"
                    ).format(sql.Identifier(role_name)),
                    (role_password,),
                )
            else:
                cursor.execute(
                    sql.SQL(
                        "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
                    ).format(sql.Identifier(role_name))
                )
                cursor.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD %s").format(
                        sql.Identifier(role_name)
                    ),
                    (role_password,),
                )

            cursor.execute(
                sql.SQL(
                    "REVOKE ALL PRIVILEGES ON DATABASE {} FROM {}"
                ).format(
                    sql.Identifier(database_name),
                    sql.Identifier(role_name),
                )
            )
            cursor.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(database_name),
                    sql.Identifier(role_name),
                )
            )
            cursor.execute(
                sql.SQL("REVOKE TEMP ON DATABASE {} FROM PUBLIC").format(
                    sql.Identifier(database_name)
                )
            )
            cursor.execute(
                sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(
                    sql.Identifier(role_name)
                )
            )
            cursor.execute(
                sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
                    sql.Identifier(role_name)
                )
            )
            for object_kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
                cursor.execute(
                    sql.SQL(
                        "REVOKE ALL PRIVILEGES ON ALL {} IN SCHEMA public FROM {}"
                    ).format(
                        sql.SQL(object_kind),
                        sql.Identifier(role_name),
                    )
                )
            cursor.execute(
                sql.SQL(
                    "GRANT SELECT ON TABLE public.mart_live_monitoring TO {}"
                ).format(sql.Identifier(role_name))
            )
    finally:
        connection.close()


def _readonly_database_uri():
    from sqlalchemy.engine import URL

    return URL.create(
        "postgresql+psycopg2",
        username=_required_environment("SUPERSET_DATA_USER"),
        password=_required_environment("SUPERSET_DATA_PASSWORD"),
        host=os.environ.get("DATABASE_HOST", "postgres"),
        port=int(os.environ.get("DATABASE_PORT", "5432")),
        database=_required_environment("POSTGRES_DB"),
        query={"options": "-c default_transaction_read_only=on"},
    ).render_as_string(hide_password=False)


def _assert_readonly_connection(connection, expected_user):
    from sqlalchemy import text

    result = connection.execute(
        text(
            """
            SELECT current_user AS username,
                   role.rolsuper,
                   role.rolcreatedb,
                   role.rolcreaterole,
                   role.rolreplication,
                   role.rolbypassrls,
                   role.rolinherit,
                   EXISTS (
                       SELECT 1 FROM pg_auth_members membership
                       WHERE membership.roleid = role.oid
                          OR membership.member = role.oid
                   ) AS has_memberships,
                   has_database_privilege(
                       current_user, current_database(), 'CONNECT'
                   ) AS can_connect,
                   has_database_privilege(
                       current_user, current_database(), 'CREATE'
                   ) AS can_create_database_objects,
                   has_database_privilege(
                       current_user, current_database(), 'TEMP'
                   ) AS can_create_temp_objects,
                   has_schema_privilege(
                       current_user, 'public', 'USAGE'
                   ) AS can_use_public_schema,
                   has_schema_privilege(
                       current_user, 'public', 'CREATE'
                   ) AS can_create_in_public_schema,
                   has_table_privilege(
                       current_user, 'public.mart_live_monitoring', 'SELECT'
                   ) AS can_select_monitoring_view,
                   has_table_privilege(
                       current_user, 'public.mart_live_monitoring', 'INSERT'
                   ) AS can_insert_monitoring_view,
                   has_table_privilege(
                       current_user, 'public.mart_live_monitoring', 'UPDATE'
                   ) AS can_update_monitoring_view,
                   has_table_privilege(
                       current_user, 'public.mart_live_monitoring', 'DELETE'
                   ) AS can_delete_monitoring_view,
                   has_table_privilege(
                       current_user, 'public.mart_live_monitoring', 'TRUNCATE'
                   ) AS can_truncate_monitoring_view,
                   EXISTS (
                       SELECT 1
                       FROM pg_class AS rel
                       JOIN pg_namespace AS ns
                         ON ns.oid = rel.relnamespace
                       WHERE ns.nspname = 'public'
                         AND rel.relkind IN ('r', 'p', 'v', 'm', 'f')
                         AND rel.relname <> 'mart_live_monitoring'
                         AND (
                             has_table_privilege(
                                 current_user, rel.oid, 'SELECT'
                             )
                             OR has_table_privilege(
                                 current_user, rel.oid, 'INSERT'
                             )
                             OR has_table_privilege(
                                 current_user, rel.oid, 'UPDATE'
                             )
                             OR has_table_privilege(
                                 current_user, rel.oid, 'DELETE'
                             )
                             OR has_table_privilege(
                                 current_user, rel.oid, 'TRUNCATE'
                             )
                         )
                   ) AS has_other_public_object_privileges
            FROM pg_roles role
            WHERE role.rolname = current_user
            """
        )
    ).mappings().one()
    expected_true = (
        "can_connect",
        "can_use_public_schema",
        "can_select_monitoring_view",
    )
    expected_false = (
        "rolsuper",
        "rolcreatedb",
        "rolcreaterole",
        "rolreplication",
        "rolbypassrls",
        "rolinherit",
        "has_memberships",
        "can_create_database_objects",
        "can_create_temp_objects",
        "can_create_in_public_schema",
        "can_insert_monitoring_view",
        "can_update_monitoring_view",
        "can_delete_monitoring_view",
        "can_truncate_monitoring_view",
        "has_other_public_object_privileges",
    )
    if (
        result["username"] != expected_user
        or any(not result[name] for name in expected_true)
        or any(result[name] for name in expected_false)
    ):
        raise RuntimeError(
            "Superset PostgreSQL reader role privileges failed verification."
        )


def _api_request(
    client, method, endpoint, token, payload=None, csrf_token=None
):
    headers = {"Authorization": "Bearer " + token}
    if csrf_token:
        headers["X-CSRFToken"] = csrf_token
    response = client.open(
        endpoint,
        method=method,
        headers=headers,
        json=payload,
    )
    body = response.get_json(silent=True) or {}
    if response.status_code not in (200, 201):
        raise RuntimeError(
            "Superset {} {} failed with HTTP {}: {}".format(
                method,
                endpoint,
                response.status_code,
                body.get("message") or body.get("errors") or "request rejected",
            )
        )
    return body.get("result")


def _find_object(client, endpoint, token, name_field, name, csrf_token):
    page = 0
    matches = []
    while True:
        result = _api_request(
            client,
            "GET",
            "{}?q=(page:{},page_size:100)".format(endpoint, page),
            token,
            csrf_token=csrf_token,
        )
        if not isinstance(result, list):
            raise RuntimeError(
                "Superset returned an invalid object list for {}.".format(
                    endpoint
                )
            )
        matches.extend(item for item in result if item.get(name_field) == name)
        if len(result) < 100:
            break
        page += 1
    if len(matches) > 1:
        raise RuntimeError(
            "Multiple Superset objects are named {!r}.".format(name)
        )
    return matches[0] if matches else None


def _seed_dashboard(client, token, csrf_token, database_id):
    dataset = _find_object(
        client,
        "/api/v1/dataset/",
        token,
        "table_name",
        DATASET_NAME,
        csrf_token,
    )
    if dataset is None:
        dataset = _api_request(
            client,
            "POST",
            "/api/v1/dataset/",
            token,
            {
                "database": database_id,
                "schema": "public",
                "table_name": DATASET_NAME,
            },
            csrf_token,
        )
        print("Created Superset dataset {}.".format(DATASET_NAME))
    elif (
        dataset.get("schema") != "public"
        or dataset.get("database", {}).get("id") != database_id
    ):
        raise RuntimeError(
            "The existing Superset dataset does not use the expected "
            "AtmoSync database and schema."
        )

    chart = _find_object(
        client,
        "/api/v1/chart/",
        token,
        "slice_name",
        CHART_NAME,
        csrf_token,
    )
    if chart is None:
        chart = _api_request(
            client,
            "POST",
            "/api/v1/chart/",
            token,
            {
                "datasource_id": dataset["id"],
                "datasource_type": "table",
                "slice_name": CHART_NAME,
                "viz_type": "table",
                "params": json.dumps(
                    {
                        "datasource": "{}__table".format(dataset["id"]),
                        "viz_type": "table",
                        "query_mode": "raw",
                        "all_columns": CHART_COLUMNS,
                        "row_limit": 1000,
                        "server_pagination": True,
                        "server_page_length": 20,
                    }
                ),
            },
            csrf_token,
        )
        print("Created Superset chart {}.".format(CHART_NAME))
    elif (
        chart.get("datasource_id") != dataset["id"]
        or chart.get("datasource_type") != "table"
    ):
        raise RuntimeError(
            "The existing Superset chart is not bound to the monitoring dataset."
        )

    dashboard = _find_object(
        client,
        "/api/v1/dashboard/",
        token,
        "dashboard_title",
        DASHBOARD_NAME,
        csrf_token,
    )
    if dashboard is None:
        dashboard = _api_request(
            client,
            "POST",
            "/api/v1/dashboard/",
            token,
            {
                "dashboard_title": DASHBOARD_NAME,
                "published": True,
                "position_json": json.dumps(
                    _dashboard_layout(
                        chart["id"], CHART_NAME, chart.get("uuid")
                    )
                ),
                "json_metadata": json.dumps(
                    {
                        "color_scheme_domain": [],
                        "shared_label_colors": [],
                        "map_label_colors": {},
                        "label_colors": {},
                    }
                ),
            },
            csrf_token,
        )
        print("Created and published Superset dashboard {}.".format(DASHBOARD_NAME))
    else:
        dashboard = _api_request(
            client,
            "GET",
            "/api/v1/dashboard/{}".format(dashboard["id"]),
            token,
            csrf_token=csrf_token,
        )
        layout = _append_chart_to_dashboard(
            dashboard.get("position_json") or {},
            chart["id"],
            CHART_NAME,
            chart.get("uuid") or str(uuid4()),
        )
        if layout != (
            json.loads(dashboard["position_json"])
            if isinstance(dashboard.get("position_json"), str)
            else dashboard.get("position_json")
        ):
            _api_request(
                client,
                "PUT",
                "/api/v1/dashboard/{}".format(dashboard["id"]),
                token,
                {
                    "position_json": json.dumps(layout),
                    "dashboard_title": dashboard["dashboard_title"],
                    "published": dashboard.get("published", True),
                },
                csrf_token,
            )
            print("Added the missing monitoring chart to the existing dashboard.")

    linked_dashboards = chart.get("dashboards") or []
    if not any(item.get("id") == dashboard["id"] for item in linked_dashboards):
        dashboard_ids = [
            item["id"]
            for item in linked_dashboards
            if isinstance(item, dict) and item.get("id") is not None
        ]
        dashboard_ids.append(dashboard["id"])
        _api_request(
            client,
            "PUT",
            "/api/v1/chart/{}".format(chart["id"]),
            token,
            {"dashboards": dashboard_ids},
            csrf_token,
        )

    print(
        "Superset dashboard ready: dataset={}, chart={}, dashboard={}, published={}".format(
            dataset["id"],
            chart["id"],
            dashboard["id"],
            dashboard.get("published", True),
        )
    )


def main():
    username = _required_environment("SUPERSET_ADMIN_USERNAME")
    password = _required_environment("SUPERSET_ADMIN_PASSWORD")
    email = _required_environment("SUPERSET_ADMIN_EMAIL")
    from superset.app import create_app

    app = create_app()

    with app.app_context():
        from sqlalchemy import text
        from superset.extensions import db
        from superset.models.core import Database

        _provision_readonly_role()

        security_manager = app.appbuilder.sm
        admin_role = security_manager.find_role("Admin")
        if admin_role is None:
            raise RuntimeError("Superset Admin role was not initialized.")

        user = security_manager.find_user(username=username)
        if user is None:
            created = security_manager.add_user(
                username=username,
                first_name="AtmoSync",
                last_name="Admin",
                email=email,
                role=admin_role,
                password=password,
            )
            if not created:
                raise RuntimeError("Superset admin user creation failed.")
        elif admin_role not in user.roles:
            raise RuntimeError(
                "The configured Superset user exists without the Admin role."
            )

        database = (
            db.session.query(Database)
            .filter_by(database_name=DATABASE_NAME)
            .one_or_none()
        )
        if database is None:
            database = Database(database_name=DATABASE_NAME)
        database.set_sqlalchemy_uri(_readonly_database_uri())
        database.expose_in_sqllab = True
        database.allow_run_async = False
        database.allow_file_upload = False
        database.allow_ctas = False
        database.allow_cvas = False
        database.allow_dml = False
        db.session.add(database)
        db.session.commit()

        with database.get_sqla_engine() as engine:
            with engine.connect() as connection:
                _assert_readonly_connection(
                    connection,
                    _required_environment("SUPERSET_DATA_USER"),
                )
                mart_rows = connection.execute(
                    text("SELECT COUNT(*) FROM public.mart_live_monitoring")
                ).scalar_one()
                read_only = connection.execute(
                    text("SHOW default_transaction_read_only")
                ).scalar_one()
                if read_only != "on":
                    raise RuntimeError(
                        "Superset's AtmoSync data connection is not read-only."
                    )

        database_id = database.id

    client = app.test_client()
    login = client.post(
        "/api/v1/security/login",
        json={
            "username": username,
            "password": password,
            "provider": "db",
            "refresh": True,
        },
    )
    token = (login.get_json(silent=True) or {}).get("access_token")
    if login.status_code != 200 or not token:
        raise RuntimeError(
            "Superset admin authentication failed during dashboard bootstrap."
        )
    csrf_response = client.get(
        "/api/v1/security/csrf_token/",
        headers={"Authorization": "Bearer " + token},
    )
    csrf_token = (csrf_response.get_json(silent=True) or {}).get("result")
    if csrf_response.status_code != 200 or not csrf_token:
        raise RuntimeError(
            "Superset did not issue a CSRF token for dashboard bootstrap."
        )
    _seed_dashboard(client, token, csrf_token, database_id)

    print(
        "Superset verified read-only access; "
        "mart_live_monitoring rows: {}".format(mart_rows)
    )


if __name__ == "__main__":
    main()
