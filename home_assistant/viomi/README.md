# Viomi V8 — Local Map Manager for Home Assistant

> **Public release lane:** start with the [English documentation and portable offline toolkit](public/README.md). Only the explicit candidate allowlist is intended for independent review. The research and legacy installation files below remain for context; they are not a public installer or a sanitized distribution.

Lokalne narzędzia diagnostyczne, telemetria, interaktywna mapa i archiwizacja map robota Viomi V8 z fabrycznym firmware **3.5.3_0017**. Celem jest powtarzalne zarządzanie kondygnacjami, pokojami oraz ograniczeniami sprzątania bez wymiany firmware.

**Status: development / stabilizacja.** Nie jest to jeszcze uniwersalny komponent HACS ani potwierdzony instalator od zera. Aktualny zestaw źródeł powstał w wyniku rozwoju konkretnej działającej instalacji HA.

## Rozpocznij tutaj

- [Checkpointy i wersje](checkpoints/README.md) — niezmienne punkty odniesienia i przypięte źródła.
- [2026.12.06-1](checkpoints/2026.12.06-1/) — manifest 31 plików, kontrola integralności i staging bez instalacji.
- [Kryteria stabilności, testy i rollback](docs/RELEASE-GATES.md).
- [Dziennik badań mechanizmu map V8](V8-map-restore-research.md).
- [Poprzedni checkpoint migracji całego HA](../../checkpoints/2026.12.05-1/).

## Stan funkcji

| Obszar | Stan |
| --- | --- |
| Integracja lokalna i karta HA | Funkcje rozwijane i wdrażane etapami; pełny test regresji do wykonania |
| Pozycja, status i historia | Osobne migracje; wymagane wspólne testy |
| Archiwalne podglądy PNG/SVG | Narzędzia offline |
| Archiwizacja mapy natywnej parteru | Potwierdzona na urządzeniu |
| Odtworzenie tej samej mapy natywnej po restarcie | Potwierdzono zgodność plików |
| Odtworzenie dwóch różnych map kondygnacji | Do walidacji |
| Zgodność obrazu HA z mapą nawigacyjną | Otwarty problem |
| Dodatkowe pokoje 0.1.14 | Kandydat migracji, nie potwierdzone wdrożenie |
| Nowe ograniczenia podczas jazdy | Wymagają kontrolowanego testu sprzętowego |

**Mapa nawigacyjna i obraz chmurowy są niezależne.** Po przywróceniu mapy parteru obraz może nadal przedstawiać piętro. Nie uruchamiaj sprzątania z niezgodnego obrazu. Heartbeat mostka nie dowodzi aktualności geometrii.

## Architektura i moduły

| Warstwa | Źródła i przeznaczenie |
| --- | --- |
| Integracja HA | [install-viomi-local.py](install-viomi-local.py) — instalator historyczny |
| Interfejs | [install-interactive-map.py](install-interactive-map.py) — karta mapy i sterowanie |
| Mapy natywne | [viomi-native-ssh-capture.py](viomi-native-ssh-capture.py) — odczyt przez SSH |
| Transakcje map | [viomi-floor-control.py](viomi-floor-control.py) — kontrola i odtwarzanie |
| Mostek HA | [install-native-floor-bridge.py](install-native-floor-bridge.py) — przyciski i obsługa lokalna |
| Pokoje | [install-viomi-areas-0.1.14.py](install-viomi-areas-0.1.14.py) — dodatkowe obszary |
| Telemetria | [install-direct-position-15s.py](install-direct-position-15s.py), [install-error-code-fix.py](install-error-code-fix.py) |
| Diagnostyka offline | [audit-map-sections.py](audit-map-sections.py), [viomi_archive_preview.py](viomi_archive_preview.py) |
| Inne migracje i narzędzia | [Manifest checkpointu](checkpoints/2026.12.06-1/manifest.json) |

Ścieżki źródłowe pozostają niezmienione, ponieważ istniejące instalatory i konfiguracje mogą się do nich odwoływać. Manifest klasyfikuje je funkcjonalnie. Nie uruchamiaj wszystkich historycznych instalatorów po kolei: mogą nadpisać nowsze migracje.

