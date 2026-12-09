"""Diagnosedaten (Download unter Geräte & Dienste → Bösch → ⋮ → Diagnose).

Enthält neben den dekodierten Werten die rohen Registerblöcke – damit lassen
sich Fragen zur Bösch-Doku (Skalierung, doppelt vergebene Register) direkt
aus einem Download beantworten. Host, Passwort, MAC und Seriennummern werden
geschwärzt.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import BoeschConfigEntry
from .const import CONF_WEB_PASSWORD

TO_REDACT = {CONF_HOST, CONF_WEB_PASSWORD, "unique_id", "Serial", "PortAddress"}


def _error(exc: BaseException | None, host: str) -> str | None:
    """Letzter Fehler als Text, samt Ursache; der Host wird geschwärzt.

    `repr()` reicht nicht: UpdateFailed trägt nur translation_key und
    Platzhalter, die eigentliche Meldung liefert erst `str()`.
    """
    if exc is None:
        return None
    text = f"{type(exc).__name__}: {exc}"
    if exc.__cause__ is not None:
        text += f" (Ursache: {exc.__cause__!r})"
    return text.replace(host, REDACTED)


def _status(coordinator: DataUpdateCoordinator[Any], host: str) -> dict[str, Any]:
    return {
        "last_update_success": coordinator.last_update_success,
        "update_interval": coordinator.update_interval.total_seconds()
        if coordinator.update_interval
        else None,
        "last_exception": _error(coordinator.last_exception, host),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BoeschConfigEntry
) -> dict[str, Any]:
    """Diagnosedaten für einen Config-Entry."""
    runtime = entry.runtime_data
    host: str = entry.data[CONF_HOST]
    result: dict[str, Any] = {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "units": {key.value: unit for key, unit in runtime.unit_by_device.items()},
        "coordinators": {
            group: {
                **_status(coordinator, host),
                "data": coordinator.data,
                "raw_blocks": coordinator.raw_blocks,
            }
            for group, coordinator in runtime.coordinators.items()
        },
        "web": None,
    }
    if web := runtime.web:
        result["web"] = {
            **_status(web, host),
            "data": web.data,
            "devices": [
                async_redact_data(
                    {k: v for k, v in device.items() if k != "DeviceOptions"}, TO_REDACT
                )
                for device in web.devices
            ],
        }
    return result
