"""Exercise HTTP search against the same two-source fixture with independent expectations."""

from contextlib import closing
import os
import sqlite3

from cohesive_evals.evidence import dump
from cohesive_evals.http_client import HttpClient
from cohesive_evals.runtime import host, kestrel_url, run


def page_ids(response, *expected):
    """Verify the HTTP status and the exact page of load identities."""
    status, body = response
    return (status == 200 and isinstance(body, list)
            and all(isinstance(row, dict) for row in body)
            and [row.get("loadId") for row in body] == list(expected))


def query_error(response, code):
    """Require the public error code and status together."""
    status, body = response
    return status == 400 and isinstance(body, dict) and body.get("code") == code


def check_http(dotnet, workspace, oracle, report_dir, mode):
    """Launch the candidate API, retain exchanges and check the public behavior."""
    database = report_dir / "http-data"
    database.mkdir()
    run(dotnet, oracle, "--seed-database", database, cwd=workspace)
    operations = database / "operations.db"
    customers = database / "customers.db"
    environment = dict(os.environ, DOTNET_ENVIRONMENT="Production", ASPNETCORE_ENVIRONMENT="Production",
                       LoadSearch__OperationsPath=str(operations), LoadSearch__CustomersPath=str(customers))
    api = workspace / "tools/LoadSearch.Api/bin/Debug/net10.0/LoadSearch.Api.dll"
    observations = []
    with host([dotnet, str(api), "--urls", "http://127.0.0.1:0"], workspace, report_dir, environment) as process:
        client = HttpClient(kestrel_url(process, report_dir / "host.log", 0))

        def get(path):
            """Record the candidate status and JSON before comparing it to an expectation."""
            status, body = client.request("GET", path)
            observations.append({"path": path, "status": status, "body": body})
            return status, body

        if mode == "baseline":
            checks = {"LSM-HTTP-000": get("/health") == (200, {"status": "ready"})
                      and get("/loads") == (404, None)}
        else:
            checks = endpoint_checks(get, operations, customers, mode)
    dump(report_dir / "http.json", {"observations": observations, "checks": checks})
    return checks


def endpoint_checks(get, operations, customers, mode):
    """Score page shape, order, errors, and freshness with SQL writes independent of the app."""
    whole = get("/loads")
    correct_rows = page_ids(whole, "Z", "D", "B", "M", "N")
    first = whole[1][0] if correct_rows else {}
    west_first = get("/loads?region=West&pageSize=2")
    west_second = get("/loads?region=West&offset=2&pageSize=2")
    page_error = "invalid-page-size" if mode.startswith("control") else "invalid-query"
    checks = {
        "LSM-HTTP-001": correct_rows and first.get("equipmentType") == "Van"
        and first.get("stops") == [{"id": "S1", "sequence": 1}, {"id": "S8", "sequence": 8}],
        "LSM-HTTP-002": page_ids(west_first, "Z", "B") and page_ids(west_second, "N"),
        "LSM-HTTP-003": page_ids(get("/loads?region=West&offset=20&pageSize=2"))
        and page_ids(get("/loads?region=unmatched")),
        "LSM-HTTP-004": all(query_error(get(path), page_error) for path in (
            "/loads?pageSize=0", "/loads?pageSize=101", "/loads?pageSize=1.5", "/loads?pageSize=1&pageSize=2")),
        "LSM-HTTP-005": all(query_error(get(path), "invalid-query") for path in (
            "/loads?offset=-1", "/loads?offset=x&pageSize=0", "/loads?region=East&region=West")),
    }

    more = [(f"X{index:02}", "B", None, 6 + index) for index in range(25)]
    with closing(sqlite3.connect(operations)) as connection, connection:
        connection.executemany("INSERT INTO loads VALUES (?, ?, ?, ?)", more)
    ordered = ["Z", "D", "B", "M", "N", *(row[0] for row in more)]
    checks["LSM-HTTP-006"] = page_ids(get("/loads"), *ordered[:20]) and page_ids(
        get("/loads?offset=19&pageSize=100"), *ordered[19:])

    with closing(sqlite3.connect(customers)) as connection, connection:
        connection.execute("DELETE FROM customers WHERE id = 'A'")
    checks["LSM-HTTP-007"] = get("/loads?region=unmatched") == (
        422, {"code": "missing-required-relation", "relationship": "Customer", "referenceId": "A"})
    return checks