## Zasady rozwoju i wdrażania

Rozwój Viomi odbywa się w gałęzi `viomi/stabilization`. Każdy checkpoint ma osobny katalog, pełny SHA, manifest, status testów oraz instrukcję odtworzenia. Klasyfikacja stable wymaga przejścia opisanych bramek. Bez automatycznego restartu HA, zapisu mapy lub uruchamiania sprzątania przez samą weryfikację checkpointu.

Przed migracją wykonaj kopię działającego HA i prywatnych danych robota. Nie publikuj map domu, konfiguracji z sekretami, kluczy SSH ani tokenów. Checkpoint źródeł nie zastępuje kopii działającej instalacji. Wersja stabilna powinna w przyszłości rozdzielić instalację od zera, aktualizację i narzędzia eksperymentalne.

## Archiwalne podglądy PNG/SVG

Wskaż plik eksportu parteru lub piętra. Do wykonania podglądu wystarcza terminal z Pythonem 3 i dwa pliki z tej samej wersji repozytorium: `audit-map-sections.py` i `viomi_archive_preview.py`, umieszczone obok siebie. Renderowanie odbywa się lokalnie, także po odłączeniu robota. Skrypt otwiera archiwa wyłącznie do odczytu.

## Terminal Home Assistant

Poniższa komenda zakłada, że oba skrypty znajdują się w `/config/viomi-tools/`.

```sh
python3 /config/viomi-tools/audit-map-sections.py \
  --preview-dir /media/Viomi-archiwum \
  /config/viomi-map-backups/parter-20261128-155349-156308Z.bin
```

W **Media → Moje media → Viomi-archiwum** znajdziesz wyniki o tej samej nazwie bazowej co archiwum. W instalacji z własnym katalogiem mediów podaj jego ścieżkę zamiast `/media`.

| Plik | Jak go użyć |
| --- | --- |
| PNG | Otwórz w Media, aby zobaczyć ściany i pomieszczenia oznaczone kolorami. Skrypt przycina puste obrzeża siatki. |
| SVG | Pobierz i otwórz w przeglądarce, aby zobaczyć legendę z numerami i dostępnymi nazwami pokoi, strefy sprzątania, strefy zakazu wjazdu oraz wirtualne ściany. SVG zawiera obraz i działa samodzielnie. |

W SVG strefa sprzątania ma zielony przerywany obrys, a zakaz wjazdu czerwony. Na siatce V8 800 × 800 skrypt nanosi numer pokoju, jeśli zapisane współrzędne etykiety wskazują komórkę tego pokoju. Przy braku nazwy pozostają numer i kolor. Informacje o szacowanych granicach sekcji i częściowym odczycie są pod legendą. Błąd za kompletną sekcją obrazu pozwala jeszcze pokazać siatkę. Brak kompletnej siatki uniemożliwia podgląd.

Aby przetworzyć wszystkie zapisane piętra, podaj kilka plików lub użyj wzorca:

```sh
python3 /config/viomi-tools/audit-map-sections.py \
  --preview-dir /media/Viomi-archiwum /config/viomi-map-backups/*.bin
```

Ponowne uruchomienie pomija identyczne wyniki. Jeśli nazwa celu jest zajęta przez inny plik, wybierz nowy katalog wyjściowy. Dotychczasowy raport JSON uzyskasz, podając jeden plik bez opcji `--preview-dir`.

**PNG/SVG nie przywracają mapy nawigacyjnej. Odtworzenie tej samej natywnej mapy potwierdzono; odtworzenie różnych map pozostaje otwarte.** Obrazy przedstawiają stan z chwili eksportu. Wygenerowanie lub otwarcie podglądu nie wysyła poleceń do robota.

## Testy

Z katalogu głównego repozytorium:

```sh
python3 home_assistant/viomi/audit-map-sections.py --self-test
python3 -m unittest discover -s tests -p 'test_viomi_archive_preview.py' -v
```

Testy generują archiwa w katalogu tymczasowym. Orientacja siatki, kody komórek oraz przeliczenie współrzędnych stref opierają się na [referencyjnym parserze Viomi](https://github.com/PiotrMachowski/Python-package-vacuum-map-parser-viomi).

