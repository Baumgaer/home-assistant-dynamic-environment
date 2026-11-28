# Gegenprüfung — Legacy-System vs. Dynamic Environment

Stand: 2026-11-28. Basis: Read-only-Mitschnitt der Produktionsinstanz
(`/tmp/opencode/ha-dump/`: Automations-YAML, Scripts, Registry-Fakten) und
der Implementationsstand dieses Repositories (P0–P5, 56 Tests, Live-Smoke mit fünf Domänen-Tiefenprüfungen).

Das Legacy-System besteht aus ~50 Automations/Scripts in YAML mit
globalen `input_*`-Helfern, hartverdrahteten Entity-IDs und Zeitschienen
als einzelnem Zustandsgedächtnis. Ziel des Neubaus war **Verhalten 1:1**,
Architektur aber als Facts→Modi→Regeln→Controller (PLAN.md). Diese
Gegenprüfung listet, was davon verifiziert ist und wo Lücken bleiben.

## Verhalten: Abgleich Legacy → neu

| Legacy-Mechanismus | Neu | Status |
|---|---|---|
| `praesenz_*`-Pickups → Raum „belegt", Nachlaufzeiten | Coordinator: `praesenz`-Rolle, `belegt`/`belegt_seit_min`-Fakten | ✅ PHCC + Live-Smoke (An→Licht an, Aus→Licht aus) |
| Licht nach Helligkeit (`lux_min`-Schwellen pro Raum) | `licht`-Controller Auto-Pfad, Schwellen als Number-Entities | ✅ PHCC (`lux=30` schaltet, `lux=400` nicht) |
| Zirkadische Dimmung/Tonfarbe (Tageskurve) | `engine/circadian.py`, `brightness_pct`/`color_temp_kelvin` | ✅ Unit-Tests; Live: on/off verifiziert, Werte nicht geprüft (Template-Lampen ohne Helligkeit) |
| Manuelle Lampe an → Automation hält sich zurück, bis Raum leer | Override-Fenster (`override_dauer`), leerer Raum = Frischstart | ✅ PHCC + Live (inkl. gefundenem Bug „Override endete nie") |
| Roladen: zu nach Sonnenuntergang, auf nach Sonnenaufgang | `nachtruhe_rolladen`-Regel (Elevation −4°/+2°) mit `aufhebung` | ✅ PHCC-Regeltests + Live gegen Demo-Cover (Intent 40→80, D-2026-16) |
| Blendfrei: Roladen auf 40 % bei tiefem Sonnenschein | `blendfrei`-Regel | ✅ Unit + Regel-Engine-Tests |
| Heizung: eco nach x min leer, Rückholung per gelernter Aufheizrate | `heizung`-Controller, `aufheizrate` gelernt (Fenster-/Override-Filter), `rücksicht`-Puffer | ✅ PHCC + Live gegen Demo-Climate (eco-Intent 22→20, Lapse→17) |
| Nachtruhe/rücksicht: helle Lampen aus, Dimm-Deckel 12 % | `rücksicht`-Fakt + `rücksicht_kapp`-Regel + Controller-Caps | ✅ Unit/PHCC |
| Abwesenheit → alles aus, Frostschutz | Hausmodus-Auflösung (Rang 0), `Abwesenheit`-Pfade | ✅ PHCC |
| Alarmo-Modi als Auslöser | optionale `security_entity`-Brücke (D-2026-04, aus) | ✅ PHCC-Integrationstest (armed_away→Abwesenheit schlägt Anwesenheit); echtes Alarmo nie getestet |
| Anwesenheitssimulation | bewusst nicht portiert (PLAN: Sicherheit out of scope) | n/a |
| Staubsauger nach Zeitfenster, nicht belegt/nicht rücksicht | `aufgaben`-Scheduler (Ein-Spur, Intervall, Fenster) | ✅ PHCC + Live gegen Demo-Vacuum (Start→cleaning, `an:false`→returning) |
| Benachrichtigungs-Freigaben pro Modus/Lautstärke | `kanal_freigabe`-Matrix, `ducking_level` | ✅ PHCC (Matrix), Ducking nur Code |
| Personen-Weckzeiten/Bett-Erkennung | `persons.py` (Weckzeiten, `wach`-Fenster) | ✅ abgeglichen: Legacy-Anker ist die Bettbelegungs-Automation (`input_select.schlafzimmermodus`); neu ist die Obermenge mit Bewegungs-Bestätigung — kein Legacy-Verhalten verloren |
| Energiepreis-/PV-Harte | `energiepreis`-Fakt vorhanden; Steuerung v2 | offen (PLAN: v2) |

## Wo der Neubau **mehr** liefert als Legacy

- Ein konfigurierbares Weltmodell (Räume/Klassen/Graph) statt
  Handverdrahtung; Umbauten per Konfiguration/Import, nicht per YAML-Suche.
- Regeln als datengetriebene, validierte Dateien mit Vorrangfolge statt
  50 fadenförmiger Triggern; kaputte Nutzerregeln schaden nicht (D-2026-16).
- Boundaries (Schwellen) als Number-Entities zur Laufzeit änderbar.
- Override-Fenster mit definiertem Ende statt `input_boolean`-Merkzettel.

## Erkannt und behoben (diese Nacht, jeweils mit Regressionstest)

1. `Event` ohne `.entity_id` → kein State-Event kam je an (7db17c1).
2. Tick/Override-Laufer im Executor-Thread statt Eventloop (7db17c1).
3. Override endete nie, wenn der Raum leer wurde (4942054).
4. Blockierendes Disk-I/O im `async_setup_entry` → Executor-Job (4942054).
5. Rulesets luden `str(hass.config.path)` (Methode, nicht Verzeichnis) →
   Nutzer-Rulewerke wurden **nie** geladen; erst durch die Live-Gegenprüfung
   im Smoke gefunden (7f16921).
6. Intent-Dedup konnte verordnete Befehle schlucken (7f16921, D-2026-16).
7. Befehle auf nicht existierende Entities galten als zugestellt (HA
   warnt nur und lässt es sein) — ein Boot-Race verlor den Saugerlauf
   für ein volles Intervall; issue() prüft jetzt die Targets (Regression
   im Test), gefunden vom Frisch-Boot-Smoke.
8. on→off→on bei gleichem Payload wurde vom Dedup geschluckt — zweiter
   Raum-Besuch blieb dunkel; Dedup ist jetzt „letzte Kommandos pro Entity“
   (D-2026-13a, vom Live-Override-Smoke gefunden).
9. Heizungs-Intents kamen nie gegen den `preset_halt_min`-Anti-Thrash an —
   changed/lapsed Intents entsperren jetzt Halte- und Dedup-Gedächtnis
   (D-2026-16a, vom Live-Smoke gegen das Demo-Climate gefunden).
10. Der Lauf-Intervall des Staubsaugers war nur Memory-Zustand — nach einem
    HA-Neustart konnte er sofort wieder anfangen (Legacy hielt das in
    `input_datetime`); das Lauf-Ende wird jetzt als `sauge_ende` im
    gelernt-Speicher persistiert (Neustart-Regressionstest).
12. Tick-Sturm: ein dauerhaft geltender `an:true`-Intent schrieb bei jedem
    Tick das Lauf-Ende (0) in `entry.data`, jede Persistierung löste per
    `config_changed` einen neuen Tick aus — Selbstverstärkung bis zur
    API-Unbrauchbarkeit (vom Live-Smoke nach der sauge_ende-Erweiterung
    gefunden). Doppelte Sicherung: Re-Queue ist idempotent, und
    Lernwert-Schreiben persistieren still (`notify=False`, D-2026-05
    Zusatz); Konvergenz-Regressionstest.
11. Der Kanalwert `nie` stand in der Dringlichkeits-Skala auf −1 und schaltete
    Benachrichtigungskanäle damit komplett **an** statt zu sperren; `nie`
    liegt jetzt oberhalb aller Stufen und unbekannte Werte sperren fail-closed
    (Code-Review, Regressionstest).

## Restrisiken / offene Gegenprüfung

- ~~Zirkadische Kurve gegen Legacy-Wertetabelle abgleichen~~ — erledigt:
  punktgenau gegen `scripts.yaml` geprüft, Werte in
  `test_circadian_legacy_table` festgezurrt; zwei bewusste Abweichungen in
  D-2026-08 (Addendum) dokumentiert.
- **Personen-/Bettlogik**: `person_wach` hängt an Sensor-Zuverlässigkeit
  (PLAN offener Punkt 4) — Fallback „Bewegung + Zeitfenster“ ist bereits
  die Implementierung; Bettsensor-Fehlfunktionen verschieben nur `wach`.
- **Heiz-Rückholmepuffer** gegen Legacy-Nachlaufzeiten: Formeln analog,
  Deltas liegen in den Bounds — Feinjustage muss ein Realbetrieb zeigen.
- Live verifiziert sind inzwischen Beleuchtung, Beschattung, Heizung und
  Aufgaben (Demo-Backends im Testinstanz-Setup; dabei gefunden: Scheduler
  muss `vacuum.start` statt `vacuum.turn_on` rufen — D-2026-15 Zusatz).

## Fazit

Alle P0–P5-Kernpfade sind implementiert, 56 Tests grün, und die
wichtigsten Legacy-Pfade (Präsenz→Licht→Override→Regeln, Roladen,
Heizrückholung, Staubsauger-Fenster) sind auf einer echten HA-Instanz
gegengeprüft — inklusive Reparaturen-, Diagnostics- und
dashboard-Pfad. Vor Produktivsetzung bleiben die
Realbetrieb-Feinjustagen (Tabelle oben, letzte drei Zeilen) und die
Doku-Pflege (P6).
