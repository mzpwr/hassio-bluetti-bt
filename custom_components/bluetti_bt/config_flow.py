"""Bluetti Bluetooth Config Flow"""

from __future__ import annotations
import asyncio
import re
import logging
from typing import Any
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.const import CONF_ADDRESS
from homeassistant.data_entry_flow import FlowResult
from bluetti_bt_lib import recognize_device
from bluetti_bt_lib.devices import DEVICES, DEVICE_NAME_RE

from .types import (
    CONF_NAME,
    CONF_TYPE,
    CONF_USE_ENCRYPTION,
    InitialDeviceConfig,
    OptionalDeviceConfig,
)
from .const import (
    DATA_BLE_SEMAPHORE,
    DOMAIN,
    MAX_CONCURRENT_BLE_CONNECTIONS,
)
from .utils import mac_loggable

_LOGGER = logging.getLogger(__name__)

BLUETTI_MANUFACTURER_ID = 19522
RECOGNIZE_MAX_ATTEMPTS = 2
MANUAL_SETUP_SENTINEL = "__manual__"


def _get_ble_semaphore(hass) -> asyncio.Semaphore:
    """Return the shared integration BLE semaphore, creating it if needed."""
    hass.data.setdefault(DOMAIN, {})
    return hass.data[DOMAIN].setdefault(
        DATA_BLE_SEMAPHORE,
        asyncio.Semaphore(MAX_CONCURRENT_BLE_CONNECTIONS),
    )


def _guess_dev_type(name: str | None) -> str | None:
    """Guess a Bluetti model key from a BLE advertised name."""
    if not name:
        return None
    for model in sorted(DEVICES.keys(), key=len, reverse=True):
        if name.startswith(model):
            return model
    return None


def _is_bluetti_advertisement(info: BluetoothServiceInfoBleak) -> bool:
    """Return True if a BLE advertisement appears to be a Bluetti device."""
    mfg_data = getattr(info, "manufacturer_data", None) or {}
    if BLUETTI_MANUFACTURER_ID in mfg_data:
        return True
    name = getattr(info, "name", None) or ""
    if DEVICE_NAME_RE.match(name) is not None:
        return True
    return _guess_dev_type(name) is not None


class BluettiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for Bluetti BT devices."""

    def __init__(self) -> None:
        _LOGGER.info("Initialize config flow")
        self._address: str | None = None
        self._name: str | None = None
        self._dev_type: str | None = None
        self._use_encryption: bool = False
        self._discovered_devices: dict[str, BluetoothServiceInfoBleak] = {}

    async def _async_recognize_device(self, address: str):
        """Recognize a Bluetti device via HA native Bluetooth under the BLE semaphore."""
        ble_semaphore = _get_ble_semaphore(self.hass)
        async with ble_semaphore:
            return await recognize_device(
                address,
                self.hass.loop.create_future,
                ble_device_provider=lambda: bluetooth.async_ble_device_from_address(
                    self.hass, address, connectable=True
                ),
                max_attempts=RECOGNIZE_MAX_ATTEMPTS,
            )

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> FlowResult:
        """Handle bluetooth discovery."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()

        self._address = discovery_info.address
        self._name = discovery_info.name or discovery_info.address

        # Get device type via HA native Bluetooth (proxy-compatible)
        recognized = await self._async_recognize_device(discovery_info.address)

        if recognized is None:
            _LOGGER.warning(
                "Automatic recognition failed for %s (%s); falling back to manual setup",
                mac_loggable(discovery_info.address),
                self._name,
            )
            self._dev_type = _guess_dev_type(self._name)
            self.context["title_placeholders"] = {"name": self._name}
            return await self.async_step_manual()

        _LOGGER.info(
            "Device identified as %s with iot module version %s (using encryption: %s)",
            recognized.name,
            recognized.iot_version,
            recognized.encrypted,
        )

        self._name = (
            re.sub("[^A-Za-z0-9 ]+", "", recognized.full_name).strip()
            or recognized.name
        )
        self._dev_type = recognized.name
        self._use_encryption = recognized.encrypted
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_user()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle confirmation after discovery or user-initiated setup."""

        # Confirmation step after successful Bluetooth recognition
        if self._address is not None and self._dev_type is not None:
            if user_input is not None:
                await self.async_set_unique_id(self._address, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                name = (
                    re.sub("[^A-Za-z0-9 ]+", "", self._name or self._dev_type).strip()
                    or self._dev_type
                )
                return self._create_bluetti_entry(
                    address=self._address,
                    name=name,
                    dev_type=self._dev_type,
                    use_encryption=self._use_encryption,
                )

            data_schema = vol.Schema(
                {
                    vol.Required(
                        CONF_ADDRESS,
                        default=self._address,
                    ): str,
                }
            )
            return self.async_show_form(
                step_id="user",
                data_schema=data_schema,
            )

        # User-initiated "Add Integration" flow
        if user_input is not None:
            selected = user_input[CONF_ADDRESS]
            if selected == MANUAL_SETUP_SENTINEL:
                return await self.async_step_manual()

            info = self._discovered_devices.get(selected)
            self._address = selected
            self._name = (info.name if info and info.name else selected)

            await self.async_set_unique_id(selected, raise_on_progress=False)
            self._abort_if_unique_id_configured()

            recognized = await self._async_recognize_device(selected)
            if recognized is None:
                _LOGGER.warning(
                    "Automatic recognition failed for %s; falling back to manual setup",
                    mac_loggable(selected),
                )
                self._dev_type = _guess_dev_type(self._name)
                return await self.async_step_manual()

            name = (
                re.sub("[^A-Za-z0-9 ]+", "", recognized.full_name).strip()
                or recognized.name
            )
            return self._create_bluetti_entry(
                address=selected,
                name=name,
                dev_type=recognized.name,
                use_encryption=recognized.encrypted,
            )

        configured_ids = set(self._async_current_ids())
        self._discovered_devices = {}
        for info in bluetooth.async_discovered_service_info(
            self.hass, connectable=True
        ):
            if info.address in configured_ids:
                continue
            if _is_bluetti_advertisement(info):
                self._discovered_devices[info.address] = info

        if not self._discovered_devices:
            return await self.async_step_manual()

        choices: dict[str, str] = {
            addr: f"{info.name or 'Bluetti'} ({addr})"
            for addr, info in self._discovered_devices.items()
        }
        choices[MANUAL_SETUP_SENTINEL] = "Manual setup"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_ADDRESS): vol.In(choices)}
            ),
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manual setup fallback when automatic recognition fails or no device was discovered."""
        errors: dict[str, str] = {}
        supported_models = sorted(DEVICES.keys())

        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            dev_type = user_input[CONF_TYPE]
            raw_name = user_input.get(CONF_NAME, "").strip()
            use_encryption = bool(user_input.get(CONF_USE_ENCRYPTION, False))

            if not address:
                errors[CONF_ADDRESS] = "invalid_address"
            elif dev_type not in DEVICES:
                errors[CONF_TYPE] = "unsupported_device"
            else:
                await self.async_set_unique_id(address, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                clean_name = (
                    re.sub("[^A-Za-z0-9 ]+", "", raw_name).strip()
                    or f"{dev_type} {address[-5:].replace(':', '')}"
                )
                return self._create_bluetti_entry(
                    address=address,
                    name=clean_name,
                    dev_type=dev_type,
                    use_encryption=use_encryption,
                )

        default_type = (
            self._dev_type
            if self._dev_type in supported_models
            else supported_models[0]
        )
        default_name = (
            re.sub("[^A-Za-z0-9 ]+", "", self._name or "").strip()
            if self._name
            else ""
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_ADDRESS, default=self._address or ""): str,
                vol.Optional(CONF_NAME, default=default_name): str,
                vol.Required(CONF_TYPE, default=default_type): vol.In(supported_models),
                vol.Required(
                    CONF_USE_ENCRYPTION, default=self._use_encryption
                ): bool,
            }
        )
        return self.async_show_form(
            step_id="manual",
            data_schema=schema,
            errors=errors,
        )

    def _create_bluetti_entry(
        self,
        address: str,
        name: str,
        dev_type: str,
        use_encryption: bool,
    ) -> FlowResult:
        """Create a Bluetti BT config entry with default optional settings."""
        data = InitialDeviceConfig(address, name, dev_type, use_encryption)
        optional = OptionalDeviceConfig.from_dict({})
        return self.async_create_entry(
            title=name,
            data={
                **data.as_dict,
                **optional.as_dict,
            },
        )

    @staticmethod
    def async_get_options_flow(_) -> config_entries.OptionsFlow:
        """Create the options flow."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle a option flow."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options (applied live via update listener)."""
        if user_input is not None:
            config = OptionalDeviceConfig.from_dict(user_input)

            reason = config.validate()

            if reason is not None:
                return self.async_abort(reason=reason)

            # Save strictly to entry.options so the update listener reloads once
            return self.async_create_entry(
                title="",
                data=config.as_dict,
            )

        merged = {
            **self.config_entry.data,
            **(getattr(self.config_entry, "options", None) or {}),
        }
        defaults = OptionalDeviceConfig.from_dict(merged)

        return self.async_show_form(
            step_id="init",
            data_schema=defaults.schema,
        )
