# Viomi V8 — podgląd zapisanych pięter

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

**Przywracanie mapy do Viomi V8 pozostaje niepotwierdzone.** Obrazy przedstawiają stan z chwili eksportu. Wygenerowanie lub otwarcie podglądu nie wysyła poleceń do robota.

## Testy

Z katalogu głównego repozytorium:

```sh
python3 home_assistant/viomi/audit-map-sections.py --self-test
python3 -m unittest discover -s tests -p 'test_viomi_archive_preview.py' -v
```

Testy generują archiwa w katalogu tymczasowym. Orientacja siatki, kody komórek oraz przeliczenie współrzędnych stref opierają się na [referencyjnym parserze Viomi](https://github.com/PiotrMachowski/Python-package-vacuum-map-parser-viomi).
