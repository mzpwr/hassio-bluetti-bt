from homeassistant.const import EntityCategory
from bluetti_bt_lib import FieldName


DIAGNOSTICS = [
    FieldName.DEVICE_SN,
    FieldName.DEVICE_TYPE,
    FieldName.VER_ARM,
    FieldName.VER_DSP,
    FieldName.VER_BMS,
    FieldName.PACK_CELL_VOLTAGES,
    FieldName.PACK_SN,
    FieldName.PACK_TYPE,
    FieldName.WIFI_NAME,
]

CONFIGS = [
    FieldName.BATTERY_SOC_RANGE_END,
    FieldName.BATTERY_SOC_RANGE_START,
    FieldName.CTRL_CHARGE_FROM_GRID,
    FieldName.CTRL_CHARGING_MODE,
    FieldName.CTRL_DC5521_VOLTAGE,
    FieldName.CTRL_DC_INPUT_SOURCE,
    FieldName.CTRL_DISPLAY_TIMEOUT,
    FieldName.CTRL_ECO,
    FieldName.CTRL_ECO_AC,
    FieldName.CTRL_ECO_DC,
    FieldName.CTRL_ECO_MIN_POWER_AC,
    FieldName.CTRL_ECO_MIN_POWER_DC,
    FieldName.CTRL_ECO_TIME_MODE,
    FieldName.CTRL_ECO_TIME_MODE_AC,
    FieldName.CTRL_ECO_TIME_MODE_DC,
    FieldName.CTRL_GRID_STABILIZING,
    FieldName.CTRL_POWER_LIFTING,
    FieldName.CTRL_POWER_OFF,
    FieldName.CTRL_SPLIT_PHASE,
    FieldName.CTRL_SYSTEM_SWITCH_RECOVERY,
    FieldName.CTRL_UPS_MODE,
    FieldName.CTRL_WORKING_MODE,
]


def get_category(field: FieldName) -> EntityCategory | None:
    if field in DIAGNOSTICS:
        return EntityCategory.DIAGNOSTIC
    if field in CONFIGS:
        return EntityCategory.CONFIG
    return None
