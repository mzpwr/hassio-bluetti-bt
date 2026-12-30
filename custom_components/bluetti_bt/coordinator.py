"""Coordinator for Bluetti integration."""

from __future__ import annotations
import asyncio
from datetime import timedelta
import logging
from typing import Any
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from bluetti_bt_lib import (
    DeviceConnection,
    DeviceReader,
    DeviceReaderConfig,
    DeviceWriter,
    DeviceWriterConfig,
)

from .utils import build_bluetti_device, mac_loggable
from .types import FullDeviceConfig

MAX_BACKOFF_SECONDS = 300
OFFLINE_RECOVERY_THRESHOLD = 5
POST_WRITE_REFRESH_DELAY = 1.5


class PollingCoordinator(DataUpdateCoordinator):
    """Polling coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: FullDeviceConfig,
        lock: asyncio.Lock,
        ble_semaphore: asyncio.Semaphore | None = None,
        config_entry: ConfigEntry | None = None,
    ):
        """Initialize coordinator."""
        self._base_interval = timedelta(seconds=config.polling_interval)
        super().__init__(
            hass,
            logging.getLogger(
                f"{__name__}.{mac_loggable(config.address).replace(':', '_')}"
            ),
            name="Bluetti polling coordinator",
            update_interval=self._base_interval,
            config_entry=config_entry,
        )

        self.config = config
        self._lock = lock
        self._ble_semaphore = ble_semaphore
        self._connection: DeviceConnection | None = None
        self._bluetti_device = None
        self.reader = None
        self._consecutive_failures = 0
        self._last_failure_reason: str | None = None
        self._static_cache_invalidated = False

        # Create client
        self.logger.info("Creating client for %s", config.name)
        bluetti_device = build_bluetti_device(config.name, config.dev_type)

        if bluetti_device is None:
            self.logger.error("Device is unknown type: %s", config.name)
            return

        self._bluetti_device = bluetti_device

        self._connection = DeviceConnection(
            config.address,
            use_encryption=config.use_encryption,
            ble_device_provider=lambda: bluetooth.async_ble_device_from_address(
                self.hass, config.address, connectable=True
            ),
            max_attempts=config.max_retries,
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

    def _compute_backoff_interval(self, failures: int) -> timedelta:
        """Compute bounded exponential backoff interval for consecutive failures."""
        base_seconds = self.config.polling_interval
        if failures <= 1:
            return self._base_interval
        backed_off = min(base_seconds * (2 ** (failures - 1)), MAX_BACKOFF_SECONDS)
        return timedelta(seconds=max(base_seconds, backed_off))

    def _record_failure(self, reason: str) -> None:
        """Record a poll failure with bounded backoff and edge-triggered logging."""
        self._consecutive_failures += 1
        self._last_failure_reason = reason
        next_interval = self._compute_backoff_interval(self._consecutive_failures)
        self.update_interval = next_interval
        self.last_update_success = False

        if self._consecutive_failures == 1:
            self.logger.warning(
                "Poll failed for %s (%s); next retry in %ds",
                self.config.name,
                reason,
                int(next_interval.total_seconds()),
            )
        else:
            self.logger.debug(
                "Poll still failing for %s (failure #%d, %s); backing off to %ds",
                self.config.name,
                self._consecutive_failures,
                reason,
                int(next_interval.total_seconds()),
            )

    def _record_success(self) -> None:
        """Reset failure tracking and restore base polling interval on recovery."""
        if self._consecutive_failures > 0:
            prev_failures = self._consecutive_failures
            self._consecutive_failures = 0
            self._last_failure_reason = None
            self._static_cache_invalidated = False
            self.update_interval = self._base_interval
            self.logger.info(
                "Recovered polling for %s after %d consecutive failure(s); "
                "restored %ds interval",
                self.config.name,
                prev_failures,
                int(self._base_interval.total_seconds()),
            )

    async def async_shutdown(self) -> None:
        """Cleanly close the underlying BLE connection when unloading the entry."""
        if self._connection is None:
            return
        async with self._lock:
            try:
                await self._connection.disconnect()
            except Exception as err:
                self.logger.debug("Error disconnecting during shutdown: %s", err)

    async def async_write_field(
        self,
        field_name: str,
        value: Any,
        *,
        refresh_after: bool = True,
    ) -> bool:
        """Write a writable field reusing the coordinator's shared DeviceConnection."""
        if self._connection is None or self._bluetti_device is None:
            self.logger.error(
                "Cannot write %s - connection not initialized for %s",
                field_name,
                self.config.name,
            )
            return False

        writer_timeout = 25 if self.config.use_encryption else 15
        outer_timeout = 30 if self.config.use_encryption else 15
        writer = DeviceWriter(
            None,
            self._bluetti_device,
            DeviceWriterConfig(
                timeout=writer_timeout,
                use_encryption=self.config.use_encryption,
            ),
            lock=self._lock,
            connection=self._connection,
        )

        async def _send() -> bool:
            try:
                async with asyncio.timeout(outer_timeout):
                    return bool(await writer.write(field_name, value))
            finally:
                if self._connection is not None and self._connection.is_connected:
                    await self._connection.disconnect()

        try:
            if self._ble_semaphore is not None:
                async with self._ble_semaphore:
                    sent = await _send()
            else:
                sent = await _send()
        except TimeoutError:
            self.logger.error(
                "Timed out writing %s to device %s",
                field_name,
                mac_loggable(self.config.address),
            )
            return False

        if not sent:
            return False

        if refresh_after:
            # Allow device firmware briefly to reflect the acked write (outside BLE semaphore)
            await asyncio.sleep(POST_WRITE_REFRESH_DELAY)
            await self.async_request_refresh()

        return True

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
            self._record_failure("device not present")
            return None

        if self.reader is None:
            self._record_failure("unsupported device type")
            return None

        # Refresh static metadata (firmware versions, Wi-Fi SSID) once after extended outage
        if (
            self._consecutive_failures >= OFFLINE_RECOVERY_THRESHOLD
            and not self._static_cache_invalidated
            and hasattr(self.reader, "invalidate_static_cache")
        ):
            self.reader.invalidate_static_cache()
            self._static_cache_invalidated = True

        if self._ble_semaphore is not None:
            async with self._ble_semaphore:
                data = await self._read_and_disconnect()
        else:
            data = await self._read_and_disconnect()

        if data is None:
            self._record_failure("read returned no data")
            return None

        self._record_success()
        return data
