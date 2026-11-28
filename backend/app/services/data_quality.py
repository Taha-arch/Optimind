"""Helpers for describing the provenance of aggregated operational data."""

from collections.abc import Iterable
from typing import Literal


DataClassification = Literal["simulated", "actual", "mixed", "no_data"]


def classify_data_sources(flags: Iterable[bool]) -> DataClassification:
    """Classify a collection of record-level simulation flags."""
    values = set(flags)
    if not values:
        return "no_data"
    if values == {True}:
        return "simulated"
    if values == {False}:
        return "actual"
    return "mixed"
