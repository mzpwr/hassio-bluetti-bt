"""Unit tests for Phase 2 number/button platforms, fast shared writes, and single state writes."""

import asyncio
from decimal import Decimal
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from tests.coordinator_test import _ensure_ha_stubs  # noqa: E402

_ensure_ha_stubs()

from homeassistant.const import EntityCategory, Platform  # noqa: E402
from homeassistant.exceptions import ServiceValidationError  # noqa: E402
from homeassistant.helpers.entity import DeviceInfo  # noqa: E402

from bluetti_bt_lib import FieldName, NumberField, OneWaySwitchField  # noqa: E402
from bluetti_bt_lib.base_devices import BluettiDevice  # noqa: E402
from bluetti_bt_lib.enums import (  # noqa: E402
    AC60LedMode,
    ChargingMode,
    EL10Dc5521Voltage,
    EL10DcInputSource,
    EL10SocMaxLevel,
)
from bluetti_bt_lib.fields import SelectField, SwitchField  # noqa: E402

import custom_components.bluetti_bt as integration  # noqa: E402
from custom_components.bluetti_bt.binary_sensor import BluettiBinarySensor  # noqa: E402
from custom_components.bluetti_bt.button import BluettiButton  # noqa: E402
from custom_components.bluetti_bt.const import DOMAIN  # noqa: E402
from custom_components.bluetti_bt.coordinator import (  # noqa: E402
    POST_WRITE_REFRESH_DELAY,
    PollingCoordinator,
)
from custom_components.bluetti_bt.number import BluettiNumber  # noqa: E402
from custom_components.bluetti_bt.select import BluettiSelect  # noqa: E402
from custom_components.bluetti_bt import sensor as sensor_platform  # noqa: E402
from custom_components.bluetti_bt.sensor import BluettiSensor  # noqa: E402
from custom_components.bluetti_bt.switch import BluettiSwitch  # noqa: E402
from custom_components.bluetti_bt.types import (  # noqa: E402
    FullDeviceConfig,
    InitialDeviceConfig,
    OptionalDeviceConfig,
    get_category,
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


def _make_config(use_encryption: bool = False) -> FullDeviceConfig:
    return FullDeviceConfig(
        InitialDeviceConfig("E4:CD:51:40:7C:D5", "AC60", "AC60", use_encryption),
        OptionalDeviceConfig(20, 45, 3),
    )


def _make_device_info() -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, "E4:CD:51:40:7C:D5")},
        name="AC60",
        manufacturer="Bluetti",
        model="AC60",
    )


class TestPlatformsRegistered(unittest.TestCase):
    def test_platforms_include_number_and_button(self):
        self.assertIn(Platform.NUMBER, integration.PLATFORMS)
        self.assertIn(Platform.BUTTON, integration.PLATFORMS)
        self.assertEqual(len(integration.PLATFORMS), 6)

    def test_field_categories_updated(self):
        self.assertEqual(get_category(FieldName.WIFI_NAME), EntityCategory.DIAGNOSTIC)
        self.assertEqual(
            get_category(FieldName.BATTERY_SOC_RANGE_START), EntityCategory.CONFIG
        )
        self.assertEqual(
            get_category(FieldName.BATTERY_SOC_RANGE_END), EntityCategory.CONFIG
        )
        self.assertEqual(get_category(FieldName.CTRL_POWER_OFF), EntityCategory.CONFIG)
        self.assertEqual(
            get_category(FieldName.CTRL_GRID_STABILIZING), EntityCategory.CONFIG
        )
        self.assertEqual(
            get_category(FieldName.CTRL_WORKING_MODE), EntityCategory.CONFIG
        )


