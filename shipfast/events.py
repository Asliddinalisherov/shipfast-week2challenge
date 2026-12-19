from __future__ import annotations

import json
from pathlib import Path
import pandas as pd

from shipfast.parsing import parse_datetime

REQUIRED_FIELDS = ("event_id", "shipment_id", "type", "ts")
EVENT_COLUMNS = ["event_id", "shipment_id", "type", "ts"]
METRIC_COLUMNS = ["shipment_id", "delivered_at", "transit_hours", "on_time"]


def read_events(folder: str | Path) -> tuple[pd.DataFrame, dict[str, int]]:
    folder_path = Path(folder)
    jsonl_files = sorted(p for p in folder_path.iterdir() if p.is_file() and p.suffix == ".jsonl")

    stats = {
        "files": len(jsonl_files),
        "lines": 0,
        "bad_lines": 0,
        "duplicates": 0,
        "events": 0,
    }
    seen_ids: set[str] = set()
    rows: list[dict] = []

    for path in jsonl_files:
        with path.open("r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                stats["lines"] += 1

                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    stats["bad_lines"] += 1
                    continue

                if not isinstance(obj, dict):
                    stats["bad_lines"] += 1
                    continue

                if any(
                    k not in obj or obj[k] is None or (isinstance(obj[k], str) and not obj[k].strip())
                    for k in REQUIRED_FIELDS
                ):
                    stats["bad_lines"] += 1
                    continue

                try:
                    ts = parse_datetime(str(obj["ts"]))
                except ValueError:
                    stats["bad_lines"] += 1
                    continue
                if ts is None:
                    stats["bad_lines"] += 1
                    continue

                event_id = str(obj["event_id"]).strip()
                if event_id in seen_ids:
                    stats["duplicates"] += 1
                    continue
                seen_ids.add(event_id)

                rows.append(
                    {
                        "event_id": event_id,
                        "shipment_id": str(obj["shipment_id"]).strip(),
                        "type": str(obj["type"]).strip(),
                        "ts": ts,
                    }
                )

    events_df = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    if not events_df.empty:
        events_df = events_df.sort_values(["ts", "event_id"], kind="mergesort").reset_index(drop=True)

    stats["events"] = len(events_df)
    return events_df, stats


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    if clean.empty:
        return pd.DataFrame(columns=METRIC_COLUMNS)

    delivered_by_sid: dict[str, list] = {}
    if not events.empty:
        deliv = events[events["type"] == "delivered"]
        for sid, ts in zip(deliv["shipment_id"], deliv["ts"]):
            delivered_by_sid.setdefault(sid, []).append(ts)

    out_rows: list[dict] = []
    for row in clean.sort_values("shipment_id", kind="mergesort").itertuples(index=False):
        delivered_at = None
        if row.status != "cancelled":
            candidates = [ts for ts in delivered_by_sid.get(row.shipment_id, []) if ts >= row.created_at]
            if candidates:
                delivered_at = min(candidates)

        if delivered_at is not None:
            transit_hours = round((delivered_at - row.created_at).total_seconds() / 3600.0, 2)
            on_time = (
                bool(delivered_at.date() <= row.promised_date)
                if pd.notna(row.promised_date) and row.promised_date is not None
                else None
            )
        else:
            transit_hours = None
            on_time = None

        out_rows.append(
            {
                "shipment_id": row.shipment_id,
                "delivered_at": delivered_at,
                "transit_hours": transit_hours,
                "on_time": on_time,
            }
        )

    return pd.DataFrame(out_rows, columns=METRIC_COLUMNS)