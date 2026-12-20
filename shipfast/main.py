from __future__ import annotations

import argparse
import json
from pathlib import Path
import pandas as pd

from shipfast.api import ApiClient
from shipfast.cleaning import clean_shipments, read_shipments
from shipfast.events import delivery_metrics, read_events
from shipfast.load import load_shipments
from shipfast.report import carrier_report


def _fmt_dt(val) -> str:
    if pd.isna(val) or val is None:
        return ""
    return val.strftime("%Y-%m-%d %H:%M:%S")


def _fmt_date(val) -> str:
    if pd.isna(val) or val is None:
        return ""
    return val.strftime("%Y-%m-%d")


def _fmt_float(val, decimals: int) -> str:
    if pd.isna(val) or val is None:
        return ""
    return f"{float(val):.{decimals}f}"


def _fmt_bool(val) -> str:
    if pd.isna(val) or val is None:
        return ""
    return "true" if bool(val) else "false"


def run_pipeline(
    data_dir: Path,
    out_dir: Path,
    api_url: str,
    api_key: str,
    dsn: str | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    with (data_dir / "carriers.json").open("r", encoding="utf-8") as fh:
        carriers = json.load(fh)
    with (data_dir / "cities.json").open("r", encoding="utf-8") as fh:
        cities = json.load(fh)

    raw = read_shipments(data_dir / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    events, event_stats = read_events(data_dir / "events")
    metrics = delivery_metrics(clean, events)

    client = ApiClient(api_url, api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)
    customers = client.get_all_customers()

    if dsn:
        load_shipments(clean, dsn)

    # 1. clean_shipments.csv
    clean_out = clean.copy()
    clean_out["customer_phone"] = clean_out["customer_phone"].fillna("")
    clean_out["created_at"] = clean_out["created_at"].map(_fmt_dt)
    clean_out["promised_date"] = clean_out["promised_date"].map(_fmt_date)
    clean_out["weight_kg"] = clean_out["weight_kg"].map(lambda v: _fmt_float(v, 3))
    clean_out["cost"] = clean_out["cost"].map(lambda v: f"{v:.2f}" if v is not None else "")
    clean_out["updated_at"] = clean_out["updated_at"].map(_fmt_dt)
    clean_out.to_csv(out_dir / "clean_shipments.csv", index=False)

    # 2. rejects.csv
    rejects.to_csv(out_dir / "rejects.csv", index=False)

    # 3. delivery_metrics.csv
    metrics_out = metrics.copy()
    metrics_out["delivered_at"] = metrics_out["delivered_at"].map(_fmt_dt)
    metrics_out["transit_hours"] = metrics_out["transit_hours"].map(lambda v: _fmt_float(v, 2))
    metrics_out["on_time"] = metrics_out["on_time"].map(_fmt_bool)
    metrics_out.to_csv(out_dir / "delivery_metrics.csv", index=False)

    # 4. carrier_report.csv
    report_out = report.copy()
    report_out["on_time_rate"] = report_out["on_time_rate"].map(lambda v: _fmt_float(v, 4))
    report_out["avg_transit_hours"] = report_out["avg_transit_hours"].map(lambda v: _fmt_float(v, 2))
    report_out["revenue_usd"] = report_out["revenue_usd"].map(lambda v: _fmt_float(v, 2))
    report_out.to_csv(out_dir / "carrier_report.csv", index=False)

    # 5. summary.json
    rejects_by_reason = (
        rejects["reason"].value_counts().sort_index().to_dict() if not rejects.empty else {}
    )
    summary = {
        "rows_read": int(len(raw)),
        "clean": int(len(clean)),
        "rejected": int(len(rejects)),
        "rejects_by_reason": {str(k): int(v) for k, v in rejects_by_reason.items()},
        "events": event_stats,
        "customers": int(len(customers)),
    }
    with (out_dir / "summary.json").open("w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="ShipFast Week 2 ETL pipeline")
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--dsn", default=None)
    args = parser.parse_args()

    run_pipeline(args.data, args.out, args.api_url, args.api_key, args.dsn)


if __name__ == "__main__":
    main()