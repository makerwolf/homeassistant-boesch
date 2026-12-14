# Bösch WANDA 10 + Hydrobox → Home Assistant

Kontext für Claude Code: Custom Integration `custom_components/boesch`
(Modbus TCP + optional Webinterface). Stand: 2026-11-03.

## Hardware & Netzwerk

| | |
|---|---|
| Wärmepumpe | Bösch WANDA 10 (Heizbösch / boesch.at), technisch ein Kermi-Gerät |
| Zusatzmodul | Hydrobox (RW10) |
| Gateway | Kermi x-center („Wärmepumpenmanager RW60“): Modbus TCP Port `502` + Webinterface Port `80` |
| IP | anlagenspezifisch, nicht im Repo (in der Integration kein Default; DHCP-Erkennung über Hostname `xcenter`) |
| Modbus-Adressen | WANDA `40`, Hydrobox `50`; Function Code `0x03` (Holding Register) für alle Datenpunkte |
| Doku | `Reference/2026-07-21_Modbusliste_WANDA+Hydrobox.xlsx` (von Bösch, Blätter WANDA + Hydrobox; `Reference/` ist gitignored) |

Code-Aufbau: siehe README, Abschnitt „Architektur“. Werkzeuge:
`scripts/scan_registers.py` (read-only Register-Scanner mit Snapshot-Diff),
`scripts/web_probe.py` (read-only Test des Web-Clients ohne HA).

Dev-Container (`boesch-ha`, Port 8123, `scripts/develop`): HA ab 2026.3
braucht Python ≥ 3.14 – mit dem 3.13-Image bleibt pip still bei 2026.2.3
stehen. Stand 2026-11-03: Python 3.14, HA 2026.10.4, pymodbus 3.16.

Tests: `pytest` (im Container: `docker exec boesch-ha bash -lc pytest`), läuft
auch in CI (`validate.yml`). Kein Gerät nötig – `tests/conftest.py` ersetzt den
Modbus-Client durch ein Register-Dict, der Web-Client wird mit einer
Fake-Session getestet.

## ⚠️ Kernbefund: Datentyp-Fehler in der Bösch-Doku

