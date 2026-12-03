"""Validation and input schemas for JSON image geometry."""

from typing import Annotated

from pydantic import BeforeValidator, StrictInt, WithJsonSchema


def normalize_integral_float(value: object) -> object:
    """JSON Schema's integer type includes numbers such as 1.0."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


NativeInteger = Annotated[StrictInt, BeforeValidator(normalize_integral_float)]


def coordinate_schema(item_type: str, length: int, description: str) -> WithJsonSchema:
    # Clients that ignore prefixItems can still read homogeneous numeric items.
    return WithJsonSchema(
        {
            "type": "array", "items": {"type": item_type}, "minItems": length, "maxItems": length,
            "description": description,
        },
        mode="validation",
    )


NativePair = Annotated[
    tuple[NativeInteger, NativeInteger],
    coordinate_schema("integer", 2, "Exactly two native integers."),
]
NativeBox = Annotated[
    tuple[NativeInteger, NativeInteger, NativeInteger, NativeInteger],
    coordinate_schema("integer", 4, "Exactly four native integers [left, top, right, bottom]."),
]
