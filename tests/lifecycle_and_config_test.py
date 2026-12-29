"""Unit tests for Phase 1 lifecycle (unload, live options reload) and config flow."""

import asyncio
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Reuse HA stubs bootstrap when running outside a full Home Assistant install
from tests.coordinator_test import _ensure_ha_stubs  # noqa: E402

_ensure_ha_stubs()

from bluetti_bt_lib import DeviceRecognizerResult  # noqa: E402

import custom_components.bluetti_bt as integration  # noqa: E402
from custom_components.bluetti_bt.config_flow import (  # noqa: E402
    BLUETTI_MANUFACTURER_ID,
    MANUAL_SETUP_SENTINEL,
    RECOGNIZE_MAX_ATTEMPTS,
    BluettiConfigFlow,
    OptionsFlowHandler,
)
from custom_components.bluetti_bt.const import (  # noqa: E402
    DATA_BLE_SEMAPHORE,
    DATA_COORDINATOR,
    DOMAIN,
)
from custom_components.bluetti_bt.coordinator import PollingCoordinator  # noqa: E402
from custom_components.bluetti_bt.types import (  # noqa: E402
    CONF_MAX_RETRIES,
    CONF_POLLING_INTERVAL,
    CONF_POLLING_TIMEOUT,
    FullDeviceConfig,
    OptionalDeviceConfig,
)


class FakeConfigEntry:
    """Minimal ConfigEntry stand-in compatible across Home Assistant versions."""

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


def _make_hass():
    hass = MagicMock()
    hass.loop = asyncio.get_running_loop()
    hass.data = {}
    hass.bus = MagicMock()
    hass.is_running = True
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    hass.config_entries.async_reload = AsyncMock(return_value=True)
    hass.config_entries.async_update_entry = MagicMock()
    try:
        from homeassistant.helpers import frame

        frame.async_setup(hass)
    except ImportError:
        pass
    return hass


def _make_flow(hass) -> BluettiConfigFlow:
    flow = BluettiConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    flow._async_current_ids = MagicMock(return_value=set())
    return flow


class TestConfigMergingAndDefaults(unittest.TestCase):
    def test_optional_config_default_max_retries_is_3(self):
        opt = OptionalDeviceConfig.from_dict({})
        self.assertEqual(opt.polling_interval, 20)
        self.assertEqual(opt.polling_timeout, 45)
        self.assertEqual(opt.max_retries, 3)

    def test_full_device_config_from_entry_merges_options_over_data(self):
        entry = FakeConfigEntry(
            entry_id="e1",
            title="AC60",
            data={
                "address": "E4:CD:51:40:7C:D5",
                "name": "AC60",
                "type": "AC60",
                "use_encryption": False,
                CONF_POLLING_INTERVAL: 20,
                CONF_POLLING_TIMEOUT: 45,
                CONF_MAX_RETRIES: 5,
            },
            options={
                CONF_POLLING_INTERVAL: 30,
                CONF_MAX_RETRIES: 2,
            },
        )
        cfg = FullDeviceConfig.from_entry(entry)
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.polling_interval, 30)
        self.assertEqual(cfg.polling_timeout, 45)
        self.assertEqual(cfg.max_retries, 2)

    def test_translations_are_valid_json_without_restart_required_notice(self):
        for locale in ("en", "de", "pt-BR"):
            with open(
                f"./custom_components/bluetti_bt/translations/{locale}.json",
                encoding="utf-8",
            ) as f:
                data = json.load(f)
            self.assertIn("manual", data["config"]["step"])
            opt_labels = " ".join(data["options"]["step"]["init"]["data"].values()).lower()
            self.assertNotIn("restart required", opt_labels)
            self.assertNotIn("neustart erforderlich", opt_labels)
            self.assertNotIn("reinicialização necessária", opt_labels)


class TestLifecycleUnloadAndOptionsReload(unittest.IsolatedAsyncioTestCase):
    async def test_setup_registers_update_listener_and_unload_shuts_down_cleanly(self):
        hass = _make_hass()
        entry = FakeConfigEntry(
            entry_id="entry_ac60",
            title="AC60",
            data={
                "address": "E4:CD:51:40:7C:D5",
                "name": "AC60",
                "type": "AC60",
                "use_encryption": False,
            },
            options={CONF_MAX_RETRIES: 2},
        )

        with patch(
            "custom_components.bluetti_bt.bluetooth.async_address_present",
            return_value=True,
        ), patch.object(
            PollingCoordinator,
            "async_config_entry_first_refresh",
            new=AsyncMock(),
        ):
            ok = await integration.async_setup_entry(hass, entry)

        self.assertTrue(ok)
        self.assertEqual(len(entry._update_listeners), 1)
        self.assertGreaterEqual(len(entry._unload_callbacks), 1)

        coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
        self.assertEqual(coordinator.config.max_retries, 2)
        coordinator.async_shutdown = AsyncMock()
        shared_sem = hass.data[DOMAIN][DATA_BLE_SEMAPHORE]

        # Trigger update listener -> reloads entry once
        await entry._update_listeners[0](hass, entry)
        hass.config_entries.async_reload.assert_awaited_once_with(entry.entry_id)

        # Unload entry -> unloads platforms, shuts down coordinator, keeps semaphore
        unloaded = await integration.async_unload_entry(hass, entry)
        self.assertTrue(unloaded)
        coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(entry.entry_id, hass.data[DOMAIN])
        self.assertIs(hass.data[DOMAIN][DATA_BLE_SEMAPHORE], shared_sem)

    async def test_options_flow_writes_options_only_without_double_reload(self):
        hass = _make_hass()
        entry = FakeConfigEntry(
            entry_id="e1",
            title="AC60",
            data={
                "address": "E4:CD:51:40:7C:D5",
                "name": "AC60",
                "type": "AC60",
                "use_encryption": False,
                CONF_POLLING_INTERVAL: 20,
                CONF_POLLING_TIMEOUT: 45,
                CONF_MAX_RETRIES: 5,
            },
        )
        hass.config_entries.async_get_known_entry = MagicMock(return_value=entry)
        flow = OptionsFlowHandler()
        flow.hass = hass
        flow.handler = entry.entry_id

        result = await flow.async_step_init(
            {
                CONF_POLLING_INTERVAL: 30,
                CONF_POLLING_TIMEOUT: 40,
                CONF_MAX_RETRIES: 2,
            }
        )

        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(
            result["data"],
            {
                CONF_POLLING_INTERVAL: 30,
                CONF_POLLING_TIMEOUT: 40,
                CONF_MAX_RETRIES: 2,
            },
        )
        hass.config_entries.async_update_entry.assert_not_called()


