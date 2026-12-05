# Checkpoint 2026.12.05-1

Rozwojowy zestaw migracji **istniejącej** instalacji HA. Źródła przypięte do `81765729e4ecc54753537671570fd2e2f7f40e5e`. [Manifest](manifest.json) podaje ścieżki i Git blob SHA; [instalator](install.py) pobiera i sprawdza dokładne pliki. Ich wewnętrzne zależności zachowują własne przypięcia.

- **viomi-error-codes** — Odczyt stanu po wdrożeniu potwierdzony; restart Core dla nowego dekodera.
- **viomi-position** — Kandydat; częstotliwość i zgodność geometrii do sprawdzenia.
- **viomi-floor-bridge** — Mostek działa; różne mapy i zgodność obrazu NIEpotwierdzone. Nie uruchamiać podczas sprzątania.
- **viomi-rooms** — Migracja 0.1.13/0.1.14; wdrożenie niepotwierdzone; poprawna mapa jest warunkiem sterowania.
- **pv-tiles** — Kafelki 0 W i 2,9 kWh potwierdzone 05.12; bez zmiany historii energii.
- **pv-maintenance** — Migracja istniejącego PV; nie uruchamiać automatycznie po pv-tiles.
- **haier-adaptive-audit** — Karta diagnostyczna HA, nie aktualizacja oprogramowania NanoPi.

## Użycie

Pobierz `install.py` z pełnego SHA commitu zawierającego ten katalog. W Terminalu HA:

```bash
python3 /tmp/iot-checkpoint.py --list
python3 /tmp/iot-checkpoint.py --stage all
python3 /tmp/iot-checkpoint.py --check viomi-rooms
# Dopiero po weryfikacji warunków i kopii HA:
python3 /tmp/iot-checkpoint.py --apply viomi-rooms
```

`--stage all` zapisuje wyłącznie instalatory w /config/iot-checkpoints/2026.12.05-1. `--check` to samotest lub dry-run konkretnego skryptu; nie test sprzętowy. `--apply` uruchamia wyłącznie jedną wybraną migrację. Restart Core jest decyzją operatora. Nie uruchamiaj podczas sprzątania lub transakcji map. Nie wykonuj wszystkich starych migracji po kolei.

## Odtwarzanie i otwarte kwestie

Zachowuj pełną kopię HA, lokalne archiwa Viomi i kopie poszczególnych instalatorów. Żadne dane domu ani klucze nie są dołączone. W razie problemu cofnij konkretną migrację z jej kopii, nie instaluj na ślepo starszych wersji. Instalacja od zera i odzyskanie całego systemu nie są przetestowane. Wyświetlanie poprawnej mapy po przełączeniu kondygnacji jest otwartym problemem Viomi: nie potwierdzaj niezgodnego obrazu i nie uruchamiaj sprzątania na jego podstawie.
