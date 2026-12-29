"""The base of an answer that a reader may get in part (GDR 0023)."""

from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.json_schema import SkipJsonSchema

# A field that this reader may not read is missing. It is never null for that reason, so the description says
# nothing about null.
Withheld = SkipJsonSchema[None]


def _without_empty_default(schema: dict[str, Any]) -> None:
    for field in schema.get("properties", {}).values():
        if field.get("default", "") is None:
            del field["default"]


class Answer(BaseModel):
    """A field that the answer does not know is an error, and no value is converted: an amount stays as it is."""

    # An error about a value is logged, and the value can be an amount.
    model_config = ConfigDict(
        extra="forbid", strict=True, hide_input_in_errors=True, json_schema_extra=_without_empty_default
    )
