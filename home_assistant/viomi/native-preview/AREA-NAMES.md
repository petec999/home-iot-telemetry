# Prywatne nazwy obszarów na mapach natywnych Viomi

Moduł `manual_area_names.py` przechowuje tylko **dobrowolnie nadawane przez użytkownika nazwy** obszarów `K...` i `U...`. Nazwy nie są mapami, maskami nawigacyjnymi ani komendami sprzątania. Weryfikuje zestaw etykiet na podstawie aktualnie zapisanej w HA natywnej kopii odpowiedniej kondygnacji, nie na podstawie domysłów lub obrazów chmurowych.

## Właściwości bezpieczeństwa

- Nazwy są zapisywane lokalnie, w pliku `/config/viomi-map-manager/native-area-names-v1.json` (uprawnienia 0600), osobno od archiwów `parter.zip` i `pietro.zip`.
- Każdy zestaw jest kluczowany przez `kondygnacja / ID mapy / pełny SHA-256 siatki`, więc to samo `K10` na piętrze i na parterze ma **inne** metadane. Zmiana siatki nie dziedziczy nazwy.
- Identyfikator `U1` jest tylko nazwą tymczasowej spójnej grupy komórek w konkretnej wersji diagnostyki; zmiana algorytmu lub siatki wymaga ponownego potwierdzenia.
- Odrzucane są nieznane identyfikatory K/U, niebezpieczne ciągi znaków, błędna struktura JSON, duplikaty kluczy i linki symboliczne do rejestru; zapis jest atomowy i chroniony blokadą.
- Nie ma dostępu do interfejsu sterującego robotem, nie resetuje map i nie włącza zaznaczania stref.

## Użycie — tylko jeśli użytkownik poda rzeczywiste nazwy

Uruchamiaj w terminalu Advanced SSH & Web Terminal z **tego samego zatwierdzonego zestawu kodu** co `native_room_diagnostics.py`, `unassigned_regions.py` i `label_room_review.py`. Przykładowe nazwy poniżej są fikcyjne i nie przypisują automatycznie niczego w domu.

```sh
python3 /tmp/manual_area_names.py --floor both
python3 /tmp/manual_area_names.py --floor parter --label K10 --name 'Przykładowa nazwa'
python3 /tmp/manual_area_names.py --floor parter --label K10 --name 'Przykładowa nazwa' --apply
python3 /tmp/manual_area_names.py --floor parter --label K10 --clear --apply
```

Domyślnie działa jako dry-run, a `--apply` zapisuje wyłącznie nazwy w rejestrze. W GUI nie dodano jeszcze edytora. Nie uruchamiać poleceń zmieniających nazwy bez realnej identyfikacji przez użytkownika.

## Dalsze bramki

1. Przyporządkować rzeczywiste nazwy do zweryfikowanych lokalnie etykiet K/U obu kondygnacji. Prywatnych identyfikatorów i rozkładu domu nie umieszczać w repozytorium.
2. Potwierdzić, czy duże łączone obszary nie obejmują kilku fizycznych pomieszczeń. K/U są **jedynie obszarami diagnostycznymi**, nawet po nadaniu nazw.
3. Dopiero po weryfikacji przygotować opcjonalny prywatny edytor nazw w HA i później oddzielną kwalifikację nawigacji. Same nazwy nie autoryzują sprzątania pokojów.
