"""Unit tests for Phase 1 PollingCoordinator resilience, backoff, and logging."""

import asyncio
from datetime import timedelta
import logging
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


def _install_bluetooth_stub() -> None:
    """Install a lightweight homeassistant.components.bluetooth stub."""
    import homeassistant.components as ha_components

    sys.modules.pop("homeassistant.components.bluetooth", None)
    bluetooth_mod = types.ModuleType("homeassistant.components.bluetooth")
    bluetooth_mod.async_address_present = MagicMock(return_value=True)
    bluetooth_mod.async_ble_device_from_address = MagicMock(return_value=None)
    bluetooth_mod.async_discovered_service_info = MagicMock(return_value=[])

    class BluetoothServiceInfoBleak:
        def __init__(self, address: str, name: str = "", manufacturer_data=None):
            self.address = address
            self.name = name
            self.manufacturer_data = manufacturer_data or {}

    bluetooth_mod.BluetoothServiceInfoBleak = BluetoothServiceInfoBleak
    sys.modules["homeassistant.components.bluetooth"] = bluetooth_mod
    setattr(ha_components, "bluetooth", bluetooth_mod)


def _ensure_ha_stubs() -> None:
    """Install lightweight Home Assistant stubs when HA or optional Bluetooth deps are absent."""
    try:
        import homeassistant  # noqa: F401
        try:
            from homeassistant.components import bluetooth  # noqa: F401
        except ImportError:
            _install_bluetooth_stub()
        return
    except ImportError:
        pass

    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    bluetooth_mod = types.ModuleType("homeassistant.components.bluetooth")
    bluetooth_mod.async_address_present = MagicMock(return_value=True)
    bluetooth_mod.async_ble_device_from_address = MagicMock(return_value=None)
    bluetooth_mod.async_discovered_service_info = MagicMock(return_value=[])

    class BluetoothServiceInfoBleak:
        def __init__(self, address: str, name: str = "", manufacturer_data=None):
            self.address = address
            self.name = name
            self.manufacturer_data = manufacturer_data or {}

    bluetooth_mod.BluetoothServiceInfoBleak = BluetoothServiceInfoBleak
    components.bluetooth = bluetooth_mod

    for plat in ("sensor", "binary_sensor", "switch", "select", "number", "button"):
        mod = types.ModuleType(f"homeassistant.components.{plat}")
        setattr(mod, "SensorEntity", type("SensorEntity", (), {}))
        setattr(mod, "BinarySensorEntity", type("BinarySensorEntity", (), {}))
        setattr(mod, "SwitchEntity", type("SwitchEntity", (), {}))
        setattr(mod, "SelectEntity", type("SelectEntity", (), {}))
        setattr(mod, "NumberEntity", type("NumberEntity", (), {}))
        setattr(mod, "ButtonEntity", type("ButtonEntity", (), {}))
        setattr(mod, "NumberMode", MagicMock())
        setattr(mod, "SensorDeviceClass", MagicMock())
        setattr(mod, "SensorStateClass", MagicMock())
        sys.modules[f"homeassistant.components.{plat}"] = mod

    config_entries_mod = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(self, entry_id="entry_1", title="AC60", data=None, options=None):
            self.entry_id = entry_id
            self.title = title
            self.data = data or {}
            self.options = options or {}
            self._unload_callbacks = []
            self._update_listeners = []

        def add_update_listener(self, listener):
            self._update_listeners.append(listener)
            return lambda: None

        def async_on_unload(self, cb):
            self._unload_callbacks.append(cb)

    class ConfigFlow:
        def __init_subclass__(cls, domain=None, **kwargs):
            super().__init_subclass__(**kwargs)
            cls.domain = domain

        def __init__(self):
            self.hass = None
            self.context = {}
            self._unique_id = None

        async def async_set_unique_id(self, unique_id, raise_on_progress=True):
            self._unique_id = unique_id

        def _abort_if_unique_id_configured(self):
            pass

        def _async_current_ids(self):
            return set()

        def async_show_form(self, step_id, data_schema=None, errors=None):
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(self, title, data):
            return {"type": "create_entry", "title": title, "data": data}

        def async_abort(self, reason):
            return {"type": "abort", "reason": reason}

    class OptionsFlow:
        def __init__(self):
            self.hass = None
            self.handler = None

        @property
        def config_entry(self):
            return self.hass.config_entries.async_get_known_entry(self.handler)

        def async_show_form(self, step_id, data_schema=None, errors=None):
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(self, title, data):
            return {"type": "create_entry", "title": title, "data": data}

        def async_abort(self, reason):
            return {"type": "abort", "reason": reason}

    config_entries_mod.ConfigEntry = ConfigEntry
    config_entries_mod.ConfigFlow = ConfigFlow
    config_entries_mod.OptionsFlow = OptionsFlow

    const_mod = types.ModuleType("homeassistant.const")
    const_mod.CONF_ADDRESS = "address"

    class Platform:
        BINARY_SENSOR = "binary_sensor"
        SENSOR = "sensor"
        SWITCH = "switch"
        SELECT = "select"
        NUMBER = "number"
        BUTTON = "button"

    class EntityCategory:
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    const_mod.Platform = Platform
    const_mod.EntityCategory = EntityCategory

    core_mod = types.ModuleType("homeassistant.core")
    core_mod.HomeAssistant = object
    core_mod.callback = lambda fn: fn

    data_entry_flow_mod = types.ModuleType("homeassistant.data_entry_flow")
    data_entry_flow_mod.FlowResult = dict

    exceptions_mod = types.ModuleType("homeassistant.exceptions")

    class ConfigEntryNotReady(Exception):
        pass

    class HomeAssistantError(Exception):
        pass

    class ServiceValidationError(HomeAssistantError):
        pass

    exceptions_mod.ConfigEntryNotReady = ConfigEntryNotReady
    exceptions_mod.HomeAssistantError = HomeAssistantError
    exceptions_mod.ServiceValidationError = ServiceValidationError

    helpers_mod = types.ModuleType("homeassistant.helpers")
    entity_mod = types.ModuleType("homeassistant.helpers.entity")

    class DeviceInfo(dict):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = kwargs.get("name")

    entity_mod.DeviceInfo = DeviceInfo
    entity_platform_mod = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform_mod.AddEntitiesCallback = object

    update_coord_mod = types.ModuleType("homeassistant.helpers.update_coordinator")

    class DataUpdateCoordinator:
        def __init__(
            self,
            hass,
            logger,
            name,
            update_interval=None,
            config_entry=None,
        ):
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.config_entry = config_entry
            self.last_update_success = True
            self.data = None

        async def async_config_entry_first_refresh(self):
            self.data = await self._async_update_data()

    class CoordinatorEntity:
        def __init__(self, coordinator):
            self.coordinator = coordinator

    update_coord_mod.DataUpdateCoordinator = DataUpdateCoordinator
    update_coord_mod.CoordinatorEntity = CoordinatorEntity

    for name, mod in {
        "homeassistant": ha,
        "homeassistant.components": components,
        "homeassistant.components.bluetooth": bluetooth_mod,
        "homeassistant.config_entries": config_entries_mod,
        "homeassistant.const": const_mod,
        "homeassistant.core": core_mod,
        "homeassistant.data_entry_flow": data_entry_flow_mod,
        "homeassistant.exceptions": exceptions_mod,
        "homeassistant.helpers": helpers_mod,
        "homeassistant.helpers.entity": entity_mod,
        "homeassistant.helpers.entity_platform": entity_platform_mod,
        "homeassistant.helpers.update_coordinator": update_coord_mod,
    }.items():
        sys.modules[name] = mod

    if "voluptuous" not in sys.modules:
        try:
            import voluptuous  # noqa: F401
        except ImportError:
            vol = types.ModuleType("voluptuous")
            vol.Schema = lambda s: s
            vol.Required = lambda key, default=None: key
            vol.Optional = lambda key, default=None: key
            vol.In = lambda container: container
            sys.modules["voluptuous"] = vol