class TestCoordinatorFastSharedWrites(unittest.IsolatedAsyncioTestCase):
    async def test_async_write_field_reuses_connection_sleeps_1_5s_and_disconnects(self):
        hass = _make_hass()
        sem = asyncio.Semaphore(1)
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock(), sem)
        coordinator._connection._client = MagicMock(is_connected=True)
        coordinator._connection.disconnect = AsyncMock()
        coordinator.async_request_refresh = AsyncMock()

        mock_writer = MagicMock()
        mock_writer.write = AsyncMock(return_value=True)

        with patch(
            "custom_components.bluetti_bt.coordinator.DeviceWriter",
            return_value=mock_writer,
        ) as mock_cls, patch(
            "custom_components.bluetti_bt.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ) as mock_sleep:
            ok = await coordinator.async_write_field(FieldName.CTRL_AC.value, True)

        self.assertTrue(ok)
        self.assertIs(mock_cls.call_args.kwargs["connection"], coordinator._connection)
        mock_writer.write.assert_awaited_once_with(FieldName.CTRL_AC.value, True)
        coordinator._connection.disconnect.assert_awaited_once()
        mock_sleep.assert_awaited_once_with(POST_WRITE_REFRESH_DELAY)
        self.assertEqual(POST_WRITE_REFRESH_DELAY, 1.5)
        coordinator.async_request_refresh.assert_awaited_once()

    async def test_async_write_field_skips_refresh_when_requested(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        coordinator._connection.disconnect = AsyncMock()
        coordinator.async_request_refresh = AsyncMock()

        mock_writer = MagicMock()
        mock_writer.write = AsyncMock(return_value=True)

        with patch(
            "custom_components.bluetti_bt.coordinator.DeviceWriter",
            return_value=mock_writer,
        ), patch(
            "custom_components.bluetti_bt.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ) as mock_sleep:
            ok = await coordinator.async_write_field(
                FieldName.CTRL_POWER_OFF.value, True, refresh_after=False
            )

        self.assertTrue(ok)
        mock_sleep.assert_not_awaited()
        coordinator.async_request_refresh.assert_not_awaited()

    async def test_async_write_field_returns_false_on_rejected_write_or_timeout(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        coordinator._connection._client = MagicMock(is_connected=True)
        coordinator._connection.disconnect = AsyncMock()
        coordinator.async_request_refresh = AsyncMock()

        mock_writer = MagicMock()
        mock_writer.write = AsyncMock(return_value=False)
        with patch(
            "custom_components.bluetti_bt.coordinator.DeviceWriter",
            return_value=mock_writer,
        ):
            self.assertFalse(
                await coordinator.async_write_field(FieldName.CTRL_AC.value, True)
            )
        coordinator.async_request_refresh.assert_not_awaited()

        mock_writer.write = AsyncMock(side_effect=TimeoutError())
        with patch(
            "custom_components.bluetti_bt.coordinator.DeviceWriter",
            return_value=mock_writer,
        ):
            self.assertFalse(
                await coordinator.async_write_field(FieldName.CTRL_AC.value, True)
            )
        coordinator.async_request_refresh.assert_not_awaited()


class TestNumberButtonAndSingleStateWrite(unittest.IsolatedAsyncioTestCase):
    async def test_number_bounds_soc_validation_and_write(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        coordinator.async_write_field = AsyncMock(return_value=True)
        coordinator.data = {
            FieldName.BATTERY_SOC_RANGE_START.value: 20,
            FieldName.BATTERY_SOC_RANGE_END.value: 80,
        }

        start_field = NumberField(FieldName.BATTERY_SOC_RANGE_START, 2022, min=5, max=100)
        end_field = NumberField(FieldName.BATTERY_SOC_RANGE_END, 2023, min=5, max=100)
        dev = BluettiDevice([start_field, end_field])
        info = _make_device_info()

        start_ent = BluettiNumber(dev, "E4:CD:51:40:7C:D5", coordinator, info, start_field)
        end_ent = BluettiNumber(dev, "E4:CD:51:40:7C:D5", coordinator, info, end_field)

        self.assertEqual(start_ent._attr_native_min_value, 5.0)
        self.assertEqual(start_ent._attr_native_max_value, 100.0)
        self.assertEqual(start_ent._attr_native_unit_of_measurement, "%")
        self.assertEqual(start_ent._attr_entity_category, EntityCategory.CONFIG)

        # Invalid: start >= end
        with self.assertRaises(ServiceValidationError):
            await start_ent.async_set_native_value(80.0)
        # Invalid: end <= start
        with self.assertRaises(ServiceValidationError):
            await end_ent.async_set_native_value(20.0)
        coordinator.async_write_field.assert_not_awaited()

        # Valid write
        await start_ent.async_set_native_value(30.4)
        coordinator.async_write_field.assert_awaited_once_with(
            FieldName.BATTERY_SOC_RANGE_START.value, 30
        )

    async def test_button_availability_and_press_without_refresh(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        coordinator.async_write_field = AsyncMock(return_value=True)
        coordinator.data = {"total_battery_percent": 90}

        field = OneWaySwitchField(FieldName.CTRL_POWER_OFF, 2013)
        dev = BluettiDevice([field])
        ent = BluettiButton(
            dev, "E4:CD:51:40:7C:D5", coordinator, _make_device_info(), field
        )
        ent.async_write_ha_state = MagicMock()

        self.assertEqual(ent._attr_entity_category, EntityCategory.CONFIG)
        ent._handle_coordinator_update()
        self.assertTrue(ent.available)
        ent.async_write_ha_state.assert_called_once()

        await ent.async_press()
        coordinator.async_write_field.assert_awaited_once_with(
            FieldName.CTRL_POWER_OFF.value, True, refresh_after=False
        )

    async def test_single_async_write_ha_state_per_poll_across_all_platforms(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        info = _make_device_info()

        sw_field = SwitchField(FieldName.CTRL_AC, 2011)
        sel_field = SelectField(FieldName.CTRL_CHARGING_MODE, 2020, ChargingMode)
        num_field = NumberField(FieldName.BATTERY_SOC_RANGE_START, 2022, min=5, max=100)
        dev = BluettiDevice([sw_field, sel_field, num_field])

        coordinator.data = {
            FieldName.AC_OUTPUT_POWER.value: Decimal("42"),
            FieldName.AC_OUTPUT_ON.value: True,
            FieldName.CTRL_AC.value: True,
            FieldName.CTRL_CHARGING_MODE.value: ChargingMode.SILENT,
            FieldName.BATTERY_SOC_RANGE_START.value: 25,
        }

        entities = [
            BluettiSensor(coordinator, info, 142, FieldName.AC_OUTPUT_POWER.value),
            BluettiBinarySensor(coordinator, info, 2011, FieldName.AC_OUTPUT_ON.value),
            BluettiSwitch(dev, "E4:CD:51:40:7C:D5", coordinator, info, sw_field),
            BluettiSelect(dev, "E4:CD:51:40:7C:D5", coordinator, info, sel_field),
            BluettiNumber(dev, "E4:CD:51:40:7C:D5", coordinator, info, num_field),
        ]

        for ent in entities:
            ent.async_write_ha_state = MagicMock()
            ent._handle_coordinator_update()
            self.assertTrue(ent.available, f"{type(ent).__name__} should be available")
            self.assertEqual(
                ent.async_write_ha_state.call_count,
                1,
                f"{type(ent).__name__} wrote HA state {ent.async_write_ha_state.call_count} times",
            )

        # Verify select option attribute and number float value
        self.assertEqual(entities[3]._attr_current_option, ChargingMode.SILENT.name)
        self.assertEqual(entities[4]._attr_native_value, 25.0)

    async def test_el10_soc_max_select_percentage_captions_and_write(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(use_encryption=True), asyncio.Lock())
        coordinator.async_write_field = AsyncMock(return_value=True)
        info = _make_device_info()

        soc_field = SelectField(FieldName.BATTERY_SOC_RANGE_END, 2083, EL10SocMaxLevel)
        mode_field = SelectField(FieldName.CTRL_CHARGING_MODE, 2020, ChargingMode)
        dev = BluettiDevice([soc_field, mode_field])

        soc_ent = BluettiSelect(dev, "FB:61:4C:F6:81:39", coordinator, info, soc_field)
        mode_ent = BluettiSelect(dev, "FB:61:4C:F6:81:39", coordinator, info, mode_field)

        self.assertEqual(soc_ent._attr_options, ["80%", "85%", "90%", "95%", "100%"])
        self.assertEqual(
            mode_ent._attr_options, ["STANDARD", "SILENT", "TURBO", "CUSTOM"]
        )

        coordinator.data = {FieldName.BATTERY_SOC_RANGE_END.value: EL10SocMaxLevel.PCT90}
        soc_ent.async_write_ha_state = MagicMock()
        soc_ent._handle_coordinator_update()
        self.assertTrue(soc_ent.available)
        self.assertEqual(soc_ent._attr_current_option, "90%")
        soc_ent.async_write_ha_state.assert_called_once()

        await soc_ent.async_select_option("95%")
        coordinator.async_write_field.assert_awaited_once_with(
            FieldName.BATTERY_SOC_RANGE_END.value, "PCT95"
        )

    async def test_el10_dc5521_voltage_select_captions_and_write(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(use_encryption=True), asyncio.Lock())
        coordinator.async_write_field = AsyncMock(return_value=True)
        info = _make_device_info()

        dc5521_field = SelectField(
            FieldName.CTRL_DC5521_VOLTAGE, 2085, EL10Dc5521Voltage
        )
        dc_src_field = SelectField(
            FieldName.CTRL_DC_INPUT_SOURCE, 2269, EL10DcInputSource
        )
        dev = BluettiDevice([dc5521_field, dc_src_field])

        dc5521_ent = BluettiSelect(
            dev, "AA:BB:CC:DD:EE:01", coordinator, info, dc5521_field
        )
        dc_src_ent = BluettiSelect(
            dev, "AA:BB:CC:DD:EE:01", coordinator, info, dc_src_field
        )

        self.assertEqual(dc5521_ent._attr_options, ["13.5V", "12.5V"])
        self.assertEqual(dc_src_ent._attr_options, ["OTHER", "PV"])

        coordinator.data = {
            FieldName.CTRL_DC5521_VOLTAGE.value: EL10Dc5521Voltage.V12_5
        }
        dc5521_ent.async_write_ha_state = MagicMock()
        dc5521_ent._handle_coordinator_update()
        self.assertTrue(dc5521_ent.available)
        self.assertEqual(dc5521_ent._attr_current_option, "12.5V")
        dc5521_ent.async_write_ha_state.assert_called_once()

        await dc5521_ent.async_select_option("13.5V")
        coordinator.async_write_field.assert_awaited_once_with(
            FieldName.CTRL_DC5521_VOLTAGE.value, "V13_5"
        )

    async def test_ac60_led_mode_select_and_write(self):
        hass = _make_hass()
        coordinator = PollingCoordinator(hass, _make_config(), asyncio.Lock())
        coordinator.async_write_field = AsyncMock(return_value=True)
        info = _make_device_info()

        led_field = SelectField(FieldName.CTRL_LED_MODE, 2007, AC60LedMode)
        dev = BluettiDevice([led_field])
        led_ent = BluettiSelect(
            dev, "AA:BB:CC:DD:EE:02", coordinator, info, led_field
        )

        self.assertEqual(led_ent._attr_options, ["OFF", "MEDIUM", "HIGH", "SOS"])
        coordinator.data = {FieldName.CTRL_LED_MODE.value: AC60LedMode.OFF}
        led_ent.async_write_ha_state = MagicMock()
        led_ent._handle_coordinator_update()
        self.assertTrue(led_ent.available)
        self.assertEqual(led_ent._attr_current_option, "OFF")
        led_ent.async_write_ha_state.assert_called_once()

        await led_ent.async_select_option("MEDIUM")
        coordinator.async_write_field.assert_awaited_once_with(
            FieldName.CTRL_LED_MODE.value, "MEDIUM"
        )

    async def test_ac60_pack_sensors_via_device_and_empty_slot_default(self):
        hass = _make_hass()
        addr = "AA:BB:CC:DD:EE:03"
        entry = MagicMock()
        entry.entry_id = "entry_ac60_test"
        entry.title = "AC60 Test"
        entry.data = {
            "address": addr,
            "name": "AC60",
            "type": "AC60",
            "use_encryption": False,
        }
        entry.options = {
            "polling_interval": 20,
            "polling_timeout": 45,
            "max_retries": 3,
        }

        cfg = FullDeviceConfig.from_entry(entry)
        coordinator = PollingCoordinator(hass, cfg, asyncio.Lock())
        coordinator.data = {
            FieldName.VER_BMS.value: Decimal("1030.07"),
            f"pack_1_{FieldName.PACK_TYPE.value}": "AC60",
            f"pack_1_{FieldName.PACK_SN.value}": 2300000000002,
            f"pack_1_{FieldName.PACK_VOLTAGE.value}": Decimal("23.61"),
            f"pack_1_{FieldName.PACK_BATTERY_SOC.value}": 100,
            f"pack_1_{FieldName.BATTERY_SOH.value}": 84,
            f"pack_1_{FieldName.BATTERY_TEMPERATURE.value}": Decimal("33"),
            f"pack_1_{FieldName.VER_BMS.value}": Decimal("1030.07"),
            f"pack_2_{FieldName.PACK_TYPE.value}": "B80P",
            f"pack_2_{FieldName.PACK_SN.value}": 2300000000003,
            f"pack_2_{FieldName.PACK_VOLTAGE.value}": Decimal("23.59"),
            f"pack_2_{FieldName.PACK_BATTERY_SOC.value}": 100,
            f"pack_2_{FieldName.BATTERY_SOH.value}": 94,
            f"pack_2_{FieldName.BATTERY_TEMPERATURE.value}": Decimal("25"),
            f"pack_2_{FieldName.VER_BMS.value}": Decimal("1044.03"),
        }
        hass.data[DOMAIN] = {entry.entry_id: {"coordinator": coordinator}}

        added = []
        await sensor_platform.async_setup_entry(hass, entry, added.extend)

        pack_entities = [e for e in added if e._pack_num is not None]
        main_bms = [
            e
            for e in added
            if e._pack_num is None and e._response_key == FieldName.VER_BMS.value
        ]
        pack1_bms = [
            e
            for e in pack_entities
            if e._pack_num == 1
            and e._response_key == f"pack_1_{FieldName.VER_BMS.value}"
        ]
        self.assertEqual(len(main_bms), 1)
        self.assertEqual(len(pack1_bms), 1)
        self.assertNotEqual(main_bms[0]._attr_unique_id, pack1_bms[0]._attr_unique_id)
        self.assertEqual(len(pack_entities), 21)  # 7 pack fields x 3 slots

        for ent in pack_entities:
            dev_info_obj = ent._attr_device_info
            via_device = (
                dev_info_obj.get("via_device")
                if isinstance(dev_info_obj, dict)
                else dev_info_obj.via_device
            )
            model = (
                dev_info_obj.get("model")
                if isinstance(dev_info_obj, dict)
                else dev_info_obj.model
            )
            self.assertEqual(via_device, (DOMAIN, addr))
            if ent._pack_num == 1:
                self.assertTrue(ent._attr_entity_registry_enabled_default)
                self.assertEqual(model, "AC60")
            elif ent._pack_num == 2:
                self.assertTrue(ent._attr_entity_registry_enabled_default)
                self.assertEqual(model, "B80P")
            elif ent._pack_num == 3:
                self.assertFalse(ent._attr_entity_registry_enabled_default)
                self.assertNotIsInstance(model, str)

        # Verify pack 2 sensors parse cleanly
        p2_by_key = {e._response_key: e for e in pack_entities if e._pack_num == 2}
        for key, expected in [
            (f"pack_2_{FieldName.PACK_TYPE.value}", "B80P"),
            (f"pack_2_{FieldName.PACK_VOLTAGE.value}", Decimal("23.59")),
            (f"pack_2_{FieldName.PACK_BATTERY_SOC.value}", 100),
            (f"pack_2_{FieldName.BATTERY_SOH.value}", 94),
            (f"pack_2_{FieldName.BATTERY_TEMPERATURE.value}", Decimal("25")),
            (f"pack_2_{FieldName.VER_BMS.value}", Decimal("1044.03")),
        ]:
            ent = p2_by_key[key]
            ent.async_write_ha_state = MagicMock()
            ent._handle_coordinator_update()
            self.assertTrue(ent.available)
            self.assertEqual(ent._attr_native_value, expected)
            ent.async_write_ha_state.assert_called_once()

        self.assertEqual(get_category(FieldName.PACK_TYPE), EntityCategory.DIAGNOSTIC)
        self.assertEqual(get_category(FieldName.PACK_SN), EntityCategory.DIAGNOSTIC)

    async def test_ac60_pack_sensors_partial_first_poll_keeps_packs_enabled(self):
        hass = _make_hass()
        addr = "AA:BB:CC:DD:EE:04"
        entry = MagicMock()
        entry.entry_id = "entry_ac60_partial"
        entry.title = "AC60 Partial"
        entry.data = {
            "address": addr,
            "name": "AC60",
            "type": "AC60",
            "use_encryption": False,
        }
        entry.options = {
            "polling_interval": 20,
            "polling_timeout": 45,
            "max_retries": 3,
        }

        cfg = FullDeviceConfig.from_entry(entry)
        coordinator = PollingCoordinator(hass, cfg, asyncio.Lock())
        # Main fields succeeded, but no pack_* keys arrived on the first poll
        coordinator.data = {FieldName.BATTERY_SOC.value: 100}
        hass.data[DOMAIN] = {entry.entry_id: {"coordinator": coordinator}}

        added = []
        await sensor_platform.async_setup_entry(hass, entry, added.extend)

        pack_entities = [e for e in added if e._pack_num is not None]
        self.assertEqual(len(pack_entities), 21)
        self.assertTrue(
            all(e._attr_entity_registry_enabled_default for e in pack_entities)
        )
