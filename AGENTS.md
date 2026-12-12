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

The following values are read only from home assistant:
- `input_number.closet_overnight_charge_limit`: Battery capacity limit to charge to overnight on the grid
- `input_number.closet_low_charge_alert`: Battery capacity to trigger an alert that the remaining capacity is getting low
- `input_number.closet_battery_minimum_charge`: Minimum battery capacity before the battery must stop being used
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

## Inverter rules

To charge overnight from the grid, the inverter must be set to the following values:
- `select.closet_inverter_set_output_priority`: `UTI`
- `select.closet_inverter_set_charger_source_priority`: `SNU` 

## Automations

The following automations exist:

### low-soc.yaml

- Notifies the user when the state of charge of the battery falls below `input_number.closet_low_charge_alert`

### minimum-soc.yaml

- Changes the output priority to `SUB` when battery capacity reaches or falls below `input_number.closet_battery_minimum_charge`

### limit-soc.yaml

- Stops the battery from charging from the grid overnight after it reaches the value of `input_number.closet_overnight_charge_limit`
- Defaults to 80
- Notifies the user that overnight charging has ended
- Still allows charging from solar
- Allows a full charge to 100% on 1 day per week (to allow the battery to balance)

Sets `select.closet_inverter_set_charger_source_priority` to `OSO`

### solar-notification.yaml

- Notifies the user when the inverter is running only on solar

### overnight-charge-start.yaml

Context: Electricity is cheap overnight, therefore this automation:

- Sets the inverter to charge the battery via solar, then the grid
- Sets the inverter to provide power directly from the grid
- Notifies the user that overnight charging has started

Sets `select.closet_inverter_set_output_priority` to `UTI`
Sets `select.closet_inverter_set_charger_source_priority` to `SNU` 

### overnight-charge-end.yaml

- Sets the inverter to only charge from solar
- Sets the inverter to provide power primarily from solar, then the battery, and finally the grid
- Notifies the user that overnight charging has ended

Sets `select.closet_inverter_set_output_priority` to `SBU`
Sets `select.closet_inverter_set_charger_source_priority` to `OSO`
