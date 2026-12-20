from __future__ import annotations

from datetime import date
from typing import Callable
import pandas as pd

REPORT_COLUMNS = [
    "carrier_code",
    "carrier_name",
    "shipments",
    "delivered",
    "on_time_rate",
    "avg_transit_hours",
    "revenue_usd",
]


def carrier_report(
    clean: pd.DataFrame,
    metrics: pd.DataFrame,
    carriers: object,
    get_rate: Callable[[date, str], float],
) -> pd.DataFrame:
    carrier_list = carriers["carriers"] if isinstance(carriers, dict) and "carriers" in carriers else carriers
    carrier_list = sorted(carrier_list, key=lambda c: str(c["code"]).strip().upper())

    if clean.empty:
        merged = pd.DataFrame()
    else:
        active = clean[clean["status"] != "cancelled"].copy()
        merged = active.merge(metrics, on="shipment_id", how="left")

    rows: list[dict] = []
    for c in carrier_list:
        code = str(c["code"]).strip().upper()
        name = c["name"]

        if merged.empty:
            sub = pd.DataFrame()
        else:
            sub = merged[merged["carrier_code"] == code]

        shipments_cnt = len(sub)
        if shipments_cnt == 0:
            rows.append(
                {
                    "carrier_code": code,
                    "carrier_name": name,
                    "shipments": 0,
                    "delivered": 0,
                    "on_time_rate": None,
                    "avg_transit_hours": None,
                    "revenue_usd": 0.0,
                }
            )
            continue

        delivered_sub = sub[sub["delivered_at"].notna()]
        delivered_cnt = len(delivered_sub)

        on_time_sub = sub[sub["on_time"].notna()]
        on_time_rate = (
            round(float(on_time_sub["on_time"].astype(bool).sum()) / len(on_time_sub), 4)
            if len(on_time_sub) > 0
            else None
        )

        avg_transit_hours = (
            round(float(delivered_sub["transit_hours"].astype(float).mean()), 2)
            if delivered_cnt > 0
            else None
        )

        revenue = 0.0
        for r in sub.itertuples(index=False):
            rate = get_rate(r.created_at.date(), r.currency)
            revenue += float(r.cost) / float(rate)
        revenue_usd = round(revenue, 2)

        rows.append(
            {
                "carrier_code": code,
                "carrier_name": name,
                "shipments": shipments_cnt,
                "delivered": delivered_cnt,
                "on_time_rate": on_time_rate,
                "avg_transit_hours": avg_transit_hours,
                "revenue_usd": revenue_usd,
            }
        )

    return pd.DataFrame(rows, columns=REPORT_COLUMNS)