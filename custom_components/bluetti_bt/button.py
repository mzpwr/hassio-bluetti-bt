"""Bluetti BT momentary button entities."""

from __future__ import annotations
import logging
from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from bluetti_bt_lib import BluettiDevice, FieldName, OneWaySwitchField

from . import device_info as dev_info, get_unique_id
from .const import DATA_COORDINATOR, DOMAIN
from .coordinator import PollingCoordinator
from .types import FullDeviceConfig, get_category
from .utils import build_bluetti_device, mac_loggable


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up button entities."""

    config = FullDeviceConfig.from_entry(entry)
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]

    if config is None or not isinstance(coordinator, PollingCoordinator):
        logging.getLogger(__name__).error("No coordinator found")
        return None

    logger = logging.getLogger(
        f"{__name__}.{mac_loggable(config.address).replace(':', '_')}"
    )

    logger.info("Creating buttons for device with address %s", config.address)
    device_info = dev_info(entry)

    bluetti_device = build_bluetti_device(config.name, config.dev_type)
    if bluetti_device is None:
        logger.error("Unsupported device type: %s (%s)", config.name, config.dev_type)
        return None

    buttons_to_add = []
    for field in bluetti_device.get_one_way_switch_fields():
        category = get_category(FieldName(field.name))
        buttons_to_add.append(
            BluettiButton(
                bluetti_device,
                config.address,
                coordinator,
                device_info,
                field,
                category=category,
                logger=logger,
            )
        )

    async_add_entities(buttons_to_add)


class BluettiButton(CoordinatorEntity, ButtonEntity):
    """Bluetti momentary one-way action button."""

    def __init__(
        self,
        bluetti_device: BluettiDevice,
        address: str,
        coordinator: PollingCoordinator,
        device_info: DeviceInfo,
        field: OneWaySwitchField,
        category: EntityCategory | None = None,
        logger: logging.Logger = logging.getLogger(),
    ):
        """Init entity."""
        super().__init__(coordinator)
        self.coordinator = coordinator
        self._logger = logger

        e_name = f"{device_info.name} {field.name}"
        self._bluetti_device = bluetti_device
        self._address = address
        self._field = field
        self._response_key = field.name
        self._unavailable_counter = 5

        self._attr_has_entity_name = True
        self._attr_device_info = device_info
        self._attr_translation_key = field.name
        self._attr_available = False
        self._attr_unique_id = get_unique_id(e_name)
        self._attr_entity_category = category or EntityCategory.CONFIG

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self._attr_available

    def _set_available(self) -> None:
        """Set button as available (caller invokes async_write_ha_state once)."""
        self._attr_available = True
        self._unavailable_counter = 0
        self._attr_extra_state_attributes = {}

    def _set_unavailable(self, cause: str = "Unknown") -> None:
        """Set button as unavailable."""
        self._unavailable_counter += 1

        self._attr_extra_state_attributes = {
            "unavailable_counter": self._unavailable_counter,
            "unavailable_cause": cause,
        }

        if self._unavailable_counter >= 5:
            self._attr_available = False

        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Track availability against coordinator polling health (no readback needed)."""
        if not isinstance(self.coordinator.data, dict):
            self._set_unavailable("Data is None")
            return

        self._set_available()
        self.async_write_ha_state()

    async def async_press(self) -> None:
        """Trigger the momentary device action without polling afterward."""
        self._logger.debug(
            "Press %s on %s", self._response_key, mac_loggable(self._address)
        )
        await self.coordinator.async_write_field(
            self._field.name, True, refresh_after=False
        )
