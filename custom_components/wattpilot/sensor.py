"""Sensor entities for the Fronius Wattpilot integration."""

from __future__ import annotations
from typing import Final
import logging
import asyncio
import aiofiles
import yaml
import os
import html

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.components.sensor import (
    SensorStateClass,
    SensorEntity,
    UNIT_CONVERTERS,
)
from homeassistant.const import STATE_UNKNOWN

from .entities import ChargerPlatformEntity

from .const import (
    CONF_CHARGER,
    CONF_ENERGY_WRITE_INTERVAL,
    CONF_PUSH_ENTITIES,
    DOMAIN,
    ENERGY_WRITE_INTERVAL,
    ENERGY_WRITE_INTERVAL_PROPS,
    CONF_WIFI_WRITE_INTERVAL,
    WIFI_WRITE_INTERVAL,
    WIFI_WRITE_INTERVAL_PROPS,
)

_LOGGER: Final = logging.getLogger(__name__)
platform='sensor'

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities):
    """Set up the sensor platform."""
    _LOGGER.debug("Setting up %s platform entry: %s", platform, entry.entry_id)
    entites=[]
    try:
        _LOGGER.debug("%s - async_setup_entry %s: Reading static yaml configuration", entry.entry_id, platform)
        async with aiofiles.open(os.path.dirname(os.path.realpath(__file__))+'/'+platform+'.yaml', 'r') as y: 
            yaml_cfg=yaml.safe_load(await y.read())
    except Exception as e:
        _LOGGER.error("%s - async_setup_entry %s: Reading static yaml configuration failed: %s (%s.%s)", entry.entry_id, platform, str(e), e.__class__.__module__, type(e).__name__)
        return False

    try:
        _LOGGER.debug("%s - async_setup_entry %s: Getting charger instance from data store", entry.entry_id, platform)
        charger=hass.data[DOMAIN][entry.entry_id][CONF_CHARGER]
    except Exception as e:
        _LOGGER.error("%s - async_setup_entry %s: Getting charger instance from data store failed: %s (%s.%s)", entry.entry_id, platform, str(e), e.__class__.__module__, type(e).__name__)
        return False

    try:
        _LOGGER.debug("%s - async_setup_entry %s: Getting push entities dict from data store", entry.entry_id, platform)
        push_entities=hass.data[DOMAIN][entry.entry_id][CONF_PUSH_ENTITIES]
    except Exception as e:
        _LOGGER.error("%s - async_setup_entry %s: Getting push entities dict from data store failed: %s (%s.%s)", entry.entry_id, platform, str(e), e.__class__.__module__, type(e).__name__)
        return False

    for entity_cfg in yaml_cfg[platform]:
        try:
            if not 'id' in entity_cfg or entity_cfg['id'] is None:
                _LOGGER.error("%s - async_setup_entry %s: Invalid yaml configuration - no id: %s", entry.entry_id, platform, entity_cfg)
                continue
            elif not 'source' in entity_cfg or entity_cfg['source'] is None:
                _LOGGER.error("%s - async_setup_entry %s: Invalid yaml configuration - no source: %s", entry.entry_id, platform, entity_cfg)
                continue
            entity=ChargerSensor(hass, entry, entity_cfg, charger)
            if getattr(entity,'_init_failed', True): continue
            entites.append(entity)
            if entity._source == 'property':
                push_entities[entity._identifier]=entity
            await asyncio.sleep(0)
        except Exception as e:
            _LOGGER.error("%s - async_setup_entry %s: Reading static yaml configuration failed: %s (%s.%s)", entry.entry_id, platform, str(e), e.__class__.__module__, type(e).__name__)
            return False

    _LOGGER.info("%s - async_setup_entry: setup %s %s entities", entry.entry_id, len(entites), platform)
    if not entites:
        return None
    async_add_entities(entites)


class ChargerSensor(ChargerPlatformEntity, SensorEntity):
    """Sensor class for Fronius Wattpilot integration."""
    _state_attr='_attr_native_value'
    
    def _init_platform_specific(self):
        """Platform specific init actions"""
        self._attr_native_unit_of_measurement = self._entity_cfg.get('unit_of_measurement', None)
        if self._attr_native_unit_of_measurement is not None:
            self._attr_native_value = None
            self._default_state = None
        if (not (unit_converter := UNIT_CONVERTERS.get(self._attr_device_class)) is None and self._attr_native_unit_of_measurement in unit_converter.VALID_UNITS):
            self._attr_suggested_unit_of_measurement = self._entity_cfg.get('unit_of_measurement', None)
        if not self._entity_cfg.get('state_class', None) is None:
            self._attr_state_class= SensorStateClass((self._entity_cfg.get('state_class')).lower())
        if not self._entity_cfg.get('enum', None) is None:
           self._state_enum = dict(self._entity_cfg.get('enum', None))
        if not self._entity_cfg.get('html_unescape', None) is None:
           self._html_unescape = True
        if not self._entity_cfg.get('time_of_day', None) is None:
           self._time_of_day = True
        if self._source == 'property' and self._identifier in ENERGY_WRITE_INTERVAL_PROPS:
            self._state_write_interval = self._get_write_interval(CONF_ENERGY_WRITE_INTERVAL, ENERGY_WRITE_INTERVAL)
        elif self._source == 'property' and self._identifier in WIFI_WRITE_INTERVAL_PROPS:
            self._state_write_interval = self._get_write_interval(CONF_WIFI_WRITE_INTERVAL, WIFI_WRITE_INTERVAL)

    @property
    def should_poll(self) -> bool:
        if self._attr_native_unit_of_measurement is not None and self._attr_native_value is None:
            return True
        return super().should_poll

    async def _async_update_validate_platform_state(self, state=None):
        """Async: Validate the given state for sensor specific requirements"""
        try:
            if state is None or state == 'None':
                state = STATE_UNKNOWN
            elif hasattr(self,'_html_unescape') and self._html_unescape:
                state = html.unescape(state)
            elif hasattr(self,'_time_of_day') and self._time_of_day:
                if isinstance(state, bool) or not isinstance(state, (int, float)) or not 0 <= state < 86400:
                    _LOGGER.warning("%s - %s: _async_update_validate_platform_state failed: state %s is not a number of seconds within one day", self._charger_id, self._identifier, state)
                    return STATE_UNKNOWN
                state = "%02d:%02d" % (int(state) // 3600, int(state) % 3600 // 60)
            elif not hasattr(self,'_state_enum'):
                pass
            elif state in list(self._state_enum.keys()):
                state = self._state_enum[state]
            elif state in list(self._state_enum.values()):
                pass
            else:
                _LOGGER.warning("%s - %s: _async_update_validate_platform_state failed: state %s not within enum values: %s", self._charger_id, self._identifier, state, self._state_enum)
            if not self._attr_native_unit_of_measurement is None:
                if state == STATE_UNKNOWN:
                    self._attr_native_value = None
                    return None
            return state
        except Exception as e:
            _LOGGER.error("%s - %s: _async_update_validate_platform_state failed: %s (%s.%s)", self._charger_id, self._identifier, str(e), e.__class__.__module__, type(e).__name__)
            return None

