# Viomi V8 (firmware 3.5.3_0017)

## Aktualny stan referencyjny — 12.12.2026

**To dokumentacja działającej instalacji referencyjnej i prac rozwojowych, nie gotowy instalator publicznego wydania.** Publiczna integracja pozostaje osobnym projektem.

| Obszar | Stan na jednostce referencyjnej |
|---|---|
| Mapy kondygnacji | Dwie odrębne natywne kopie, prywatne nazwy, galeria i pełnoekranowe podglądy |
| Transfer natywny | Przeniesienie na piętro i powrót na parter potwierdzone odczytem wszystkich plików po normalnym rozruchu; kopie źródłowe zachowane |
| Sprzątanie całego piętra | Pełny cykl 11.12 ukończony bez raportowanego błędu; nie kwalifikuje sterowania pojedynczym pokojem |
| Bieżący obraz | Parser Viomi V3 naprawia dwa rzeczywiście zaobserwowane przypadki brakującej synchronizacji kursora przy nieznanej pozycji stacji lub robota. Ścisła bramka tożsamości ukrywa niezweryfikowany obraz |
| Ślad i pozycja | V4 wdrożony, ukrywanie nieświeżej lub niezgodnej pozycji; V5 obsługi asynchronicznej historii pozostaje kandydatem |
| Język komunikatów | Lokalny selektor HA z 11 opcjami; rzeczywiste przełączenia PL ↔ EN potwierdzone odczytem robota |
| Telemetria głosu | V3: odczyt co 5 min w spoczynku i dodatkowe odświeżanie co 30 s podczas operacji; rzeczywiste EN → PL potwierdzone po 8,9 s od rozpoczęcia skryptu |
| Pakiety głosowe | 11 pobranych archiwów, 889/889 istniejących nagrań zgodnych z manifestem; 9 kompletnych pakietów, PT/TR po jednym brakującym nagraniu |
| Interfejs głosu | Selektor i status wdrożone na dashboardzie. Osadzenie wewnątrz sekcji „Głośność komunikatów / Test głosu” jest przygotowanym kandydatem, nie wdrożeniem |
| Natywna edycja pokoi | Rekonstrukcja i diagnostyka kandydatów; natywny zapis, podział i scalanie niezakwalifikowane |

Pełne rozróżnienie wyników sprzętowych, testów syntetycznych i dalszych bramek: **[Stan projektu](native-preview/STATUS.md)**. Szczegóły głosu: [katalog i kwalifikacja pakietów](native-preview/voice-language/VOICE-CATALOG.md). Historyczny dziennik prac: [PROJECT-STATE.md](native-preview/PROJECT-STATE.md).

Przełączenie natywnej mapy nie stanowi pozwolenia na sprzątanie pokoi lub stref. Wymagane są świeże dane, zgodność obrazu i kalibracji, potwierdzenie fizycznego położenia oraz ponowna kontrola mostka. Nie należy odblokowywać nawigacji z samej galerii archiwalnej.

## Ujednolicenie z publiczną wersją — 07.12.2026

