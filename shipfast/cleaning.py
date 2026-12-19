from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import pandas as pd

from shipfast.parsing import (
    normalize_phone,
    parse_amount,
    parse_date,
    parse_datetime,
    parse_weight,
)

VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}
CLEAN_COLUMNS = [
    "shipment_id",
    "customer_phone",
    "carrier_code",
    "origin_city",
    "dest_city",
    "created_at",
    "promised_date",
    "weight_kg",
    "cost",
    "currency",
    "status",
    "updated_at",
]
REJECT_COLUMNS = ["row", "shipment_id", "reason"]


def _normalize_status(value: str) -> str:
    s = value.strip().lower().replace("-", "_").replace(" ", "_")
    while "__" in s:
        s = s.replace("__", "_")
    if s == "canceled":
        return "cancelled"
    return s


def _carrier_codes(carriers: object) -> set[str]:
    if isinstance(carriers, dict) and "carriers" in carriers:
        items = carriers["carriers"]
    elif isinstance(carriers, dict):
        return {str(k).strip().upper() for k in carriers.keys()}
    else:
        items = carriers
    codes = set()
    for item in items:
        if isinstance(item, dict):
            codes.add(str(item["code"]).strip().upper())
        else:
            codes.add(str(item).strip().upper())
    return codes


def _city_lookup(cities: dict[str, list[str]]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canonical, aliases in cities.items():
        lookup[canonical.strip().casefold()] = canonical
        for alias in aliases:
            lookup[alias.strip().casefold()] = canonical
    return lookup


def clean_shipments(
    raw: pd.DataFrame,
    carriers: object,
    cities: dict[str, list[str]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    valid_carriers = _carrier_codes(carriers)
    city_map = _city_lookup(cities)

    rejects_rows: list[dict] = []
    latest_by_id: dict[str, tuple[datetime, int, dict]] = {}

    for row_num, rec in enumerate(raw.to_dict(orient="records"), start=1):
        sid = str(rec.get("shipment_id", "") or "").strip()
        if not sid:
            rejects_rows.append({"row": row_num, "shipment_id": "", "reason": "MISSING_ID"})
            continue

        updated_at = datetime.strptime(str(rec["updated_at"]).strip(), "%Y-%m-%d %H:%M:%S")
        prev = latest_by_id.get(sid)
        if prev is None or updated_at >= prev[0]:
            latest_by_id[sid] = (updated_at, row_num, rec)

    clean_rows: list[dict] = []

    for sid, (updated_at, row_num, rec) in latest_by_id.items():
        # 1. BAD_DATE
        try:
            created_at = parse_datetime(rec.get("created_at", ""))
            promised_date = parse_date(rec.get("promised_date", ""))
        except ValueError:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_DATE"})
            continue
        if created_at is None:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_DATE"})
            continue

        # 2. BAD_WEIGHT
        try:
            weight_kg = parse_weight(rec.get("weight_kg", ""))
        except ValueError:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_WEIGHT"})
            continue
        if weight_kg is None or weight_kg <= 0:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_WEIGHT"})
            continue

        # 3. BAD_COST
        try:
            cost = parse_amount(rec.get("cost", ""))
        except ValueError:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_COST"})
            continue
        if cost is None or cost <= Decimal("0"):
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_COST"})
            continue

        # 4. UNKNOWN_CARRIER
        carrier_code = str(rec.get("carrier_code", "") or "").strip().upper()
        if carrier_code not in valid_carriers:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "UNKNOWN_CARRIER"})
            continue

        # 5. UNKNOWN_CITY
        origin_raw = str(rec.get("origin_city", "") or "").strip().casefold()
        dest_raw = str(rec.get("dest_city", "") or "").strip().casefold()
        origin_city = city_map.get(origin_raw)
        dest_city = city_map.get(dest_raw)
        if origin_city is None or dest_city is None:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "UNKNOWN_CITY"})
            continue

        # 6. BAD_STATUS
        status = _normalize_status(str(rec.get("status", "") or ""))
        if status not in VALID_STATUSES:
            rejects_rows.append({"row": row_num, "shipment_id": sid, "reason": "BAD_STATUS"})
            continue

        clean_rows.append(
            {
                "shipment_id": sid,
                "customer_phone": normalize_phone(rec.get("customer_phone", "")),
                "carrier_code": carrier_code,
                "origin_city": origin_city,
                "dest_city": dest_city,
                "created_at": created_at,
                "promised_date": promised_date,
                "weight_kg": weight_kg,
                "cost": cost,
                "currency": str(rec.get("currency", "") or "").strip().upper(),
                "status": status,
                "updated_at": updated_at,
            }
        )

    clean_df = pd.DataFrame(clean_rows, columns=CLEAN_COLUMNS)
    if not clean_df.empty:
        clean_df = clean_df.sort_values("shipment_id", kind="mergesort").reset_index(drop=True)

    rejects_df = pd.DataFrame(rejects_rows, columns=REJECT_COLUMNS)
    if not rejects_df.empty:
        rejects_df = rejects_df.sort_values("row", kind="mergesort").reset_index(drop=True)

    return clean_df, rejects_df