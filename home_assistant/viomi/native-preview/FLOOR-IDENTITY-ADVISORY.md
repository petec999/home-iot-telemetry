# Viomi 0017 — kandydat na kondygnację to nie zgoda na nawigację

## Problem

Po pełnym sprzątaniu na parterze zaobserwowano dwie spójne próbki SSH z niezmiennym ID parteru, ale siatka `finished` różniła się od zachowanej kopii w 9 965 komórkach, a `unfinished` w 17 920. Bieżący plik schematu `scheme_data.info*` miał **niezmienioną siatkę i ustawienia MRPT, obszary, ściany, drzwi oraz pozostałe listy pozycji**, a w całym zrekonstruowanym schemacie zmieniła się tylko sekcja `two_poses`. Jednocześnie katalog map pozostał identyczny.

Dotychczasowe porównanie `floor-bridge-control.py` stosowało identyczność **wszystkich bajtów ukończonej siatki** zarówno jako warunek rozpoznania poprzedniej kopii, jak i ochronę przy przełączaniu/odtwarzaniu map. Taki warunek jest odpowiednio konserwatywny dla **zapisu i nawigacji**, ale nie rozróżnia obserwacji `wygląda na tę samą archiwalną mapę` od `jest bezpieczna do wykonania komend`.

## Nowy, wyłącznie obserwacyjny moduł

[`observe_floor_identity.py`](observe_floor_identity.py) rozdziela oba pojęcia. Nie modyfikuje produkcyjnego Floor Control ani encji HA. Bieżący zrzut musi przejść:

- Dwa spójne, autoryzowane odczyty SSH, **wymuszenie świeżego odczytu encji HA przez zweryfikowany `floor-bridge-control.py`** i kontrolę `docked` przed oraz po pobraniu (dodatkowo własna kontrola oryginalnego kolektora), brak `pending.json`, znany układ plików, żadnych dodatkowych plików i najwyżej kompletną parę `unfinished_*`. Odświeżenie encji jest odczytem stanu, nie komendą sprzątania ani modyfikacją map.
- Zgodność faktycznych bajtów siatki `carto_slam.data` z SHA-256 zadeklarowanym przez dekoder, akceptowalny wynik analizy i identyczny układ metryczny bieżącego `scheme` oraz `finished`.
- Dwie oddzielnie zweryfikowane, zapisane i opisane przez właściciela kopie `parter.zip` i `pietro.zip`. Muszą mieć **różne identyfikatory oraz odrębne odciski schematowej siatki**.
- Dla wskazanego kandydata: ten sam **identyfikator mapy**, identyczne **bajty katalogu map**, identyczne komórki schematu oraz pozytywny wynik pełnego parsera `CSchemeData v1` dla wszystkich sekcji **poza dwiema pozycjami**. Zmiana `two_poses` jest jedynie raportowana, nie zabroniona.
- Brak fałszywego dopasowania drugiej zapisanej kondygnacji.

Dzięki temu bieżące `finished` może ewoluować bez automatycznej zmiany archiwalnej **kandydatury**. Jednocześnie niezidentyfikowany plik, inny katalog, zmiana schematowej siatki, obszarów, ścian lub drzwi, konflikt dwóch kopii albo błąd parsowania **kończy się odmową**. Nieznane pola i niepełny schemat nie są „naprawiane” przez zgadywanie.

## Przykładowe wyjście — tylko schemat, bez danych domu

```json
{
  "type": "ARCHIVE_OBSERVATION_ONLY",
  "archive_content_candidate": "parter",
  "live_checkpoint": {
    "scheme_vs_finished_same_cells": false,
    "scheme_vs_finished_changed_cells": 9965,
    "checkpoint_qualified_for_navigation": false
  },
  "physical_floor_confirmed": false,
  "active_floor_confirmation": false,
  "navigation_authorized": false,
  "restore_authorized": false,
  "room_cleaning_authorized": false
}
```

Ten **przykład** bazuje na poprzednich obserwacjach i nie oznacza, że nowy skrypt został uruchomiony na HA. Obserwacja zawartości archiwalnej nie jest fizycznym potwierdzeniem kondygnacji. Nawet przy równych wszystkich siatkach `navigation_authorized=false`. Raport nie zawiera surowych danych, współrzędnych, nazw pokoi, pełnych SHA ani identyfikatorów map.

## Dlaczego nie zmieniamy od razu walidatora

Warunki przełączania pięter, przywracania backupu, sprzątania pokoi i wysyłania stref nadal zależą od **niezależnej, ścisłej walidacji Floor Control**. Można pokazać użytkownikowi informację „*Parter — kandydat z archiwum, mapa wymaga przeglądu*”, ale nie wolno na tej podstawie ustawić `active_floor`, czyścić `review=1`, usuwać plików `unfinished_*`, przenosić pozycji robota na mapie ani wysyłać komend.

## Status wykonania

Moduł i testy syntetyczne zostały utworzone na gałęzi PR #2. Zielony CI oznacza poprawność sztucznych przypadków, nie potwierdzenie prawdziwego odczytu. Do weryfikacji na HA potrzebny jest **oddzielny, konkretnie zatwierdzony** plan Maintenance Bridge v4, ze sprawdzonymi SHA-256 wszystkich zależności. Nie udziela się uprawnień do komend urządzenia ani zapisu map.
