"""Tests that device classes in the entity YAML files use units Home Assistant accepts."""

from __future__ import annotations
import pathlib

import pytest
import yaml

COMPONENT_DIR = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "wattpilot"

# Subset of DEVICE_CLASS_UNITS in homeassistant/components/{number,sensor}/const.py.
# None means Home Assistant does not restrict the unit or expects no unit.
VALID_UNITS = {
    "battery": {"%"},
    "current": {"A", "mA"},
    "duration": {"d", "h", "min", "s", "ms"},
    "energy": {"Wh", "kWh", "MWh"},
    "monetary": None,
    "power": {"W", "kW"},
    "signal_strength": {"dB", "dBm"},
    "temperature": {"°C", "°F", "K"},
    "timestamp": None,
}


def _entities_with_device_class():
    for platform in ("number", "sensor"):
        cfg = yaml.safe_load((COMPONENT_DIR / f"{platform}.yaml").read_text(encoding="utf-8"))
        for entity in cfg[platform]:
            if entity.get("device_class"):
                yield pytest.param(entity, id=f"{platform}-{entity.get('uid', entity['id'])}")


@pytest.mark.parametrize("entity", list(_entities_with_device_class()))
def test_unit_fits_device_class(entity):
    """A mismatch such as 'energy' with 'W' stops working in Home Assistant 2027.5 (#159)."""
    device_class = entity["device_class"]
    assert device_class in VALID_UNITS, f"add the valid units of '{device_class}' to VALID_UNITS"
    units = VALID_UNITS[device_class]
    if units is not None:
        assert entity.get("unit_of_measurement") in units