Die Modbusliste deklariert die WANDA-Register als **Datenpunkttyp `Float`**
mit **Faktor 0,1**. Das ist falsch: ein IEEE-754-Float belegt 2 Register, das
Gerät liefert aber nur **1 Register** (beim Lesen als `float32`: „Received 2
bytes, unpack error“). **Korrekt ist `int16` + Faktor 0,1** (Rohwert in
Zehntel). Unabhängig bestätigt durch
[col-panic/homeassistant-boesch-heatpump-integration](https://github.com/col-panic/homeassistant-boesch-heatpump-integration)
(HA-Default `int16`, `scale: 0.1`). Fehlerbericht an Bösch ist formuliert.

## Register-Entscheidungen (`registers.py`)

- **`uint16` statt `int16`** nur bei Werten, die nie negativ werden und den
  Bereich brauchen: WANDA 152 (Laufzeit), WANDA 301 (PV-Leistung), Hydrobox
  300–303 (Pumpen-/WEZ-Laufzeiten).
- **`min_value`/`max_value` kappen** (`value < min → min`), sie filtern nicht.
  Deshalb nur, wo der Bereich laut Doku oder physikalisch feststeht: Enums auf
  ihre dokumentierten Bereiche, COP 0–20, Leistungen 0–100 kW, Temperaturen
  −50…150 °C.
- **Rohe Fühlereingänge (250–258) bewusst ohne min/max** — ein unbelegter
  Eingang würde sonst auf 150 °C gekappt und sähe wie ein echter Messwert aus.
  Sie sind opt-in (Options-Flow „Fühlereingänge“).
- **Rohwert 0 ist gültig** (z. B. „Status Heizkreis = 0“ = *Aus*), also nicht
  als „kein Wert“ behandeln (col-panic setzt `nan_value: 0`, vermutlich ein Bug).
- **COP ohne `device_class: power_factor`** (col-panic nutzt das) —
  power_factor ist semantisch ein Prozentwert.
- **WANDA 152 = Laufzeit seit letztem Start** (geklärt 2026-09-24): Zehntel-
  stunden, Reset beim Abschalten, max. ~6553 h — kein Gesamtzähler.
- Poll-Intervalle (Defaults): 15 s Live-Werte, 30 s Standard, 60 s Sollwerte,
  300 s Betriebsstunden.

## Vergleich mit col-panic-Integration

Andere Hardware (Mozart 13 AC RW60), daher andere Topologie — die
Register-Mappings validieren sich aber gegenseitig. **Identisch:** COP 100–103,
Leistungen 104–111, Status WP 200, TWE 100–104, Heizkreis 150/153/155/156.
**Abweichend:** bei ihm 50 = Speichermodul Heizen, 51 = Speichermodul TWE,
30 = Heizkreismodul (die Hydrobox fasst das in 50 zusammen); Außentemperatur
liest er aus 254/255, bei uns sind das Fühler-Rohwerte (T1/AI6) und die
Außentemperatur steht in 275/276 (verifiziert).

## Quality Scale (Stand 2026-11-03)

Bronze und Silver erfüllt (eigene Einschätzung; offiziell nur für Core):
`has_entity_name = True` mit Namen ohne „WP “/„HB “/„WPM “ (`short_name` in
`entity.py`) – Entity-IDs setzt `assign_entity_ids` weiterhin fest auf
`<plattform>.<unique_id>`. `PARALLEL_UPDATES` 0 (lesend) / 1 (schreibend),
Reauth-Flow fürs Web-Passwort (`WebAuthError` → `ConfigEntryAuthFailed`),
Config-Flow-Tests 100 %, Gesamtabdeckung > 95 % (`pytest --cov`).

Gold ohne Übersetzungen erledigt: Diagnostics (`diagnostics.py`, Rohblöcke
aus `BoeschCoordinator.raw_blocks`), Seriennummer/Firmware aus
`Device/GetAllDevices` per Web-Coordinator ins Device-Registry (bei jedem
Web-Poll neu gelesen, dazu Firmware-Sensoren `*_firmware` je Gerät),
`configuration_url`, `Reg.entity_category`/`Reg.enabled_default`, Aufräumen
verwaister Entities/Geräte nach dem Setup (`_async_remove_stale` gegen
`runtime_data.entity_keys`, gefüllt von `assign_entity_ids` – neue Entities
deshalb immer darüber anlegen, sonst werden sie beim nächsten Start gelöscht;
aufgeräumt wird nur in Plattformen aus `runtime_data.platforms`, damit eine
gescheiterte Plattform ihre Registry-Einträge behält),
`async_remove_config_entry_device`, Doku-Abschnitte im README.
Bewusst ausgenommen: `dynamic-devices` (feste Hardware). `repair-issues`:
nur die Selbstabschaltung der feinen Heizkurve (Passwort deckt Reauth ab).

Übersetzungen (Gold komplett): `translation_key` = unique_id ohne „boesch_“
(`entity.translation_key`), Ausnahmen: Kurven-Stützpunkte teilen sich
`hb_hk1_heizkurve`/`hb_hk1_kuehlkurve` mit Platzhalter `{temperature}`; frei
benannte Fühlereingänge behalten `_attr_name`. Namen/Zustände in
`strings.json` = `translations/de.json` + `translations/en.json`, Icons in
`icons.json`, Fehler unter `exceptions`. Enum-/Select-Zustände und
water_heater-Modi sind englische Schlüssel (Breaking Change, bewusst in Kauf
genommen 2026-11-03). `tests/test_translations.py` prüft, dass jede Entity und
jeder Zustand in beiden Sprachen steht – neue Entity = Eintrag in allen drei
JSON-Dateien.
Platin erfüllt: `mypy --strict` fehlerfrei (`mypy.ini`, läuft in CI im Job
„Tests“). Config-Flow nutzt `probatio` (HA-Ersatz für voluptuous seit 2026.9)
→ Mindestversion HA 2026.9 in `hacs.json`.

## Release-Ablauf

Versionsformat seit 2026-11: **Datum `JJJJ.M.N`** wie bei Home Assistant
(erstes Release im Monat `.0`, weitere `.1`, `.2` …; z. B. `2026.11.0`). Davor
Semver bis 0.6.0. Breaking Changes erkennt man nicht an der Nummer → im
CHANGELOG mit „⚠️ **Breaking**“ markieren.

Nutzer-sichtbare Änderungen laufend in `CHANGELOG.md` unter `## [Unreleased]`
eintragen (Stil: kurze Stichpunkte für Nutzer, kein Entwickler-Kram). Beim
Release:

1. `## [Unreleased]` → `## [x.y.z] – <Titel>` umbenennen, neuen leeren
   `## [Unreleased]`-Abschnitt darüber anlegen.
2. `version` in `custom_components/boesch/manifest.json` setzen, Commit
   „Version x.y.z“.
3. Annotierter Tag `vx.y.z`, `main` + Tag pushen.
4. `gh release create vx.y.z --title "vx.y.z – <Titel>" --notes-file <Abschnitt>`
   (nur der Abschnitt der Version, ohne Überschrift).

## Offene Punkte

1. **TWE-Leistung im Web**: Auflösung während einer TWE-Ladung messen
   (`scripts/web_probe.py --host <ip> --watch 600 --twe`).

## Webinterface (Kermi x-center)

Das Bösch-Webinterface ist ein **Kermi x-center** („Wärmepumpenmanager
RW60“, Firmware IFM 1.6.5.44, seit 2026-12 1.6.5.94; WANDA 1.1.2.40),
ausgewertet per HAR-Mitschnitt (`captures/`, gitignored; Aufnahme mit
`PLAYWRIGHT_BROWSERS_PATH=~/Library/Caches/ms-playwright har-capture get <ip>
--patterns network-device` – ohne die Variable sucht har-capture Chromium auf
macOS in `~/.cache` und will neu laden; Installation `pipx install
'har-capture[cli,capture]'`). Beim Durchklicken schreibt die Web-UI teils
selbst Werte (2026-12-08: Parallelverschiebung, Störsollwert, Backup) →
danach prüfen.

Firmware-Update 1.6.5.44 → 1.6.5.94 (Mitschnitte 2026-11-02/2026-12-08,
`wellknown-datapoints.js` verglichen): alle bekannten IDs unverändert; neu sind
nur EEBUS (35), LFP-Batterie (11), `EcoIDU_HeaterMaxElectricalPower1/2`,
`…OilreturnActive` – keiner davon liefert an unserer Anlage Werte (live
geprüft); `Quarzit_*` sind nur Aliasnamen bestehender IDs.
Optional per Web-Passwort im Setup oder später unter Optionen → „Webinterface“
(gespeichert in den Optionen); Client in
`web_client.py`, read-only Test ohne HA: `scripts/web_probe.py --host <ip>`.

- Login `POST /api/Security/Login` → Cookie `XCenter`, manuell mitgeschickt
  (aiohttp verwirft Cookies von IP-Hosts). Session abgelaufen → HTML statt JSON.
- `Device/GetAllDevices`: Feld `Address` = Modbus-Adresse (40/50) → DeviceId.
- `DatapointConfigId`s sind Firmware-Konstanten (Kermi-Frontend:
  `wellknown-datapoints.js`), daher fest in `web_client.py`.
- Schreiben wie die Web-UI: `$type` (.NET-Typ) zuerst, `Single` als String.
- Die Heizkurve (`Curve2d`, 9 Stützpunkte −20…+20 °C, Feld `Info` unbekannt)
  wird nur als Ganzes geschrieben → vorher frisch lesen.

Eingebunden (nur was Modbus nicht hat): Heizmodus HK1 (Kurve/Festwert/Aus),
Festwert Heizen und Kühlen HK1, Heiz- und Kühlkurve HK1, Mischer-Öffnung HK1
(`HeatingCircuit_MixerPosition`; Mischer-Modus/-Konfig/-Laufzeit sind für
Benutzerlevel 10 gesperrt), Saison-Außentemperatur, Störsollwert Heizen,
Verdichter-Blockierung und Druck Ladekreis (beide WANDA, neben den Leistungen
die einzigen Web-Datenpunkte dort), Alarmzustand (`GlobalAlarmFlag`), Anwesenheit (`System_IsPresent`, schreibbar, am
Wärmepumpenmanager = DeviceId Null-GUID → eigenes Gerät `DeviceKey.MANAGER`).

Lesen immer mit `IgnoreErrors: true` (wie die Web-UI): sonst kippt ein einziger
gesperrter Datenpunkt die ganze Sammelabfrage („Lesen nicht erlaubt …“).
Werte ohne Betrieb (z. B. COP TWE) kommen als String `"NaN"` → None.

### ⚠️ Modbus schneidet Leistungen ab (2026-11-03 gemessen)

Die Leistungsregister 104–111 (Faktor 0,1 kW) sind **abgeschnitten, nicht
gerundet**. Das x-center liest dieselben Größen intern mit 0,01 kW (Register
2023 el. / 2028 thermisch, über das Modbus-TCP-Gateway **nicht** lesbar).
10 min Parallelmessung im Heizbetrieb (~1,1 kW el.): Modbus im Mittel
**−3,5 % el.** und −1,1 % thermisch gegenüber Web (passt zu 97–99 % der Punkte
zu Abschneiden). Folge: Stromzähler zu niedrig, JAZ um ~2–3 % geschönt.
Update-Rate Web: el. Leistung ändert sich im Mittel alle ~8 s.

Option „Hochauflösende Leistungswerte“ (`web_power`): der LIVE-Coordinator
ersetzt nach dem Modbus-Read die 8 Leistungs-Keys durch die Web-Werte
(`WEB_POWER` in `coordinator.py`), Rückfall auf Modbus pro Poll bei Web-Fehler.
Entity-IDs/Statistik bleiben. TWE-Auflösung noch offen (siehe Offene Punkte).

### Datenpunkt-Übersicht (Webinterface ↔ Modbus)

Alle Datenpunkte aus dem HAR-Mitschnitt (101) plus live gefundene. Spalten:
**Zugriff** R = nur lesen, RW = schreibbar; UL = nötiges Benutzerlevel zum
Schreiben, falls > 10 (Endkunde = 10). **Modbus** = Register (W = WANDA 40,
H = Hydrobox 50). **Angebunden** = woher die Integration den Wert holt;
„später“ = Kandidat für später, „–“ = bewusst nicht. **Notiz** für
nennenswerte Unterschiede zwischen Web und Modbus.

**WANDA**

| WellKnownName | Anzeige (Web) | Zugriff | Modbus | Angebunden | Notiz |
|---|---|---|---|---|---|
| `EcoODU_CombinedHeatpumpState` | Status Wärmepumpe | R | W 200 | Modbus | |
| `EcoODU_CurrentCOP` | Aktueller COP | R | W 100 | Modbus | Web: Kommazahl (intern Register 2121/2122 als Float), Modbus Faktor 0,1 |
| `EcoODU_CurrentCOPHeating` / `…TWE` / `…Cooling` | Aktueller COP Heizen/TWE/Kühlen | R | W 101–103 | Modbus | Web liefert `"NaN"` ohne Betrieb |
| `EcoODU_CurrentOutputCapacity` | Aktuelle Leistung | R | W 104 | Web (Haken), sonst Modbus | **Web 0,01 kW** (intern Register 2028), Modbus 0,1 kW **abgeschnitten**: −1,1 % gemessen |
| `EcoODU_CurrentOutputCapacityHeating` / `…Twe` / `…Cooling` | Aktuelle Leistung Heizen/TWE/Kühlen | R | W 105–107 | Web (Haken), sonst Modbus | wie oben; TWE-Auflösung noch nicht gemessen |
| `EcoODU_CurrentPowerInverter` | Akt. elektr. Leistung | R | W 108 | Web (Haken), sonst Modbus | **Web 0,01 kW** (intern Register 2023, über Modbus TCP nicht lesbar), Modbus abgeschnitten: **−3,5 %** gemessen; Web ändert sich im Mittel alle ~8 s |
| `EcoODU_CurrentPowerInverterHeating` / `…Twe` / `…Cooling` | Akt. elektr. Leistung Heizen/TWE/Kühlen | R | W 109–111 | Web (Haken), sonst Modbus | wie oben; TWE-Auflösung noch nicht gemessen |
| `EcoODU_CurrentPowerInverterPV` / `…HeatingPV` / `…TwePV` / `…CoolingPV` | Akt. elektr. Leistung (…) PV | R | – | später | PV-Anteil der el. Leistung, nur Web |
| `EcoODU_PvIsActive` | Status PV Modulation | R | W 300 | Modbus | |
| `EcoODU_CompressorBlockState` | Status Blockierung Verdichter | R | – | **Web** | Enum 0–9 (Grund); intern Register 2120, über Modbus TCP nicht lesbar; W 200 zeigt nur „blockiert“ |
| `EcoODU_Link_Druck_Flowmeter_Ladekreis` | (Heizkreisübersicht, ohne Menüeintrag) | R | – | **Web** (`sensor`, bar) | Anlagendruck am Durchflusssensor, 1,4 am 2026-12-08; Einheit nur aus der Übersichtsseite (`HeatingCircuitOverviewRubin`), keine Datenpunkt-Konfig im Mitschnitt |
| `EcoODU_Link_P11_Niederdruck` / `…P12_Hochdruck` | Nieder-/Hochdruck Kältekreis | ? | – | später | IDs in `wellknown-datapoints.js`, nie gelesen – Lesbarkeit für UL10 offen |
| `EcoODU_OperationHoursCompressor` | Betriebsstunden - Verdichter | R | W 152 | Modbus | trotz Name = Laufzeit seit letztem Start |
| `EcoODU_Oelheizung` | Ölheizung | R | – | – | |
| `EcoODU_RequestedPowerHeating` / `…Twe` / `…Cooling` | Leistungsanforderung Heizen/TWE/Kühlen | R | – | später | nur Web |

**Hydrobox**

| WellKnownName | Anzeige (Web) | Zugriff | Modbus | Angebunden | Notiz |
|---|---|---|---|---|---|
| (ohne) | Status Heizkreis HK1 | R | H 150 | Modbus | |
| `HeatingCircuit_TemperatureActualValue` | Isttemperatur Heizkreis HK1 | R | H 151 | Modbus | |
| `HeatingCircuit_TemperatureSetpoint` | Solltemperatur Heizkreis HK1 | RW (UL40) | H 152 | Modbus (lesen) | Schreiben nur Installateur |
| `HeatingCircuit_OperationMode` | Betriebsart HK1 | RW | H 154 | Modbus | |
| `HeatingCircuit_EnergyMode` | Energiemodus HK1 | RW | H 155 | Modbus | |
| `HeatingCircuit_TemperatureAdjust` | Parallelverschiebung Kurve HK1 | RW | H 156 | Modbus | |
| `HeatingCircuit_ManualSaison` | Manuelle Saisonauswahl HK1 | RW | H 157 | Modbus | |
| `HeatingCircuit_SummerModeUpperThreshold` / `…LowerThreshold` | Sommer-/Winterbetrieb HK1 | RW | H 158 / 159 | Modbus | |
| `HeatingCircuit_ChangeOverUpperThreshold` / `…LowerThreshold` | Kühlbetrieb Ein/Aus HK1 | RW | H 160 / 161 | Modbus | |
| `HeatingCircuit_SummerMode` | Sommerbetrieb HK1 | R | H 162 | Modbus | |
| `HeatingCircuit_ChangeOver` | Kühlbetrieb HK1 | R | H 163 | Modbus | |
| `HeatingCircuit2_EnergyMode` | Energiemodus HK2 | RW | H 180 | Modbus (HK2 opt-in) | |
| `HeatingCircuit_HeatingWaterMode` | Heizmodus HK1 | RW | – | **Web** | Kurve / Festwert / Aus |
| `HeatingCircuit_FixedSetpointHeating` | Konstanter Sollwert Heizkreis HK1 | RW | – | **Web** | |
| `HeatingCircuit_FixedSetpointCooling` | Konstanter Sollwert Kühlkreis HK1 | RW | – | **Web** | |
| `HeatingCircuit_HeatingCurve` | Stützpunkte Heizkurve | RW | – | **Web** | `Curve2d`, 9 Punkte −20…+20 °C, nur als Ganzes schreibbar |
| `HeatingCircuit_CoolingCurve` | Stützpunkte Kühlkurve | RW | – | **Web** | nicht im Mitschnitt, live gelesen; `Curve2d`, 5 Punkte bei 15/25/30/35/40 °C |
| `HeatingCircuit_MixerPosition` | Mischer-Öffnung HK1 | R | – | **Web** | nicht im Mitschnitt, live gelesen; `…MixerMode` / `…ConfigMixingCircuit` / `…RuntimeMixer` für UL10 gesperrt |
| `HeatingCircuit_Offset{Eco,Normal,Comfort,Custom}` (+ `…Cooling`) | Offsets HK1 (8×) | RW | – | später | −10…+10 K |
| `HeatingCircuit_HeatExchangeType` | Wärmeübertrager HK1 | RW | – | später | |
| `HeatingCircuit_Name` | Heizkreisname HK1 | RW | – | – | |
| `HeatingCircuit_OffsetTroja` / `…TrojaEnabled` | Externe Parallelverschiebung HK1 | RW (UL30) | – | – | Installateur |
| `HeatingCircuit_RoomPanelDeviceId` | Zuordnung RBG HK1 | RW (UL30) | – | – | Installateur |
| `HeatingCircuit_OperatingHoursPump` | Heizkreispumpe 1 Laufzeit | R | H 300 | Modbus | |
| (ohne) | Ext. WEZ 1-1 / 1-2 Laufzeit | R | H 302 / 303 | Modbus (WEZ opt-in) | Bösch-Doku vergibt 301 dreifach; 2026-11-22 gemessen: 301 = HKP2, 302/303 antworten, 304 nicht. Einheit (min) bei Wert 0 noch unverifiziert; für 1-3 kein Register |
| `EcoIDU_HeatingTemperatureActual` | Isttemperatur Heizspeicher | R | H 1 | Modbus | |
| `EcoIDU_CoolingTemperatureActual` | Isttemperatur Kühlspeicher | R | H 50 | Modbus | |
| `EcoIDU_TweTemperatureActual` | Isttemperatur TWE | R | H 100 | Modbus | |
| `EcoIDU_TweSetpoint` | Solltemperatur TWE | R | H 101 | Modbus | |
| `EcoIDU_TemperatureSetpointTwe` | Konstanter Sollwert TWE | RW | H 102 | Modbus (`water_heater`) | |
| `EcoIDU_OneTimeTwe` | Einmalladung TWE | RW | H 103 | Modbus (`water_heater`) | |
| `EcoIDU_OneTimeTweSetpoint` | Sollwert Einmalladung TWE | RW | H 104 | Modbus | |
| `EcoIDU_TweEnableUser` | TWE aktivieren | RW | – | später | |
| `EcoIDU_ErrorSetpointTwe` | Störsollwert TWE | RW | – | später | |
| `EcoIDU_ErrorSetpointHeating` | Störsollwert Heizen | RW | – | **Web** (`number`) | 0–85 °C, Web-UI ganze Grad |
| `EcoIDU_HeatingEnableUser` / `EcoIDU_CoolingEnableUser` | Heizung / Kühlung aktivieren | RW | – | – | |
| `EcoIDU_HeatingSetpoint` / `EcoIDU_CoolingSetpoint` | Solltemperatur Heiz-/Kühlspeicher | R | H 2 / H 51 | Modbus | |
| `EcoIDU_RoomPanelDeviceIdTwe` | Zuordnung RBG TWE | RW (UL30) | – | – | Installateur |
| `EcoIDU_Tsensor1`…`4`, `…5` (T1), `…8`, `EcoIDU_TwSensor` | AI1–AI4, T1, AI8, Tw (IBH) | R | H 250–254, 257, 258 | Modbus (opt-in) | |
| `EcoIDU_StateDigitalInput1`…`7` | DI1–DI7 Status | R | – | später | Digitaleingänge, nur Web |
| `LuftTemperatur` | Außentemperatur | R | H 275 | Modbus | |
| `Aussentemperatur_gemittelt` | Gemittelte Außentemperatur | R | H 276 | Modbus | |
| `HP_Aussentemperatur_Saison` | Saison-Außentemperatur | R | – | **Web** | Grundlage der Saisonumschaltung |
| `DeviceType`, `Serialnumber` | Gerätetyp, Seriennummer | R | – | – | Geräteinfo |

**Wärmepumpenmanager (x-center, DeviceId Null-GUID)**

| WellKnownName | Anzeige (Web) | Zugriff | Modbus | Angebunden | Notiz |
|---|---|---|---|---|---|
| `GlobalAlarmFlag` | Alarmzustand | R (UL30 schreiben) | – | **Web** (`sensor`, Enum 0–3) | Interne Statuswerte; 0 keine Alarme, 1 Info, 2 Warnung, 3 Fehler |
| `System_IsPresent` | Anwesenheitsstatus | RW | – | **Web** (`switch`) | versteckt unter System-Einstellungen → Interne Statuswerte |
| `System_SoftwareUpdateState` | Softwareupdate Status | R | – | **Web** (`sensor`, Enum 0–9) | Seite „Update“; Web-UI schreibt beim Öffnen der Seite `InitiateApplicationUpdate` = true, wenn Status ≠ 0 → startet das Update! |
| `System_DownloadProgress` / `System_SoftwareUpdateInfo` | Downloadfortschritt / Softwareupdate Info | R | – | **Web** (`sensor`) | % bzw. Text (leer ohne Update); Info standardmäßig deaktiviert |
| `InitiateApplicationUpdate` | Update ausführen | RW | – | – | bewusst nicht (würde Firmware-Update starten) |
| `DH_SGReady1` / `DH_SGReady2` / `DH_SmartGridState` | EVU / SGReady2 / SmartGrid State | R | – | später | SG-Ready-Status; Invertierung (UL30) nicht |
| `S0_1_W` | S0_1 W | R | – | später | S0-Zählereingang in W (falls belegt) |
| `RemoteControlConnected` / `RemoteControlEnabled` | Verbunden mit Server / Serververbindung erlauben | R / RW | – | – | Kermi-Cloud |
| `DH_Led1` / `DH_Led2` / `DH_Output1` / `DH_Output2` / `DH_SendErrorToOutputs` | LEDs, Ausgänge | RW (UL20/30) | – | – | Installateur |
| `ReferenceId`, `SystemSerialNo` | Referenz-Id, Seriennummer | RW (UL20/40) | – | – | |

### Feine Heizkurve (`fine_curve.py`, Option `fine_curve`, 2026-11-19)

Integration rechnet die HK1-Kurve in 0,1 K und schreibt sie als Festwert
(Heizmodus `fixed`). Verifiziert 2026-11-19: das Gerät rechnet seinen HK1-Soll
als Interpolation der Bösch-Kurve über die **gemittelte** Außentemperatur
(H 276) + H 156 (32,7 °C bei 6,5 °C), daher Vorbelegung = Kurve + H 156.
Festwert nimmt Zehntel an (33.2 → 33.2), die Datenpunkt-Konfig hat keine
Schrittweite. Zustand (Stützpunkte, feine PV, aktiv) im `Store`, nicht in den
Optionen (Optionsänderung = Reload). Unload schaltet auf `curve` zurück und
merkt `resume` im Store vor: das nächste Setup schaltet sprungfrei wieder ein,
sofern der Heizmodus noch auf `curve` steht (sonst bliebe die Kurve nach jedem
„Neu laden“ aus). Ausnahme: Reload aus dem Update-Listener
(`runtime_data.reloading`) lässt `fixed` stehen und nimmt nur die
Sofort-Anhebung heraus (`async_drop_boost`). Neu geladen wird deshalb **nur**
über den Update-Listener: im Config-Flow kein `async_update_reload_and_abort`
und DHCP mit `reload_on_update=False` – ein zweiter Reload liefe mit
`reloading=False`. HA-Stop
entlädt nicht → STOP-Listener schreibt Festwert ohne Zuschlag/Sofort-Anhebung.
**Verifiziert 2026-11-20 (Nachtlauf, H 156 = 1):** H 156 wirkt im
Festwert-Modus **nicht** – HK1-Soll (H 152) und Puffer-Soll (H 2) = Festwert
exakt, `abweichung_hk1_soll` 0 (0,1 nur bis zum nächsten Modbus-Poll). Daher
`number.boesch_hb_hk1_parallel` bei aktiver feiner Kurve wirkungslos → feine
PV/Zuschlag nutzen. HA-Neustart (STOP-Write, Wiederaufnahme) und Halten bei
TWE am 2026-11-20 beobachtet; Abtauen noch nicht. Seit 2026-11-20 kein
Halten mehr bei TWE (Heizkreis steht ohnehin, Festwert wird nachgeführt), nur
noch beim Abtauen.

Fremd-Schreiber-Erkennung: weicht der Festwert am Gerät ≥ 0,05 K von
`last_written` ab → `foreign_write`, abschalten ohne Moduswechsel (wie
`mode_changed`); beide legen den Reparaturhinweis `fine_curve_stopped`
(persistent, `translation_key` `fine_curve_<grund>`, Texte unter `issues`) an,
gelöscht beim Einschalten bzw. wenn die Option aus ist. Nach eigenem Schreibfehler kein Vergleich. Voraussetzung:
`BoeschWebCoordinator.async_write` übernimmt den geschriebenen Wert sofort in
`data` (der Refresh ist entprellt, sonst Fehlalarm bei schnellen Writes).
Dev-Container: Neustart aus HA beendet `hass` mit Code 100, der Container
bleibt stehen → `docker start boesch-ha`.

Karte `heizkurve-card` (Vanilla JS, eigene `CARD_VERSION`) liegt in
`custom_components/boesch/frontend/`; `card.py` stellt sie unter
`/boesch_static/heizkurve-card.js?v=<Integrationsversion>` bereit und lädt sie
per `add_extra_js_url` (nur wenn http + frontend geladen sind;
`after_dependencies`, damit Tests ohne `hass_frontend` laufen).

Außerdem für später, aber nicht im Mitschnitt: HK2-Pendants von Heizmodus/Festwert/Heizkurve
(IDs in `wellknown-datapoints.js`), Szenen (z. B. „Trinkwassererwärmung“
ausführen/zurücksetzen), aktuelle Alarme.

## Quellen

- Bösch Modbusliste: `Reference/2026-07-21_Modbusliste_WANDA+Hydrobox.xlsx`
- [col-panic/homeassistant-boesch-heatpump-integration](https://github.com/col-panic/homeassistant-boesch-heatpump-integration)
- [jr42/py-kermi-xcenter](https://github.com/jr42/py-kermi-xcenter) (Kermi-Web-API, `docs/http_specification.md`)
- [solentlabs/har-capture](https://github.com/solentlabs/har-capture) (HAR-Mitschnitt mit Bereinigung)