_ensure_ha_stubs()

from custom_components.bluetti_bt.coordinator import (  # noqa: E402
    MAX_BACKOFF_SECONDS,
    OFFLINE_RECOVERY_THRESHOLD,
    PollingCoordinator,
)
from custom_components.bluetti_bt.types import (  # noqa: E402
    FullDeviceConfig,
    InitialDeviceConfig,
    OptionalDeviceConfig,
)


def _make_hass():
    hass = MagicMock()
    hass.loop = asyncio.get_running_loop()
    hass.data = {}
    hass.bus = MagicMock()
    hass.config_entries = MagicMock()
    hass.is_running = True
    try:
        from homeassistant.helpers import frame

        frame.async_setup(hass)
    except ImportError:
        pass
    return hass


def _make_config(
    polling_interval: int = 20,
    polling_timeout: int = 45,
    max_retries: int = 3,
    use_encryption: bool = False,
) -> FullDeviceConfig:
    return FullDeviceConfig(
        InitialDeviceConfig("E4:CD:51:40:7C:D5", "AC60", "AC60", use_encryption),
        OptionalDeviceConfig(polling_interval, polling_timeout, max_retries),
    )


class TestPollingCoordinatorPhase1(unittest.IsolatedAsyncioTestCase):
    async def test_wires_config_max_retries_into_device_connection(self):
        hass = _make_hass()
        config = _make_config(max_retries=2)
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())

        self.assertIsNotNone(coordinator._connection)
        self.assertEqual(coordinator._connection._max_attempts, 2)

    async def test_exponential_backoff_and_recovery_reset(self):
        hass = _make_hass()
        config = _make_config(polling_interval=20)
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())
        coordinator.reader.read = AsyncMock(return_value=None)
        coordinator.reader.invalidate_static_cache = MagicMock()

        expected_intervals = [20, 40, 80, 160, 300, 300]
        with patch(
            "custom_components.bluetti_bt.coordinator.bluetooth.async_address_present",
            return_value=True,
        ):
            for idx, expected_sec in enumerate(expected_intervals, start=1):
                res = await coordinator._async_update_data()
                self.assertIsNone(res)
                self.assertEqual(coordinator._consecutive_failures, idx)
                self.assertEqual(
                    coordinator.update_interval, timedelta(seconds=expected_sec)
                )

            # Next poll succeeds -> invalidates static cache (>= 5 failures) & resets interval
            coordinator.reader.read = AsyncMock(
                return_value={"total_battery_percent": 95}
            )
            res = await coordinator._async_update_data()

        self.assertEqual(res, {"total_battery_percent": 95})
        self.assertEqual(coordinator._consecutive_failures, 0)
        self.assertEqual(coordinator.update_interval, timedelta(seconds=20))
        coordinator.reader.invalidate_static_cache.assert_called_once()

    async def test_backoff_never_shortens_interval_above_max_cap(self):
        hass = _make_hass()
        config = _make_config(polling_interval=600)
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())
        self.assertEqual(
            coordinator._compute_backoff_interval(3),
            timedelta(seconds=600),
        )
        self.assertEqual(MAX_BACKOFF_SECONDS, 300)

    async def test_short_transient_glitch_does_not_invalidate_static_cache(self):
        hass = _make_hass()
        config = _make_config(polling_interval=20)
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())
        coordinator.reader.invalidate_static_cache = MagicMock()
        coordinator.reader.read = AsyncMock(
            side_effect=[None, {"total_battery_percent": 99}]
        )

        with patch(
            "custom_components.bluetti_bt.coordinator.bluetooth.async_address_present",
            return_value=True,
        ):
            self.assertIsNone(await coordinator._async_update_data())
            self.assertEqual(coordinator._consecutive_failures, 1)
            self.assertLess(1, OFFLINE_RECOVERY_THRESHOLD)

            data = await coordinator._async_update_data()
            self.assertEqual(data, {"total_battery_percent": 99})

        coordinator.reader.invalidate_static_cache.assert_not_called()

    async def test_edge_triggered_logging_warns_once_and_logs_recovery_once(self):
        hass = _make_hass()
        config = _make_config(polling_interval=20)
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())
        coordinator.reader.read = AsyncMock(return_value={"total_battery_percent": 90})

        with self.assertLogs(coordinator.logger.name, level=logging.DEBUG) as cm:
            with patch(
                "custom_components.bluetti_bt.coordinator.bluetooth.async_address_present",
                return_value=False,
            ):
                await coordinator._async_update_data()
                await coordinator._async_update_data()
                await coordinator._async_update_data()

            with patch(
                "custom_components.bluetti_bt.coordinator.bluetooth.async_address_present",
                return_value=True,
            ):
                await coordinator._async_update_data()

        warnings = [r for r in cm.records if r.levelno == logging.WARNING]
        infos = [
            r
            for r in cm.records
            if r.levelno == logging.INFO and "Recovered polling" in r.getMessage()
        ]
        debugs = [
            r
            for r in cm.records
            if r.levelno == logging.DEBUG and "Poll still failing" in r.getMessage()
        ]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(len(debugs), 2)
        self.assertEqual(len(infos), 1)

    async def test_async_shutdown_disconnects_connection(self):
        hass = _make_hass()
        config = _make_config()
        coordinator = PollingCoordinator(hass, config, asyncio.Lock())
        coordinator._connection.disconnect = AsyncMock()

        await coordinator.async_shutdown()

        coordinator._connection.disconnect.assert_awaited_once()
