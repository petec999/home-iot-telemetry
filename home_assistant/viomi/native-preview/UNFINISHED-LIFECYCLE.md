# Viomi V8 3.5.3_0017 — pliki `unfinished_*` po krótkim sprzątaniu

## Co rzeczywiście zaobserwowano

Po krótkim przejeździe i powrocie na stację odczyt SSH wykonany dwukrotnie pokazał `unfinished_carto_slam.data` oraz `unfinished_data.info`, ale nie miał `carto_slam.data` ani `resume_data.info`. Niezależnie zachowana, natywna kopia parteru zawiera oba pliki ukończonej mapy i pozostaje poprawna. Siatki MRPT mają zgodne wymiary, skalę i układ współrzędnych (800 × 800 komórek, 0,05 m na komórkę), ale różnią się w 17 920 z 640 000 komórek (2,8%). Zawartość schematu się zmieniła, natomiast bajty katalogu map są takie same. **Nie dowodzi to ani uszkodzenia mapy, ani bezpiecznego zakończenia jej zapisu.**

## Co wiemy o firmware

Offline analiza binariów stock 0017 wskazuje odrębne ścieżki `loadFinishedSlamData`, `saveFinishedSlamData` i ścieżkę pliku `unfinished_carto_slam.data`. Nie zademonstrowano jednak wszystkich przejść między tymi stanami po krótkim zatrzymaniu, pauzie czy dokowaniu. Dokumentacja wykonywania kopii na spokrewnionej platformie dopuszcza obecność obu zestawów plików równocześnie, więc **samo istnienie `unfinished_*` nie oznacza awarii**. W tej instalacji istotny jest brak kompletnej pary plików.

## Nowa, wyłącznie offline diagnostyka

`diagnose_unfinished.py` odczytuje **tylko archiwa ZIP już zapisane w prywatnym HA** i porównuje nowy zrzut diagnostyczny ze sprawdzoną kopią kondygnacji. Nie łączy się z robotem, nie restartuje usług, nie wysyła poleceń, nie zapisuje mapy.

Rozróżnia stany:

- `unfinished_only`: niedokończona para obecna, kompletna para nieobecna;
- `finished_files_present`: kompletna para obecna;
- `finished_and_unfinished_files`: obie wersje obecne;
- `partial_or_mixed_files`: niepełny, inny układ plików.

Sprawdza podpis archiwum, dwa zgodne odczyty, dozwolone nazwy plików, rozmiary ZIP, dostępne SHA-256 manifestu, wymiary i metrykę MRPT, zgodność katalogu i schematu oraz różnice komórek siatki. Każdy wynik ma `can_confirm_current_map=false`, `can_trigger_floor_restore=false` i `can_start_cleaning=false`, nawet jeśli siatki są identyczne. To raport badawczy, **nie zastępstwo obecnego Floor Control**.

## Bramka bezpieczeństwa

Nie używać `set_resetmap`, `set_newmap`, rebootu ani przywracania ZIP tylko po to, aby rozświetlić przycisk potwierdzania. Weryfikacja rzeczywistej aktualnie używanej mapy wymaga niezależnie zatwierdzonego bieżącego odczytu kompletnych plików. Archiwalna galeria z polskimi nazwami jest od tej walidacji oddzielona.

Nie publikować surowych archiwów, geometrii domu, współrzędnych ani prywatnych nazw na GitHubie.