Publiczny [Viomi V8 Local Map Manager rc.28](https://github.com/petec999/viomi-v8-local-map-manager/tree/checkpoint/0.1.0-rc.28) przeszedł CI; nadal nie zastępuje domowej integracji. Kolejność migracji określa [feature parity](https://github.com/petec999/viomi-v8-local-map-manager/blob/main/docs/FEATURE-PARITY.md).

Pierwszy kandydat do przeglądu: [preview-core-freshness.py](preview-core-freshness.py). W domowym kodzie `always_update=False` i brak znacznika próbki mogą powodować stary czas publikacji mimo poprawnego odpytywania. Znacznik `sampled_at` będzie pochodził z udanego odczytu rdzenia, a `has_map` i `charging` z osobnych bieżących odczytów, bez zastępowania brakujących danych cache. Sam stary `last_reported` nie dowodzi awarii komunikacji.

```sh
python3 preview-core-freshness.py --self-test
python3 preview-core-freshness.py /config/custom_components/xiaomi_viomi/coordinator.py
```

Skrypt generuje diff do przeglądu, nie instaluje plików, nie restartuje HA i nie komunikuje się z robotem. Test syntetyczny przeszedł; zgodność z dokładnym zainstalowanym źródłem, rzeczywiste czasy odczytów oraz obciążenie i historia wymagają weryfikacji przed wdrożeniem.

## Natywna edycja pokoi na dowolnej obsługiwanej mapie

Docelowy edytor ma zmieniać pokoje bezpośrednio w natywnych mapach urządzenia,
bez ograniczenia do parteru/K11 i bez zastępowania tej funkcji strefami HA.
Po wczytaniu nowej zgodnej mapy ma sam rozpoznać jej identyfikator i pokoje.
**Natywny zapis zmian nie jest jeszcze wdrożony ani zweryfikowany.**
Bramki odczytu, serializacji, bezpieczeństwa zapisu i testów opisano w
[natywnej specyfikacji edytora](native-preview/NATIVE-ROOM-EDITOR-ROADMAP.md).

## Moduły

| Moduł | Plik |
|---|---|
| Lokalna integracja | [install-viomi-local.py](install-viomi-local.py) |
| Karta mapy | [install-interactive-map.py](install-interactive-map.py) |
| Odczyt natywnych map | [viomi-native-ssh-capture.py](viomi-native-ssh-capture.py) |
| Bezpieczne transakcje map | [viomi-floor-control.py](viomi-floor-control.py) |
| Mostek przycisków HA | [install-native-floor-bridge.py](install-native-floor-bridge.py) |
| Podgląd aktualnie używanej mapy | [native-preview/install.py](native-preview/install.py) |
| Dodatkowe pokoje | [install-viomi-areas-0.1.14.py](install-viomi-areas-0.1.14.py) |
| Pozycja i status | [install-direct-position-15s.py](install-direct-position-15s.py) · [install-error-code-fix.py](install-error-code-fix.py) |
| Badania | [V8-map-restore-research.md](V8-map-restore-research.md) |

[Checkpoint 2026.12.05-1](../../checkpoints/2026.12.05-1/) — pojedyncze migracje, nie instalacja od zera. Pliki prywatnych map pozostają na HA.

## Podgląd aktualnie używanej mapy

W instalacji z działającym mostkiem Floor Control uruchom w Advanced SSH & Web Terminal skrypt z tego samego checkoutu co trzy sąsiednie moduły.

```sh
python3 home_assistant/viomi/native-preview/install.py --apply
```

Instalator pobiera obraz przez uwierzytelnione Media HA i porównuje go z lokalnym PNG. Po komunikacie `OK` odśwież pulpit. Karta pokazuje kondygnację, ID oraz czas ostatniego odczytu z robota. Przed potwierdzeniem sprawdź obraz i fizyczne położenie odkurzacza. Mostek ponownie odczytuje mapę i sprawdza jej ID oraz SHA-256 siatki. Zakres działania pokoi i stref zależy od zgodności ich danych oraz kalibracji z aktualnie używaną mapą.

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

**PNG/SVG nie przywracają mapy nawigacyjnej.** Na jednostce referencyjnej zweryfikowano natywne przełączenie z piętra na parter i późniejszy krótki powrót do stacji. Nie dowodzi to poprawności dowolnych przyszłych przełączeń ani nawigacji między kondygnacjami. Obrazy przedstawiają stan z chwili eksportu; ich wygenerowanie lub otwarcie nie wysyła poleceń do robota.

## Testy

Z katalogu głównego repozytorium:

```sh
python3 home_assistant/viomi/audit-map-sections.py --self-test
python3 -m unittest discover -s tests -p 'test_viomi_archive_preview.py' -v
python3 -m unittest discover -s home_assistant/viomi/native-preview -p 'test_*.py' -v
```

Testy generują archiwa w katalogu tymczasowym. Orientacja siatki, kody komórek oraz przeliczenie współrzędnych stref opierają się na [referencyjnym parserze Viomi](https://github.com/PiotrMachowski/Python-package-vacuum-map-parser-viomi).

