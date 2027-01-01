"""Tests for sensor.py — ChargerSensor and state validation."""

from __future__ import annotations
import asyncio
import unittest.mock as mock
import pytest

from tests.conftest import ChargerSensor, MockCharger

import custom_components.wattpilot.entities as entities_module

STATE_UNKNOWN = "unknown"


def _make_hass():
    hass = mock.MagicMock()
    hass.data = {"wattpilot": {"test_entry_id": {"params": {"connection": "local"}}}}
    return hass


def _make_entry(name="TestCharger"):
    entry = mock.MagicMock()
    entry.data = {"friendly_name": name, "host": "192.168.1.1", "params": {}}
    entry.entry_id = "test_entry_id"
    return entry


def _sensor(cfg, charger=None):
    if charger is None:
        charger = MockCharger()
    return ChargerSensor(_make_hass(), _make_entry(), cfg, charger)


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Sensor init
# ---------------------------------------------------------------------------

class TestSensorInit:

    def test_numeric_sensor_inits_with_unit(self):
        s = _sensor({"id": "eto", "source": "property", "name": "Charged",
                     "device_class": "energy", "state_class": "total",
                     "unit_of_measurement": "Wh", "default_state": -1})
        assert s._init_failed is False
        assert s._attr_native_unit_of_measurement == "Wh"

    def test_enum_sensor_stores_enum_dict(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState",
                     "enum": {0: "Unknown", 1: "Idle", 2: "Charging"}})
        assert s._init_failed is False
        assert hasattr(s, "_state_enum")
        assert s._state_enum[1] == "Idle"

    def test_sensor_without_unit_has_no_native_unit(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState"})
        assert s._init_failed is False
        assert s._attr_native_unit_of_measurement is None

    def test_state_class_set_correctly(self):
        s = _sensor({"id": "eto", "source": "property", "name": "Charged",
                     "device_class": "energy", "state_class": "total",
                     "unit_of_measurement": "Wh", "default_state": -1})
        assert s._init_failed is False
        assert hasattr(s, "_attr_state_class")


# ---------------------------------------------------------------------------
# Bug #3 regression — temperature sensor must not store 'unknown' as native_value
# ---------------------------------------------------------------------------

class TestSensorStateValidation:

    async def test_unknown_state_not_written_to_native_value(self):
        """STATE_UNKNOWN must not reach _attr_native_value of a numeric sensor."""
        s = _sensor({"id": "eto", "source": "property", "name": "Charged",
                     "device_class": "energy", "state_class": "total",
                     "unit_of_measurement": "Wh", "default_state": -1})
        if s._init_failed:
            pytest.skip("eto not available")

        # Prime with a valid numeric value
        s._attr_native_value = 9999

        result = await s._async_update_validate_platform_state(STATE_UNKNOWN)

        # None makes async_local_push skip its setattr and async_write_ha_state
        assert result is None
        assert not isinstance(s._attr_native_value, str)

    async def test_valid_numeric_state_is_returned_without_setting_native_value(self):
        """Validation must leave _attr_native_value to _write_state, otherwise
        _write_state sees every change as unchanged and throttles it (#152)."""
        s = _sensor({"id": "eto", "source": "property", "name": "Charged",
                     "device_class": "energy", "state_class": "total",
                     "unit_of_measurement": "Wh", "default_state": -1})
        if s._init_failed:
            pytest.skip("eto not available")

        s._attr_native_value = 1
        result = await s._async_update_validate_platform_state(12345)
        assert result == 12345
        assert s._attr_native_value == 1

    def test_changed_numeric_state_always_written(self):
        """A numeric sensor whose value changes must be written on every change,
        not only once per attribute-only write interval (#152)."""
        s = _sensor({"id": "nrg", "source": "property", "name": "Charging Power",
                     "device_class": "power", "state_class": "measurement",
                     "unit_of_measurement": "W", "default_state": -1}, MockCharger(extra_props={"nrg": 1}))
        assert not s._init_failed
        s.async_write_ha_state = mock.MagicMock()
        with mock.patch.object(entities_module, "time") as clock:
            clock.monotonic.side_effect = [0, 1, 2]
            for value in (100, 200, 300):
                _run(s.async_local_push(value))
        assert s.async_write_ha_state.call_count == 3
        assert s._attr_native_value == 300

    async def test_none_state_becomes_unknown(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState"})
        if s._init_failed:
            pytest.skip("car not available")
        result = await s._async_update_validate_platform_state(None)
        assert result == STATE_UNKNOWN

    async def test_none_string_state_becomes_unknown(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState"})
        if s._init_failed:
            pytest.skip("car not available")
        result = await s._async_update_validate_platform_state("None")
        assert result == STATE_UNKNOWN

    async def test_enum_int_key_mapped_to_string(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState",
                     "enum": {0: "Unknown", 1: "Idle", 2: "Charging", 3: "Wait Car"}})
        if s._init_failed:
            pytest.skip("car not available")
        result = await s._async_update_validate_platform_state(2)
        assert result == "Charging"

    async def test_enum_passthrough_for_already_string_value(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState",
                     "enum": {0: "Unknown", 1: "Idle", 2: "Charging"}})
        if s._init_failed:
            pytest.skip("car not available")
        result = await s._async_update_validate_platform_state("Idle")
        assert result == "Idle"

    async def test_sensor_without_unit_does_not_set_native_value(self):
        """Sensors without a unit_of_measurement must not touch _attr_native_value."""
        s = _sensor({"id": "car", "source": "property", "name": "CarState"})
        if s._init_failed:
            pytest.skip("car not available")
        if not hasattr(s, "_attr_native_value"):
            s._attr_native_value = "sentinel"
        sentinel = s._attr_native_value
        await s._async_update_validate_platform_state(42)
        # No unit → assignment skipped → value unchanged
        assert s._attr_native_value == sentinel


# ---------------------------------------------------------------------------
# Next Trip departure — seconds since midnight shown as HH:MM (#155)
# ---------------------------------------------------------------------------

class TestTimeOfDay:

    FTT_CFG = {"id": "ftt", "source": "property", "name": "Next Trip Departure",
               "time_of_day": True}

    def _ftt(self, value=21600):
        s = _sensor(self.FTT_CFG, MockCharger(extra_props={"ftt": value, "tds": 1}))
        assert not s._init_failed
        return s

    @pytest.mark.parametrize("seconds,expected", [
        (0, "00:00"),
        (21600, "06:00"),
        (25200, "07:00"),
        (66300, "18:25"),
        (66359, "18:25"),
        (86399, "23:59"),
    ])
    async def test_seconds_since_midnight_become_hh_mm(self, seconds, expected):
        assert await self._ftt()._async_update_validate_platform_state(seconds) == expected

    @pytest.mark.parametrize("tds", [0, 1, 2])
    async def test_daylight_saving_mode_does_not_shift_the_time(self, tds):
        s = _sensor(self.FTT_CFG, MockCharger(extra_props={"ftt": 21600, "tds": tds}))
        assert await s._async_update_validate_platform_state(21600) == "06:00"

    @pytest.mark.parametrize("value", [-1, 86400, 90000, "abc", True, [1], None])
    async def test_invalid_values_are_not_shown_as_a_time(self, value):
        result = await self._ftt()._async_update_validate_platform_state(value)
        assert result in (None, STATE_UNKNOWN)

    async def test_none_becomes_unknown(self):
        assert await self._ftt()._async_update_validate_platform_state(None) == STATE_UNKNOWN

    async def test_sensor_without_time_of_day_keeps_the_number(self):
        s = _sensor({"id": "car", "source": "property", "name": "CarState"})
        if s._init_failed:
            pytest.skip("car not available")
        assert await s._async_update_validate_platform_state(21600) == 21600

    def test_shipped_yaml_defines_the_sensor(self):
        import yaml
        import pathlib
        path = pathlib.Path(__file__).parent.parent / "custom_components" / "wattpilot" / "sensor.yaml"
        cfg = [c for c in yaml.safe_load(path.read_text(encoding="utf-8"))["sensor"] if c.get("id") == "ftt"]
        assert len(cfg) == 1
        assert cfg[0]["source"] == "property"
        assert cfg[0]["time_of_day"] is True


# ---------------------------------------------------------------------------
# Recorder load — energy sensors are limited to one write per interval (#137)
# ---------------------------------------------------------------------------

class TestEnergyWriteInterval:

    @staticmethod
    def _push(monkeypatch, steps, prop="wh", interval=None, option="energy_write_interval"):
        """Push (time, value) steps; return the sensor, its written values and the scheduling mock."""
        hass = _make_hass()
        if interval is not None:
            hass.data["wattpilot"]["test_entry_id"]["params"][option] = interval
        s = ChargerSensor(hass, _make_entry(), {"id": prop, "source": "property", "name": "Sensor", "unit_of_measurement": "Wh"}, MockCharger(extra_props={"wh": 1, "eto": 1, "nrg": 1, "rssi": 1}))
        assert not s._init_failed
        written = []
        s.async_write_ha_state = lambda: written.append(s._attr_native_value)
        later = mock.MagicMock()
        clock = mock.MagicMock()
        monkeypatch.setattr(entities_module, "async_call_later", later)
        monkeypatch.setattr(entities_module, "time", clock)
        for now, value in steps:
            clock.monotonic.return_value = now
            _run(s.async_local_push(value))
        return s, written, later

    @pytest.mark.parametrize("prop", ["wh", "eto", "rssi"])
    def test_changes_are_throttled_and_latest_value_is_written(self, monkeypatch, prop):
        s, written, later = self._push(monkeypatch, [(0, 10), (1, 11), (2, 12)], prop)
        assert written == [10]
        later.assert_called_once()
        assert later.call_args.args[1] == 59
        later.call_args.args[2](None)
        assert written == [10, 12]
        assert s._pending_write_cancel is None

    def test_change_after_interval_is_written_and_cancels_pending(self, monkeypatch):
        _, written, later = self._push(monkeypatch, [(0, 10), (1, 11), (60, 12)])
        assert written == [10, 12]
        later.return_value.assert_called_once()

    def test_return_to_written_value_drops_pending(self, monkeypatch):
        s, written, later = self._push(monkeypatch, [(0, 10), (1, 11), (2, 10)])
        assert written == [10]
        later.return_value.assert_called_once()
        assert s._pending_write_cancel is None

    def test_configured_interval_and_zero(self, monkeypatch):
        _, written, _ = self._push(monkeypatch, [(0, 10), (5, 11), (10, 12)], interval=10)
        assert written == [10, 12]
        _, written, later = self._push(monkeypatch, [(0, 10), (0, 11), (1, 12)], interval=0)
        assert written == [10, 11, 12]
        later.assert_not_called()

    def test_wifi_and_energy_intervals_are_independent(self, monkeypatch):
        steps = [(0, -60), (5, -61), (10, -62)]
        _, written, _ = self._push(monkeypatch, steps, "rssi", 10, "wifi_write_interval")
        assert written == [-60, -62]
        _, written, _ = self._push(monkeypatch, steps, "rssi", 0, "wifi_write_interval")
        assert written == [-60, -61, -62]
        _, written, _ = self._push(monkeypatch, steps, "rssi", 0, "energy_write_interval")
        assert written == [-60]
        _, written, _ = self._push(monkeypatch, steps, "wh", 0, "wifi_write_interval")
        assert written == [-60]

    def test_other_sensors_are_not_throttled(self, monkeypatch):
        _, written, later = self._push(monkeypatch, [(0, 10), (1, 11), (2, 12)], "nrg")
        assert written == [10, 11, 12]
        later.assert_not_called()

    def test_removal_cancels_pending(self, monkeypatch):
        s, _, later = self._push(monkeypatch, [(0, 10), (1, 11)])
        _run(s.async_will_remove_from_hass())
        later.return_value.assert_called_once()
