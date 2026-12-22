"""Keyset cursor encoding, decoding, and compound MongoDB sort-filter builders."""

import base64
import json
from datetime import datetime
from typing import Any

from bson import Decimal128, ObjectId

from app.shared.normalization import parse_decimal_money, to_decimal128


def d128_str(value: Any) -> str | None:
    if isinstance(value, Decimal128):
        return str(value.to_decimal())
    return str(value) if value is not None else None


def encode_cursor(sort_val: Any, doc_id: ObjectId) -> str:
    if isinstance(sort_val, datetime):
        encoded_val: str | None = sort_val.isoformat()
    elif isinstance(sort_val, Decimal128):
        encoded_val = str(sort_val.to_decimal())
    elif sort_val is not None:
        encoded_val = str(sort_val)
    else:
        encoded_val = None
    payload = {"s": encoded_val, "id": str(doc_id)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str | None) -> tuple[str | None, ObjectId | None]:
    if not cursor:
        return None, None
    try:
        raw = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        oid = ObjectId(raw["id"]) if raw.get("id") and ObjectId.is_valid(raw["id"]) else None
        s_val = str(raw["s"]) if raw.get("s") is not None else None
        return s_val, oid
    except Exception:
        return None, None


def build_keyset_clause(
    *,
    sort_field: str,
    last_s: str | None,
    last_id: ObjectId,
) -> dict[str, Any]:
    """Build descending compound keyset clause: (field < last) OR (field == last & _id < id)."""
    if sort_field == "created_at":
        if last_s:
            try:
                last_dt = datetime.fromisoformat(last_s)
                return {
                    "$or": [
                        {"created_at": {"$lt": last_dt}},
                        {"created_at": last_dt, "_id": {"$lt": last_id}},
                    ]
                }
            except ValueError:
                pass
        return {"_id": {"$lt": last_id}}

    if sort_field == "effective_data.total":
        last_dec = to_decimal128(parse_decimal_money(last_s))
        if last_dec is not None:
            return {
                "$or": [
                    {sort_field: {"$lt": last_dec}},
                    {sort_field: last_dec, "_id": {"$lt": last_id}},
                ]
            }
        return {"_id": {"$lt": last_id}}

    if last_s:
        return {
            "$or": [
                {sort_field: {"$lt": last_s}},
                {sort_field: last_s, "_id": {"$lt": last_id}},
            ]
        }
    return {"_id": {"$lt": last_id}}
