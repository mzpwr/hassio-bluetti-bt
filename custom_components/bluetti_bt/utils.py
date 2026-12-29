"""Tools."""

from bluetti_bt_lib import build_device as _build_device
from bluetti_bt_lib.devices import DEVICES


def mac_loggable(mac: str) -> str:
    """Remove parts of the mac address for logging."""
    splitted = mac.split(":")
    return "XX:XX:XX:XX:XX:" + splitted[-1]


def unique_id_logable(unique_id: str) -> str:
    """Remove parts of the unique id for logging."""
    splitted = unique_id.split("_", maxsplit=1)
    serial = splitted[0][:6]
    return serial + "XXXXXXXXXX" + splitted[1]


def build_bluetti_device(name: str, dev_type: str | None = None):
    """Build Bluetti device with dev_type fallback via forked bluetti-bt-lib."""
    device = _build_device(name)
    if device is None and dev_type:
        station = DEVICES.get(dev_type)
        if station is not None:
            device = station()
    return device
