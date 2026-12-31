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

This fork tracks [`mzpwr/bluetti-bt-lib`](https://github.com/mzpwr/bluetti-bt-lib) (currently pinned to `a615f53` / Wave 6f `Handsfree 1` profile upgrade — see the [library docs & roadmap](https://github.com/mzpwr/bluetti-bt-lib/blob/main/docs/README.md)) and adds:
- **Wave 6f — `Handsfree 1` Profile Upgrade (`v0.2.12`)**:
  - Pins `mzpwr/bluetti-bt-lib@a615f53` (PR #19: upgrades `Handsfree 1` to `30` device / `33` total fields with static `VER_ARM` (`1114`) & `VER_DSP` (`1117`), writable `NumberField` ECO min-power sliders `5–10 W` (`2016`) / `10–30 W` (`2019`), `CTRL_DISPLAY_TIMEOUT` (`2067`, `DisplayMode`), and `CTRL_GRID_STABILIZING` (`2225`)).
  - *Upgrade note:* `Handsfree 1` ECO minimum power entities migrate from read-only `sensor` entities (`0.2.11`) to `number` sliders (`0.2.12`); old `unavailable` sensors can be removed in the HA UI.
- **Wave 6e — `AC60`/`AC60P` + `B80P` Expansion Packs (`v0.2.11`)**:
  - Pins `mzpwr/bluetti-bt-lib@94fcf0c` (PR #18: first live-verified IoT V2 expansion-pack selector on register `7000`, 0-indexed slots `0..2`, `0.25 s` settle, empty-slot skipping, Pack 1 `VER_BMS` sync; adds `VER_ARM`/`VER_DSP`, `AC60LedMode` on `2007`, writable `NumberField` ECO min-power sliders `5–10 W` / `10–30 W`, `CTRL_DISPLAY_TIMEOUT` on `2067`, `CTRL_GRID_STABILIZING` on `2225`, and per-pack `PACK_TYPE`, `PACK_SN`, `PACK_VOLTAGE`, `PACK_BATTERY_SOC`, `BATTERY_SOH`, `BATTERY_TEMPERATURE`, `VER_BMS`).
  - Nests battery pack sub-devices under the parent station via `via_device=(DOMAIN, config.address)` and includes the pack model name (`AC60`/`B80P`) when populated.
  - Disables empty expansion pack slot entities by default (`entity_registry_enabled_default=False`) when pack data is present so unused slots don't clutter Home Assistant with `unavailable` sensors (hot-plugging a new pack into a previously disabled slot later requires enabling its entities or reloading the entry).
  - *Upgrade note:* `AC60`/`AC60P` ECO minimum power entities migrate from read-only `sensor` entities (`0.2.10`) to `number` sliders (`0.2.11`); old `unavailable` sensors can be removed in the HA UI.
  - Adds `pack_type` & `pack_sn` to `FieldCategory.py` (`DIAGNOSTIC`), pack translations in `en.json`/`de.json`/`pt-BR.json`, and updates CI (`test.yml`) to install `bluetti-bt-lib` directly from `manifest.json` (plus `push` on `main` + `pull_request` triggers and a `requirements.txt` sync check).
- **Wave 6d — `EL10` Profile Upgrade (`v0.2.10`)**:
  - Pins `mzpwr/bluetti-bt-lib@3dfc45b` (PR #16: upgrades `EL10` to `36` total fields with `VER_ARM`/`VER_DSP`, writable `NumberField` ECO min-power sliders `5–10 W` / `15–30 W`, `CTRL_DC5521_VOLTAGE` on `2085`, `CTRL_GRID_STABILIZING` on `2225`, `CTRL_SYSTEM_SWITCH_RECOVERY` on `2226`, and `CTRL_DC_INPUT_SOURCE` on `2269`; grid thresholds `2258..2265` remain documented-only and unpolled).
  - Formats `select.ctrl_dc5521_voltage` captions as `13.5V` / `12.5V` (mapping back to `V13_5` / `V12_5` on write).
  - Adds `ctrl_dc5521_voltage` & `ctrl_dc_input_source` to `FieldCategory.py` (`CONFIG`) and `en.json`/`de.json`/`pt-BR.json` translations.
- **Wave 6c — `AC180P` Profile Upgrade (`v0.2.9`)**:
  - Pins `mzpwr/bluetti-bt-lib@25102e2` (PR #15: upgrades `AC180P` from `25 → 30` device fields with `VER_ARM`/`VER_DSP`, writable `NumberField` ECO min-power sliders `5–10 W` / `15–30 W`, `CTRL_DISPLAY_TIMEOUT` `SelectField(DisplayMode)` on `2067`, `CTRL_GRID_STABILIZING` on `2225`, and `CTRL_SYSTEM_SWITCH_RECOVERY` on `2226`).
  - Adds `ctrl_system_switch_recovery` to `FieldCategory.py` (`CONFIG`) and `en.json`/`de.json`/`pt-BR.json` translations (plus `ctrl_grid_stabilizing` in `pt-BR.json`).
- **Wave 6b — `EL30V2` Profile Upgrade (`v0.2.8`)**:
  - Pins `mzpwr/bluetti-bt-lib@dad19b5` (PR #14: upgrades `EL30V2` from `16 → 29` device fields with live-verified `NumberField` SOC Low/High sliders on `2022`/`2023`, `SelectField(DisplayMode)` on `2067`, `AC_OUTPUT_VOLTAGE` switched from grid-mirroring `1511` to `1431`, `TIME_REMAINING` `1 / Decimal(60)` fix, `POWER_GENERATION`, PV/AC telemetry, `BATTERY_SOH`, `VER_BMS`, and `WIFI_NAME`).
- **Wave 6a — `EL10` Upper SOC Charge Limit (`v0.2.6`–`v0.2.7`)**:
  - Pins `mzpwr/bluetti-bt-lib@5efaf03` (PR #13: adds `EL10SocMaxLevel` `SelectField` on register `2083` with presets `PCT80`/`PCT85`/`PCT90`/`PCT95`/`PCT100`, removes unused `2022`/`2023` registers from `EL10`, and supports enum instances in `build_write_command()`).
  - Formats `select.soc_range_end` captions as `80%`, `85%`, `90%`, `95%`, `100%` (`v0.2.7`) while mapping back to enum keys on write and preserving all other select options unchanged.
  - Adds `select.soc_range_end` translations (`en.json`, `de.json`, `pt-BR.json`).
- **Phase 2 Entity Platforms & Fast Shared Writes (`v0.2.5`)**:
  - Adds **`number.py` (`Platform.NUMBER`)** for `NumberField` sliders (`soc_range_start`/`soc_range_end` with `soc_range_start < soc_range_end` `ServiceValidationError` guard, writable ECO min power, grid max import/export power).
  - Adds **`button.py` (`Platform.BUTTON`)** for momentary `OneWaySwitchField` actions (e.g., `ctrl_power_off` without stalling on post-power-off refresh).
  - Centralizes writes in `PollingCoordinator.async_write_field()` reusing the shared `DeviceConnection`, shortens post-ack refresh wait from `5 s` → `1.5 s` (outside the BLE semaphore), replaces deprecated `async_timeout` with stdlib `asyncio.timeout`, and fixes double `async_write_ha_state()` calls per poll across all entity platforms.
  - Pins `mzpwr/bluetti-bt-lib@d774bd0` (PR #12: `WRITE_UUID` verification, `clear_cache()`, `BleakError` fast-abort, and service-cache invalidation on GATT errors / write timeouts).
- **Phase 1 BLE Resilience & Lifecycle (`v0.2.4`)**:
  - Wires `max_retries` into `DeviceConnection(max_attempts=...)` (default `3` for new entries) and adds bounded exponential backoff (up to `300 s`) for unreachable devices, with automatic static register cache invalidation on recovery from extended outages.
  - Implements `async_unload_entry()` + live options reload listener so changing polling interval, timeout, or max retries applies **immediately without restarting Home Assistant**.
  - Edge-triggered poll failure & recovery logging (logs `WARNING` once on failure, `DEBUG` while failing, `INFO` once on recovery).
  - HA-native `config_flow.py` (`recognize_device` via `bluetooth.async_ble_device_from_address()` + `ble_semaphore` + `max_attempts=2`), `manufacturer_id: 19522` (`0x4C42`) discovery in `manifest.json` for passive scanners & ESPHome Bluetooth proxies, and manual model + encryption setup fallback.
- **Wave 5 & Block A BLE transport hardening & speedups** via `mzpwr/bluetti-bt-lib@d774bd0`: 24-hour TTL static register session caching, strict Modbus response validation, zero AES key/IV log hygiene, DER/variable-length ECDSA signature support, `OneWaySwitchField`, register block coalescing (~2.7×–4× fewer BLE round-trips with automatic per-field Modbus exception fallback), stale GATT service cache recovery (Issue #111), multi-packet Modbus RTU reassembly with CRC-16 validation, and Modbus `0x06` write-ack confirmation (Issue #105).
- **Native Home Assistant Bluetooth resolution** (`bluetooth.async_ble_device_from_address()`) via `DeviceConnection(ble_device_provider=...)` to avoid raw `BleakScanner` contention with `habluetooth` and other BLE integrations (such as `ef_ble`).
- **Shared BLE concurrency semaphore** across Bluetti devices (`const.py`, `__init__.py`, `coordinator.py`, `config_flow.py`, `switch.py`, `select.py`).
- **Full encrypted switch/select control support** (e.g., `Handsfree 1`, `EL10`, `EL30V2`) with 4-section HA UI grouping (`Controls`, `Sensors`, `Configuration`, `Diagnostic`) and removal of duplicate read-only entities for writable controls.
- **Compatibility & UX fixes**: `EntityCategory.CONFIG` → `DIAGNOSTIC` mapping on read-only sensors, `DeviceInfo.name` deprecation fixes, `Handsfree 1` config flow name sanitization fix, `dev_type` fallback builder, `BATTERY_SOH`/`BATTERY_TEMPERATURE` device/state classes, and updated `en.json`/`de.json`/`pt-BR.json` translations + valid `>= 3`-char Bluetooth manifest matchers.

### Adding devices or fields

Please use the issue template at [bluetti-bt-lib](https://github.com/Patrick762/bluetti-bt-lib?tab=readme-ov-file#supported-powerstations-and-data)