class TestBluettiConfigFlowPhase1(unittest.IsolatedAsyncioTestCase):
    async def test_bluetooth_discovery_uses_ha_provider_and_semaphore(self):
        hass = _make_hass()
        flow = _make_flow(hass)

        discovery = SimpleNamespace(
            address="D0:AA:3B:04:2A:06",
            name="Handsfree 12437000105117",
            manufacturer_data={BLUETTI_MANUFACTURER_ID: b"\x01"},
        )
        recognized = DeviceRecognizerResult("Handsfree 1", 2, True, 2437000105117)

        mock_ble_device = MagicMock(name="BLEDevice")
        with patch(
            "custom_components.bluetti_bt.config_flow.recognize_device",
            new=AsyncMock(return_value=recognized),
        ) as mock_rec, patch(
            "custom_components.bluetti_bt.config_flow.bluetooth.async_ble_device_from_address",
            return_value=mock_ble_device,
        ) as mock_provider:
            form = await flow.async_step_bluetooth(discovery)
            _, kwargs = mock_rec.call_args
            self.assertEqual(kwargs["max_attempts"], RECOGNIZE_MAX_ATTEMPTS)
            self.assertIs(kwargs["ble_device_provider"](), mock_ble_device)
            mock_provider.assert_called_once_with(
                hass, "D0:AA:3B:04:2A:06", connectable=True
            )

        self.assertEqual(form["type"], "form")
        self.assertEqual(form["step_id"], "user")
        self.assertIn(DATA_BLE_SEMAPHORE, hass.data[DOMAIN])
        # Ensure discovery_info object was not mutated
        self.assertEqual(discovery.manufacturer_data, {BLUETTI_MANUFACTURER_ID: b"\x01"})

        created = await flow.async_step_user({"address": "D0:AA:3B:04:2A:06"})
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["data"]["type"], "Handsfree 1")
        self.assertTrue(created["data"]["use_encryption"])
        self.assertEqual(created["data"][CONF_MAX_RETRIES], 3)

    async def test_bluetooth_recognition_failure_falls_back_to_manual(self):
        hass = _make_hass()
        flow = _make_flow(hass)

        discovery = SimpleNamespace(
            address="FB:61:4C:F6:81:39",
            name="EL102500000123",
            manufacturer_data={BLUETTI_MANUFACTURER_ID: b"\x01"},
        )

        with patch(
            "custom_components.bluetti_bt.config_flow.recognize_device",
            new=AsyncMock(return_value=None),
        ):
            form = await flow.async_step_bluetooth(discovery)

        self.assertEqual(form["type"], "form")
        self.assertEqual(form["step_id"], "manual")
        self.assertEqual(flow._dev_type, "EL10")

        created = await flow.async_step_manual(
            {
                "address": "fb:61:4c:f6:81:39",
                "name": "EL10 Office",
                "type": "EL10",
                "use_encryption": True,
            }
        )
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["title"], "EL10 Office")
        self.assertEqual(created["data"]["address"], "FB:61:4C:F6:81:39")
        self.assertEqual(created["data"]["type"], "EL10")
        self.assertTrue(created["data"]["use_encryption"])

    async def test_user_flow_shows_discovered_devices_and_manual_option(self):
        hass = _make_hass()
        flow = _make_flow(hass)

        info = SimpleNamespace(
            address="68:EE:8F:1E:99:5A",
            name="EL30V22633138476062",
            manufacturer_data={BLUETTI_MANUFACTURER_ID: b"\x00"},
        )
        with patch(
            "custom_components.bluetti_bt.config_flow.bluetooth.async_discovered_service_info",
            return_value=[info],
        ):
            form = await flow.async_step_user()

        self.assertEqual(form["type"], "form")
        self.assertEqual(form["step_id"], "user")
        self.assertIn("68:EE:8F:1E:99:5A", flow._discovered_devices)

        manual_form = await flow.async_step_user({"address": MANUAL_SETUP_SENTINEL})
        self.assertEqual(manual_form["type"], "form")
        self.assertEqual(manual_form["step_id"], "manual")
