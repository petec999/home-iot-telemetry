# PV i energia

Solis, Growatt, Grott, Tauron, prognozy pięciu połaci, pomiary energii. Aktualny zestaw migracji: [checkpoint](../../checkpoints/2026.12.05-1/).

- `finish-pv-maintenance.py` — utrzymanie istniejącej konfiguracji.
- `configure-forecast-planes.py` — prognozy produkcji.
- `prefer-grott-telemetry.py` — lokalne źródło Growatt z kontrolowanym fallbackiem.
- `fix-overview-pv-tiles.py` — dwa kafelki, bez zmiany statystyk energii.
- `audit-energy-panel.py` — audyt bilansu.

Stan 05.12.2026: kafelki odczytane w HA; Growatt w trybie zastępczym cloud, lokalny Grott do weryfikacji po wznowieniu produkcji. Nie usuwaj historycznych encji bez sprawdzenia statystyk. Pozostałe skrypty są wcześniejszymi migracjami, nie zbiorczym instalatorem.
