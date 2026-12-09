"""Temperature presentation (D-2026-101).

The stored canon of every configured temperature is Celsius; the
household reads and writes temperatures in whatever unit the Home
Assistant instance was onboarded to (its unit system — the one place
that question is asked, so the integration never asks it twice). Only
presentation converts.

Deltas are pure differences and must not shift: a setback of 2 °C is
3.6 °F and 2 K — never offset-moved to 35.6. Steps are differences
too, which is why the caller asks for ``delta`` on them as well.
"""

from __future__ import annotations

from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter

#: how finely converted figures are worth showing
_PRECISION = 2


def to_display(value: float, unit: str, delta: bool = False) -> float:
    """A stored Celsius figure, as the instance's unit shows it."""
    if unit == UnitOfTemperature.CELSIUS:
        return value
    if delta:
        # a difference: scale, never shift
        out = value * 1.8 if unit == UnitOfTemperature.FAHRENHEIT else value
    else:
        out = TemperatureConverter.convert(value, UnitOfTemperature.CELSIUS, unit)
    return round(out, _PRECISION)


def to_stored(value: float, unit: str, delta: bool = False) -> float:
    """A figure typed in the instance's unit, as the stored Celsius."""
    if unit == UnitOfTemperature.CELSIUS:
        return value
    if delta:
        out = value / 1.8 if unit == UnitOfTemperature.FAHRENHEIT else value
    else:
        out = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
    return round(out, _PRECISION)
