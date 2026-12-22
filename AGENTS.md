# AGENTS

This project contains automations for a home assistant to control an anenji inverter.

The inverter has access to the following power sources:
- Grid
- Solar (often called PV)
- Battery

The battery can be charged by:
- Grid
- Solar

## Home Assistant Devices

The following user-configurable helpers are read by the automations. Users can edit them under Devices & Services → Helpers.
- `input_number.closet_overnight_charge_limit`: Battery capacity limit to charge to overnight on the grid
- `input_number.closet_low_charge_alert`: Battery capacity to trigger an alert that the remaining capacity is getting low
- `input_number.closet_battery_minimum_charge`: Minimum battery capacity before the battery must stop being used

The following sensor values are read only from Home Assistant.
- `sensor.closet_inverter_battery_capacity`: The live battery capacity
- `sensor.closet_inverter_direct_pv_power`: The power provided by the solar energy source
- `sensor.closet_inverter_inverter_out_power`: The output power of the inverter
- `sensor.closet_inverter_grid_in_power`: The power being provided by the grid
- `sensor.closet_inverter_battery_discharge_power`: The power being provided by the battery

The following values can be set by the automations:
- `select.closet_inverter_set_output_priority`: The input energy source to prioritise for the output
    - Values:
        - `UTI`: Grid only
        - `SBU`: Solar, then battery, then grid
        - `SUB`: Solar, then utility, then battery
- `select.closet_inverter_set_charger_source_priority`: The energy source to prioritise for charging the battery
    - Values:
        - `SNU`: Solar and utility
        - `OSO`: Only solar

The following actions can be used by the automations:
- `notify.mobile_app_fp4`: Notify the user on their phone
- `logbook.log`: Record automation events in the Home Assistant Logbook under ANENJI
- `system_log.write`: Write warnings to the Home Assistant system log with logger `anenji.automations`

## Inverter rules

To charge overnight from the grid, the inverter must be set to the following values:
- `select.closet_inverter_set_output_priority`: `UTI`
- `select.closet_inverter_set_charger_source_priority`: `SNU` 

## State availability and logging

- All automations record successful events in the Logbook.
- Sensor-based triggers require numeric values for every reading they use. If a reading is unknown, unavailable, or nonnumeric, the automation writes a warning identifying the affected entities and skips the normal actions.
- A separate template trigger detects invalid readings. When readings recover, the normal trigger evaluates again.
- Scheduled automations check that both inverter priority controls have values. If either is unavailable or unknown, they log a warning and retry the check every minute.
- The overnight start automation stops retrying at 05:59 to avoid starting grid charging outside the cheap-rate window. The end automation continues checking until the controls are available.
- The scheduled retries check state availability. A service call that fails after the check is not retried automatically.

## Automations

The following automations exist:

### src/low-soc.yaml

- Notifies the user when the state of charge of the battery falls below `input_number.closet_low_charge_alert`

### src/minimum-soc.yaml

- Changes the output priority to `SUB` when battery capacity reaches or falls below `input_number.closet_battery_minimum_charge`

### src/limit-soc.yaml

- Stops the battery from charging from the grid overnight after it reaches the value of `input_number.closet_overnight_charge_limit`
- Requires a valid numeric limit and battery reading before acting
- Notifies the user that overnight charging has ended
- Still allows charging from solar
- Leaves Sunday unrestricted by this automation to allow a full balancing charge

Sets `select.closet_inverter_set_charger_source_priority` to `OSO`

### src/solar-notification.yaml

- Notifies the user when the inverter is running only on solar

### src/overnight-charge-start.yaml

Context: Electricity is cheap overnight, therefore this automation:

- Sets the inverter to charge the battery via solar, then the grid
- Sets the inverter to provide power directly from the grid
- Notifies the user that overnight charging has started

Sets `select.closet_inverter_set_output_priority` to `UTI`
Sets `select.closet_inverter_set_charger_source_priority` to `SNU` 

### src/overnight-charge-end.yaml

- Sets the inverter to only charge from solar
- Sets the inverter to provide power primarily from solar, then the battery, and finally the grid
- Notifies the user that overnight charging has ended

Sets `select.closet_inverter_set_output_priority` to `SBU`
Sets `select.closet_inverter_set_charger_source_priority` to `OSO`

## Deployment

- `deploy.py` uploads the six automation files in `src/` to Home Assistant.
- Copy `.env.example` to `.env` and set the required `HA_URL` and `HA_TOKEN` values. The token must be an administrator's long-lived access token. The script reads both from this Git-ignored file.
- `helpers.yaml` documents the number helpers and their creation defaults. Deployment creates missing helpers using these defaults and syncs existing helper settings while preserving their values.
- Run `./deploy.py --dry-run` to inspect the deployment plan without writing changes. Run `./deploy.py` to deploy.
- Existing automations are matched by exact alias and replaced using their existing IDs. New automations receive stable IDs derived from filenames. Duplicate aliases or conflicting IDs stop deployment.
- Deployment assigns every managed automation to the `ANENJI` automation category and sets both the category and entity icon to `mdi:generator-portable`. Category and icon metadata are managed through the Home Assistant registry.
- Previous configurations are saved in `.deploy-backups/`, which is excluded from Git. Replacement briefly deletes and recreates the editor entry. If creation fails, the script attempts to restore that entry. Earlier successful deployments remain in place.
- See [DEPLOY.md](DEPLOY.md) for environment setup, token handling, and recovery details.
