"""Anthropic strict JSON schema builder and response validation helpers."""

from typing import Any

from anthropic import transform_schema
from pydantic import BaseModel


def _compact_strict_schema(node: Any) -> Any:
    """Rewrite nullable anyOf to type arrays and mark all properties required."""
    if isinstance(node, dict):
        if "anyOf" in node and len(node["anyOf"]) == 2:
            types = [item.get("type") for item in node["anyOf"] if isinstance(item, dict)]
            if len(types) == 2 and "null" in types:
                other = next((t for t in types if t != "null"), None)
                if isinstance(other, str):
                    node = {k: v for k, v in node.items() if k != "anyOf"}
                    node["type"] = [other, "null"]
        result = {k: _compact_strict_schema(v) for k, v in node.items()}
        if result.get("type") == "object" and isinstance(result.get("properties"), dict):
            result["required"] = list(result["properties"].keys())
            result["additionalProperties"] = False
        return result
    if isinstance(node, list):
        return [_compact_strict_schema(item) for item in node]
    return node


def build_strict_output_config(model_cls: type[BaseModel]) -> dict[str, Any]:
    """Build Anthropic GA output_config.format JSON schema with zero optional properties."""
    schema = _compact_strict_schema(transform_schema(model_cls))
    return {"format": {"type": "json_schema", "schema": schema}}


def parse_text_to_model(raw_text: str, model_cls: type[BaseModel]) -> Any:
    text = raw_text.strip()
    if not text:
        return None
    return model_cls.model_validate_json(text)
