"""Web-Entities (Kermi x-center), hochauflösende Leistung und Reauth-Auslöser."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.boesch.const import CONF_WEB_PASSWORD, CONF_WEB_POWER
from custom_components.boesch.web_client import (
    DP_CHARGING_CIRCUIT_PRESSURE,
    DP_COMPRESSOR_BLOCK_STATE,
    DP_ERROR_SETPOINT_HEATING,
    DP_GLOBAL_ALARM,
    DP_HK1_COOLING_CURVE,
    DP_HK1_FIXED_SETPOINT_HEATING,
    DP_HK1_HEATING_CURVE,
    DP_HK1_HEATING_WATER_MODE,
    DP_HK1_MIXER_POSITION,
    DP_POWER_ELECTRIC,
    DP_SEASON_OUTDOOR_TEMPERATURE,
    DP_SYSTEM_IS_PRESENT,
    DP_UPDATE_INFO,
    DP_UPDATE_PROGRESS,
    DP_UPDATE_STATE,
    MANAGER_DEVICE_ID,
    TYPE_BOOLEAN,
    TYPE_CURVE,
    TYPE_INT32,
    TYPE_SINGLE,
)

from .conftest import WANDA

HB = "dev50"
WP = "dev40"


def _curve(xs, y=35.0) -> dict:
    return {"CurveValues": [{"XValue": x, "YValue": y} for x in xs], "Info": 0}


@pytest.fixture
def web_values(fake_web):
    fake_web.values.update({
        (HB, DP_HK1_HEATING_WATER_MODE): 1,
        (HB, DP_HK1_FIXED_SETPOINT_HEATING): 34.5,
        (HB, DP_HK1_HEATING_CURVE): _curve(range(-20, 25, 5)),
        (HB, DP_HK1_COOLING_CURVE): _curve((15, 25, 30, 35, 40), 18.0),
        (HB, DP_HK1_MIXER_POSITION): 42.0,
        (HB, DP_SEASON_OUTDOOR_TEMPERATURE): 4.716547,
        (MANAGER_DEVICE_ID, DP_SYSTEM_IS_PRESENT): True,
        (MANAGER_DEVICE_ID, DP_UPDATE_STATE): 2,
        (MANAGER_DEVICE_ID, DP_UPDATE_PROGRESS): 37,
        (MANAGER_DEVICE_ID, DP_UPDATE_INFO): "",
        (MANAGER_DEVICE_ID, DP_GLOBAL_ALARM): 2,
        (WP, DP_COMPRESSOR_BLOCK_STATE): 9,
        (WP, DP_CHARGING_CIRCUIT_PRESSURE): 1.4,
        (HB, DP_ERROR_SETPOINT_HEATING): 32.0,
    })
    return fake_web


async def _setup(hass: HomeAssistant, entry, **options) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={CONF_WEB_PASSWORD: "pw", **options}
    )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_web_entities(hass, fake_modbus, web_values, config_entry) -> None:
    await _setup(hass, config_entry)
    assert _state(hass, "select.boesch_hb_hk1_heizmodus") == "fixed"
    assert _state(hass, "number.boesch_hb_hk1_festwert") == "34.5"
    assert _state(hass, "number.boesch_hb_hk1_heizkurve_m20") == "35.0"
    assert _state(hass, "number.boesch_hb_hk1_kuehlkurve_p40") == "18.0"
    assert _state(hass, "sensor.boesch_hb_hk1_mischer") == "42.0"
    assert _state(hass, "sensor.boesch_hb_saison_aussentemperatur") == "4.72"
    assert _state(hass, "switch.boesch_wpm_anwesenheit") == "on"
    # Anwesenheit hängt am eigenen Gerät "Wärmepumpenmanager".
    attrs = hass.states.get("switch.boesch_wpm_anwesenheit").attributes
    assert attrs["friendly_name"] == "Bösch heat pump manager Presence"
    # Seite "Update" des Wärmepumpenmanagers (nur lesend).
    assert _state(hass, "sensor.boesch_wpm_update_status") == "downloading"
    assert _state(hass, "sensor.boesch_wpm_update_fortschritt") == "37"
    # Infotext ist standardmäßig deaktiviert.
    assert hass.states.get("sensor.boesch_wpm_update_info") is None
    curve = hass.states.get("number.boesch_hb_hk1_heizkurve_m20").attributes
    assert curve["friendly_name"] == "Bösch Hydrobox HC1 heating curve at -20 °C"
    # Alarmzustand (Manager), Verdichter-Blockierung (WANDA), Störsollwert (Hydrobox).
    assert _state(hass, "sensor.boesch_wpm_alarmzustand") == "warning"
    assert _state(hass, "sensor.boesch_wanda_verdichter_blockierung") == "low_flow"
    pressure = hass.states.get("sensor.boesch_wanda_druck_ladekreis")
    assert pressure.state == "1.4"
    assert pressure.attributes["unit_of_measurement"] == "bar"
    assert _state(hass, "number.boesch_hb_stoersollwert_heizen") == "32.0"


async def test_web_without_wanda(hass, fake_modbus, web_values, config_entry) -> None:
    """Fehlt die WANDA in der Geräteliste, bleibt nur ihr Web-Sensor leer."""
    devices = web_values.async_get_devices

    async def without_wanda(self):
        return [d for d in await devices(self) if d["Address"] != "40"]

    web_values.async_get_devices = without_wanda
    try:
        await _setup(hass, config_entry)
    finally:
        web_values.async_get_devices = devices
    assert _state(hass, "sensor.boesch_wanda_verdichter_blockierung") == "unavailable"
    assert _state(hass, "sensor.boesch_wpm_alarmzustand") == "warning"


async def test_web_update_info(hass, fake_modbus, web_values, config_entry) -> None:
    """Aktivierter Infotext: leer -> unbekannt, sonst der Text der Firmware."""
    await _setup(hass, config_entry)
    er.async_get(hass).async_update_entity(
        "sensor.boesch_wpm_update_info", disabled_by=None
    )
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "sensor.boesch_wpm_update_info") == "unknown"

    web_values.values[(MANAGER_DEVICE_ID, DP_UPDATE_INFO)] = "Entpacke 2/5"
    await config_entry.runtime_data.web.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "sensor.boesch_wpm_update_info") == "Entpacke 2/5"


async def test_web_writes(hass, fake_modbus, web_values, config_entry) -> None:
    await _setup(hass, config_entry)
    client = web_values.instances[0]

    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.boesch_hb_hk1_heizmodus", "option": "curve"},
        blocking=True,
    )
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.boesch_hb_hk1_festwert", "value": 36},
        blocking=True,
    )
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.boesch_wpm_anwesenheit"}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.boesch_wpm_anwesenheit"}, blocking=True
    )

    assert (HB, DP_HK1_HEATING_WATER_MODE, TYPE_INT32, 0) in client.writes
    assert (HB, DP_HK1_FIXED_SETPOINT_HEATING, TYPE_SINGLE, 36.0) in client.writes
    # Anwesenheit wird an den Manager (Null-GUID) geschrieben, nicht an die Hydrobox.
    assert (MANAGER_DEVICE_ID, DP_SYSTEM_IS_PRESENT, TYPE_BOOLEAN, False) in client.writes
    assert (MANAGER_DEVICE_ID, DP_SYSTEM_IS_PRESENT, TYPE_BOOLEAN, True) in client.writes


async def test_error_setpoint_write(hass, fake_modbus, web_values, config_entry) -> None:
    """Störsollwert in ganzen Grad wie die Web-UI, an die Hydrobox."""
    await _setup(hass, config_entry)
    state = hass.states.get("number.boesch_hb_stoersollwert_heizen")
    assert (state.attributes["min"], state.attributes["max"]) == (0.0, 85.0)
    assert state.attributes["step"] == 1.0
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.boesch_hb_stoersollwert_heizen", "value": 28},
        blocking=True,
    )
    assert web_values.instances[0].writes[-1] == (
        HB, DP_ERROR_SETPOINT_HEATING, TYPE_SINGLE, 28.0
    )


async def test_fixed_setpoint_tenths(hass, fake_modbus, web_values, config_entry) -> None:
    """Festwert in 0,1-K-Schritten; gerundet, bevor er geschrieben wird."""
    await _setup(hass, config_entry)
    attrs = hass.states.get("number.boesch_hb_hk1_festwert").attributes
    assert attrs["step"] == 0.1
    assert hass.states.get("number.boesch_hb_hk1_festwert_kuehlen").attributes["step"] == 0.1
    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.boesch_hb_hk1_festwert", "value": 33.24},
        blocking=True,
    )
    assert web_values.instances[0].writes[-1][2:] == (TYPE_SINGLE, 33.2)


async def test_curve_point_write(hass, fake_modbus, web_values, config_entry) -> None:
    """Kurve wird frisch gelesen und als Ganzes geschrieben."""
    await _setup(hass, config_entry)
    # Zwischenzeitliche Änderung in der Web-UI an einem anderen Stützpunkt.
    curve = web_values.values[(HB, DP_HK1_HEATING_CURVE)]
    curve["CurveValues"][0]["YValue"] = 40.0

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.boesch_hb_hk1_heizkurve_p20", "value": 25.5},
        blocking=True,
    )
    _, config_id, value_type, written = web_values.instances[0].writes[-1]
    assert (config_id, value_type) == (DP_HK1_HEATING_CURVE, TYPE_CURVE)
    points = {p["XValue"]: p["YValue"] for p in written["CurveValues"]}
    assert points[20] == 25.5
    assert points[-20] == 40.0  # nicht mit altem Poll-Stand überschrieben


async def test_curve_point_missing(hass, fake_modbus, web_values, config_entry) -> None:
    await _setup(hass, config_entry)
    web_values.values[(HB, DP_HK1_HEATING_CURVE)] = _curve((0,))
    with pytest.raises(HomeAssistantError, match="no point at 20 °C"):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": "number.boesch_hb_hk1_heizkurve_p20", "value": 25},
            blocking=True,
        )


async def test_web_write_error(hass, fake_modbus, web_values, config_entry) -> None:
    await _setup(hass, config_entry)
    web_values.error = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": "number.boesch_hb_hk1_festwert", "value": 36},
            blocking=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value",
            {"entity_id": "number.boesch_hb_hk1_heizkurve_p20", "value": 30},
            blocking=True,
        )


async def test_web_unreachable_at_setup(hass, fake_modbus, web_values, config_entry) -> None:
    """Web-Fehler blockieren das Setup nicht; nur die Web-Entities fehlen."""
    web_values.error = True
    await _setup(hass, config_entry)
    assert config_entry.state.name == "LOADED"
    assert _state(hass, "select.boesch_hb_hk1_heizmodus") == "unavailable"
    assert _state(hass, "sensor.boesch_wanda_b16_vorlauf") != "unavailable"


async def test_web_auth_failure_starts_reauth(hass, fake_modbus, web_values, config_entry) -> None:
    web_values.auth_error = True
    await _setup(hass, config_entry)
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == SOURCE_REAUTH for f in flows)


async def test_web_power(hass, fake_modbus, web_values, config_entry) -> None:
    """Hochauflösende Leistung ersetzt den abgeschnittenen Modbus-Wert."""
    fake_modbus.registers[(WANDA, 108)] = 11  # Modbus: 1,1 kW
    web_values.values[(WP, DP_POWER_ELECTRIC)] = 1.17
    await _setup(hass, config_entry, **{CONF_WEB_POWER: True})
    assert _state(hass, "sensor.boesch_wanda_el_leistung") == "1.17"


async def test_web_power_falls_back_to_modbus(hass, fake_modbus, web_values, config_entry) -> None:
    fake_modbus.registers[(WANDA, 108)] = 11
    web_values.error = True
    await _setup(hass, config_entry, **{CONF_WEB_POWER: True})
    assert _state(hass, "sensor.boesch_wanda_el_leistung") == "1.1"
