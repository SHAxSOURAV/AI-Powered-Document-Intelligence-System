"""Recursive BSON-to-JSON-safe serializer shared across validation modules."""

from typing import Any

from bson import Decimal128, ObjectId


def serialize_bson(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return str(value.to_decimal())
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, dict):
        return {k: serialize_bson(v) for k, v in value.items()}
    if isinstance(value, list):
        return [serialize_bson(item) for item in value]
    return value
