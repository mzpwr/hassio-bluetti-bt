# hassio-bluetti-bt
[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate with hassfest](https://github.com/Patrick762/hassio-bluetti-bt/actions/workflows/hassfest_validation.yml/badge.svg)](https://github.com/Patrick762/hassio-bluetti-bt/actions/workflows/hassfest_validation.yml)
[![HACS Action](https://github.com/Patrick762/hassio-bluetti-bt/actions/workflows/HACS.yml/badge.svg)](https://github.com/Patrick762/hassio-bluetti-bt/actions/workflows/HACS.yml)

Bluetti Integration for Home Assistant

The current [Roadmap for this project and the library can be found here](https://github.com/users/Patrick762/projects/4)

## Disclaimer
This integration is provided without any warranty or support by Bluetti. I do not take responsibility for any problems it may cause in all cases. Use it at your own risk.

## Installation
To install this integration, you first need [HACS](https://hacs.xyz/) installed.
After the installation, you can use this button to install the integration:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Patrick762&repository=hassio-bluetti-bt&category=integration)

### Supported devices:

See [bluetti-bt-lib](https://github.com/Patrick762/bluetti-bt-lib?tab=readme-ov-file#supported-powerstations-and-data)

### Available controls:
See [bluetti-bt-lib](https://github.com/Patrick762/bluetti-bt-lib?tab=readme-ov-file#supported-powerstations-and-data)

### Fork Enhancements (`mzpwr/hassio-bluetti-bt`)

This fork tracks [`mzpwr/bluetti-bt-lib`](https://github.com/mzpwr/bluetti-bt-lib) (currently pinned to `fb960f8` / full Block A — see the [library docs & roadmap](https://github.com/mzpwr/bluetti-bt-lib/blob/main/docs/README.md)) and adds:
- **Native Home Assistant Bluetooth resolution** (`bluetooth.async_ble_device_from_address()`) via `DeviceConnection(ble_device_provider=...)` to avoid raw `BleakScanner` contention with `habluetooth` and other BLE integrations (such as `ef_ble`).
- **Block A BLE transport hardening & speedups** via `mzpwr/bluetti-bt-lib@fb960f8`: register block coalescing (~2.7×–4× fewer BLE round-trips with automatic per-field Modbus exception fallback), stale GATT service cache recovery (`use_services_cache=False` retry, Issue #111), multi-packet Modbus RTU reassembly with CRC-16 validation, and Modbus `0x06` write-ack confirmation (Issue #105).
- **Shared BLE concurrency semaphore** across Bluetti devices (`const.py`, `__init__.py`, `coordinator.py`, `switch.py`, `select.py`).
- **Full encrypted switch/select control support** (e.g., `Handsfree 1`, `EL10`, `EL30V2`) with 4-section HA UI grouping (`Controls`, `Sensors`, `Configuration`, `Diagnostic`) and removal of duplicate read-only entities for writable controls.
- **Compatibility & UX fixes**: `EntityCategory.CONFIG` → `DIAGNOSTIC` mapping on read-only sensors, `DeviceInfo.name` deprecation fixes, `Handsfree 1` config flow name sanitization fix, `dev_type` fallback builder, `BATTERY_SOH`/`BATTERY_TEMPERATURE` device/state classes, and updated `en.json`/`de.json` translations + valid `>= 3`-char Bluetooth manifest matchers.

### Adding devices or fields

Please use the issue template at [bluetti-bt-lib](https://github.com/Patrick762/bluetti-bt-lib?tab=readme-ov-file#supported-powerstations-and-data)
