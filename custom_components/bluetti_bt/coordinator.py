"""Coordinator for Bluetti integration."""

from __future__ import annotations
import asyncio
from datetime import timedelta
import logging
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from bluetti_bt_lib import (
    DeviceConnection,
    DeviceReader,
    DeviceReaderConfig,
)

from .utils import build_bluetti_device, mac_loggable
from .types import FullDeviceConfig


class PollingCoordinator(DataUpdateCoordinator):
    """Polling coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: FullDeviceConfig,
        lock: asyncio.Lock,
        ble_semaphore: asyncio.Semaphore | None = None,
    ):
        """Initialize coordinator."""
        super().__init__(
            hass,
            logging.getLogger(
                f"{__name__}.{mac_loggable(config.address).replace(':', '_')}"
            ),
            name="Bluetti polling coordinator",
            update_interval=timedelta(seconds=config.polling_interval),
        )

        self.config = config
        self._ble_semaphore = ble_semaphore
        self._connection: DeviceConnection | None = None
        self.reader = None

        # Create client
        self.logger.info("Creating client for %s", config.name)
        bluetti_device = build_bluetti_device(config.name, config.dev_type)

        if bluetti_device is None:
            self.logger.error("Device is unknown type: %s", config.name)
            return

        self._connection = DeviceConnection(
            config.address,
            use_encryption=config.use_encryption,
            ble_device_provider=lambda: bluetooth.async_ble_device_from_address(
                self.hass, config.address, connectable=True
            ),
        )
        self.reader = DeviceReader(
            config.address,
            bluetti_device,
            self.hass.loop.create_future,
            DeviceReaderConfig(
                config.polling_timeout,
                config.use_encryption,
                keep_alive_seconds=0,
            ),
            lock,
            connection=self._connection,
        )

    async def _read_and_disconnect(self):
        try:
            return await self.reader.read()
        finally:
            if self._connection is not None and self._connection.is_connected:
                await self._connection.disconnect()

    async def _async_update_data(self):
        """Fetch data from API endpoint."""

        # Check if device is connected
        if (
            bluetooth.async_address_present(
                self.hass, self.config.address, connectable=True
            )
            is False
        ):
            self.logger.warning("Device not connected")
            self.last_update_success = False
            return None

        if self.reader is None:
            self.logger.error(
                "Reader not initialized - device type may be unsupported: %s",
                self.config.name,
            )
            self.last_update_success = False
            return None

        if self._ble_semaphore is not None:
            async with self._ble_semaphore:
                return await self._read_and_disconnect()

        return await self._read_and_disconnect()
