"""Tests for number.py — ChargerNumber state writes."""

from __future__ import annotations
import asyncio
import unittest.mock as mock

from tests.conftest import ChargerNumber, MockCharger

import custom_components.wattpilot.entities as entities_module

AMP_CFG = {"id": "amp", "source": "property", "name": "Max Charging Current",
           "set_type": "int", "native_min_value": 6.0, "native_max_value": 32.0,
           "native_step": 1.0, "device_class": "current", "unit_of_measurement": "A"}


def _make_hass():
    hass = mock.MagicMock()
    hass.data = {"wattpilot": {"test_entry_id": {"params": {"connection": "local"}}}}
    return hass


def _make_entry(name="TestCharger"):
    entry = mock.MagicMock()
    entry.data = {"friendly_name": name, "host": "192.168.1.1", "params": {}}
    entry.entry_id = "test_entry_id"
    return entry


def _number(cfg=AMP_CFG):
    n = ChargerNumber(_make_hass(), _make_entry(), cfg, MockCharger(extra_props={"amp": 16}))
    assert not n._init_failed
    n.async_write_ha_state = mock.MagicMock()
    return n


def _run(coro):
    return asyncio.run(coro)


class TestNumberStateWrites:

    async def test_validation_does_not_set_native_value(self):
        """Validation must leave _attr_native_value to _write_state (#152)."""
        n = _number()
        n._attr_native_value = 16
        assert await n._async_update_validate_platform_state(20) == 20
        assert n._attr_native_value == 16

    def test_changed_value_always_written(self):
        """Max Charging Current changes must reach HA at once, not once per interval (#152)."""
        n = _number()
        with mock.patch.object(entities_module, "time") as clock:
            clock.monotonic.side_effect = [0, 1, 2]
            for value in (32, 20, 26):
                _run(n.async_local_push(value))
        assert n.async_write_ha_state.call_count == 3
        assert n._attr_native_value == 26

    def test_unchanged_value_throttled(self):
        n = _number()
        with mock.patch.object(entities_module, "time") as clock:
            clock.monotonic.side_effect = [0, 1, 61]
            for _ in range(3):
                _run(n.async_local_push(16))
        assert n.async_write_ha_state.call_count == 2
