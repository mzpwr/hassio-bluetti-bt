"""Bluetti BT number (slider) entities."""

from __future__ import annotations
from decimal import Decimal
import logging
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from bluetti_bt_lib import BluettiDevice, FieldName, NumberField, get_unit

from . import device_info as dev_info, get_unique_id
from .const import DATA_COORDINATOR, DOMAIN
from .coordinator import PollingCoordinator
from .types import FullDeviceConfig, get_category
from .utils import build_bluetti_device, mac_loggable, unique_id_logable


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up number entities."""

    config = FullDeviceConfig.from_entry(entry)
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]

    if config is None or not isinstance(coordinator, PollingCoordinator):
        logging.getLogger(__name__).error("No coordinator found")
        return None

    logger = logging.getLogger(
        f"{__name__}.{mac_loggable(config.address).replace(':', '_')}"
    )

    logger.info("Creating numbers for device with address %s", config.address)
    device_info = dev_info(entry)

    bluetti_device = build_bluetti_device(config.name, config.dev_type)
    if bluetti_device is None:
        logger.error("Unsupported device type: %s (%s)", config.name, config.dev_type)
        return None

    numbers_to_add = []
    for field in bluetti_device.get_number_fields():
        category = get_category(FieldName(field.name))
        numbers_to_add.append(
            BluettiNumber(
                bluetti_device,
                config.address,
                coordinator,
                device_info,
                field,
                category=category,
                logger=logger,
            )
        )

    async_add_entities(numbers_to_add)


class BluettiNumber(CoordinatorEntity, NumberEntity):
    """Bluetti universal writable numeric entity."""

    def __init__(
        self,
        bluetti_device: BluettiDevice,
        address: str,
        coordinator: PollingCoordinator,
        device_info: DeviceInfo,
        field: NumberField,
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
        self._attr_native_min_value = (
            float(field.min) if field.min is not None else 0.0
        )
        self._attr_native_max_value = (
            float(field.max) if field.max is not None else 100.0
        )
        self._attr_native_step = 1.0
        self._attr_native_unit_of_measurement = get_unit(FieldName(field.name))
        self._attr_mode = NumberMode.AUTO

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self._attr_available

    def _set_available(self) -> None:
        """Set number as available (caller invokes async_write_ha_state once)."""
        self._attr_available = True
        self._unavailable_counter = 0
        self._attr_extra_state_attributes = {}

    def _set_unavailable(self, cause: str = "Unknown") -> None:
        """Set number as unavailable."""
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
        """Handle updated data from the coordinator."""
        if self.coordinator.data is None:
            self._logger.debug("Data from coordinator is None")
            self._set_unavailable("Data is None")
            return

        if not isinstance(self.coordinator.data, dict):
            self._logger.debug(
                "Invalid data from coordinator (number.%s)",
                unique_id_logable(self._attr_unique_id),
            )
            self._set_unavailable("Invalid data")
            return

        response_data = self.coordinator.data.get(self._response_key)
        if response_data is None:
            self._set_unavailable("No data")
            return

        if isinstance(response_data, bool) or not isinstance(
            response_data, (int, float, Decimal)
        ):
            self._logger.warning(
                "Invalid response data type from coordinator (number.%s): %s",
                unique_id_logable(self._attr_unique_id),
                response_data,
            )
            self._set_unavailable("Invalid data type")
            return

        self._set_available()
        self._attr_native_value = float(response_data)
        self.async_write_ha_state()

    def _validate_soc_bounds(self, target_value: int) -> None:
        """Ensure SOC range start remains strictly less than SOC range end."""
        if not isinstance(self.coordinator.data, dict):
            return

        start_key = FieldName.BATTERY_SOC_RANGE_START.value
        end_key = FieldName.BATTERY_SOC_RANGE_END.value

        if self._response_key == start_key:
            end_val = self.coordinator.data.get(end_key)
            if (
                end_val is not None
                and not isinstance(end_val, bool)
                and target_value >= float(end_val)
            ):
                raise ServiceValidationError(
                    f"SOC low ({target_value}%) must be lower than SOC high ({end_val}%)"
                )
        elif self._response_key == end_key:
            start_val = self.coordinator.data.get(start_key)
            if (
                start_val is not None
                and not isinstance(start_val, bool)
                and target_value <= float(start_val)
            ):
                raise ServiceValidationError(
                    f"SOC high ({target_value}%) must be higher than SOC low ({start_val}%)"
                )

    async def async_set_native_value(self, value: float) -> None:
        """Validate and write numeric value to device."""
        int_value = int(round(value))
        self._validate_soc_bounds(int_value)
        self._logger.debug(
            "Set %s on %s to %d",
            self._response_key,
            mac_loggable(self._address),
            int_value,
        )
        await self.coordinator.async_write_field(self._field.name, int_value)
