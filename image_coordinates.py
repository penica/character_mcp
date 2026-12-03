"""Validation for integer-valued JSON image geometry."""

from typing import Annotated

from pydantic import BeforeValidator, StrictInt


def normalize_integral_float(value: object) -> object:
    """JSON Schema's integer type includes numbers such as 1.0."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


NativeInteger = Annotated[StrictInt, BeforeValidator(normalize_integral_float)]
