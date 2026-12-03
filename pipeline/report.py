"""The two numbers the case asks for, plus a breakdown to sanity-check them.

IMPORTANT: the CSV has ONE ROW PER DIRECTOR/PARTNER, so one licence can appear several times.
Summing VehiclesSpecified over raw rows would count the same vehicles several times.
We first keep one row per licence, then sum.
"""
from sqlalchemy import text
from sqlalchemy.engine import Engine


def build_report(engine: Engine, valid_statuses: list[str], goods_prefix: str) -> dict:
    status_params = {f"s{i}": s for i, s in enumerate(valid_statuses)}
    status_list = ", ".join(f":s{i}" for i in range(len(valid_statuses)))
    params = {**status_params, "prefix": goods_prefix + "%"}

    hgv_sql = f"""
        WITH one_row_per_licence AS (
            SELECT licence_number,
                   MAX(licence_status)     AS licence_status,
                   MAX(vehicles_specified) AS vehicles_specified
            FROM licence_records
            GROUP BY licence_number
        )
        SELECT COALESCE(SUM(vehicles_specified), 0)
        FROM one_row_per_licence
        WHERE licence_number LIKE :prefix          -- goods (HGV) licences start with 'O'; PSV with 'P'
          AND licence_status IN ({status_list})    -- only valid / active licences
    """
    naive_sql = f"""
        SELECT COALESCE(SUM(vehicles_specified), 0) FROM licence_records
        WHERE licence_number LIKE :prefix AND licence_status IN ({status_list})
    """
    with engine.connect() as conn:
        return {
            "rows_in_database": conn.execute(text("SELECT COUNT(*) FROM licence_records")).scalar_one(),
            "distinct_licences": conn.execute(
                text("SELECT COUNT(DISTINCT licence_number) FROM licence_records")).scalar_one(),
            "hgv_vehicles_specified_valid": conn.execute(text(hgv_sql), params).scalar_one(),
            "naive_sum_without_dedup (wrong)": conn.execute(text(naive_sql), params).scalar_one(),
            "rows_by_status": dict(conn.execute(text(
                "SELECT licence_status, COUNT(*) FROM licence_records "
                "GROUP BY licence_status ORDER BY 2 DESC")).all()),
            "licences_by_prefix": dict(conn.execute(text(
                "SELECT SUBSTR(licence_number, 1, 1), COUNT(DISTINCT licence_number) "
                "FROM licence_records GROUP BY 1 ORDER BY 2 DESC")).all()),
        }


def print_report(report: dict) -> None:
    print("\n========== REPORT ==========")
    for key, value in report.items():
        print(f"{key}: {value}")
    print("============================\n")
