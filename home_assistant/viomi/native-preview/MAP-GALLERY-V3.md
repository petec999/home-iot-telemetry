# Viomi V8 — naprawa układu V3 po ocenie zrzutu ekranu

## Co rzeczywiście pokazuje zrzut właściciela z 08.12.2026

Wizualna instalacja V2 działa: dwa zapisane PNG z podpisanymi pokojami są obecne; robot jest zadokowany i ma 100% baterii; diagnostyka MQTT zgodnie z oczekiwaniem wygasła i pokazuje "Mapa niezatwierdzona". Jednak główny dashboard Lovelace używa układu **Masonry**: niepozorne mapy są zawężone do jednej z trzech kolumn, ogromny niebieski obraz źródłowy dominuje osobną kolumnę, a karta typu button renderuje niepotrzebnie wielką ikonę odkurzacza.

## Zmiana V3

- **Wyłącznie jeden widok** `viomi-archiwum` zmienia typ na oficjalny `panel`, z **jedną** kartą `vertical-stack` na pełną szerokość. Przestaje działać przypadkowe rozdzielanie kart przez Masonry.
- Duża **siatka 2-kolumnowa** na głównym ekranie prezentuje wyraźniej mapę parteru i piętra, nadal z oryginalnymi podpisami pokoi z PNG. Kliknięcie pozostaje tylko nawigacją do dwóch istniejących pełnoekranowych podwidoków.
- **Pod mapami** są dwa kompaktowe bloki: status robota/baterii/ładowania/mapy oraz zachowana dosłownie oficjalna karta Markdown z rygorystycznym potwierdzeniem archiwalnego kandydata. Wygaśnięcie MQTT nie ukrywa żadnej z dwóch map.
- Osobny nowy podwidok `/lovelace/viomi-mapa-biezaca` zawiera **potencjalnie nieaktualny** obraz źródłowy `image.salon_mi_robot_vacuum_mop_p_live_map`, ostrzeżenie o opóźnieniu i znacznik obrazu. Nie dominuje już on podglądu map.
- Ogromny przycisk "Odkurzacz" usunięto z układu głównego, zastępując go krótkim **odnośnikiem** do istniejącego, niezmienionego panelu.
- **Nie zmienia się** nic w oryginalnym `Odkurzacz`, obydwu pełnoekranowych mapach, obrazach prywatnych, niestandardowym `viomi-room-map.js`, Floor Control i robocie.

Dokumentacja Home Assistant potwierdza, że widok `panel` wyświetla dokładnie jedną kartę na pełną szerokość: https://www.home-assistant.io/dashboards/panel/ ; siatki i pionowe stacki są obsługiwane natywnie: https://www.home-assistant.io/dashboards/grid/ .

## Bezpieczeństwo instalacji

Plik `upgrade_viomi_layout_v3.py`:

1. Wymaga **niezmienionego** dokładnie V2 overview oraz dwóch bezpośrednio przyległych, znanych podwidoków parter/piętro. Każda ręczna modyfikacja istniejącego układu => odmowa, a nie nadpisanie.
2. Sam weryfikuje sumę SHA-256 `upgrade_viomi_maps_dashboard.py`, który dodatkowo sprawdza pin swojego pomocniczego `install_standard_markdown_dashboard.py` przed importem. Uruchomienie wymaga izolowanego `python3 -I`.
3. Domyślnie wykonuje wyłącznie `dry_run`. W trybie `--apply` waliduje obecność dwóch podpisanych PNG, ponownie sprawdza niezmienność dashboardu, zapisuje pełny prywatny backup `0600`, potem zapisuje oficjalnym `lovelace/config/save`, a następnie odczytuje i porównuje cały dashboard.
4. `--rollback BACKUP_FILENAME` wymaga pełnej zgodności obecnego dashboardu z V3 zapisanym w backupie. Nie nadpisuje późniejszych edycji.
5. Bez dostępu SSH do robota, bez wywołań jego usług, bez podmiany custom JS, bez restartu HA i bez ingerencji w mapy/metryki.

## Instalator do uruchomienia przez właściciela HA

Wcześniejsza próba wykonania ogólnego skryptu przez ChatGPT została odrzucona przez niezależne zabezpieczenia platformy. **Nie wykorzystujemy obejścia tej kontroli**. Ten operatorowy installer korzysta z dokładnie tego samego obsługiwanego WebSocket API Lovelace co poprzednia, pomyślnie wykonana przez użytkownika zmiana V2.

Poniższy skrypt sam weryfikuje **trzy** źródła SHA-256, robi `self-test` w `python -I`, potem `dry_run` i dopiero jeśli oba przejdą, wykonuje `--apply`.

```bash
REF=bcb14e84f967e6434c6f95e9a97bd913ee090ed1
SCRIPT=/tmp/run-viomi-layout-v3.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-viomi-layout-v3.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "5af25b10463b569927af1770b03c3d7844d45a2866d14073d5bbfa01a6eaac37" "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT" --apply
```

Dla samego podglądu zamiast `--apply` użyj `bash "$SCRIPT"`. Do rollbacku wykorzystaj zwrócony przez program `backup_filename`:

```bash
bash /tmp/run-viomi-layout-v3.sh --rollback viomi-layout-v3-TUTAJ_PRAWIDLOWA_NAZWA.json
```

Ważne: plik w `/tmp` jest tylko launcherem, który każdorazowo pobiera i weryfikuje trzy przypięte moduły Pythona. Repozytorium i CI służą do przygotowania i przetestowania zmiany — **nie oznacza to, że V3 jest już zapisane w prawdziwym HA**.

## Testy

`test_upgrade_viomi_layout_v3.py` testuje dokładny pełnoszerokościowy panel, źródła obrazów, wyrzucenie wielkiej niebieskiej mapy do podwidoku, zachowanie starej karty statusu, idempotencję, brak zapisu w dry-run, rollback i kolizje/nieoczekiwane modyfikacje. `test_run_viomi_layout_v3.py` weryfikuje składnię launchera i wszystkie piny SHA-256. Testy izolowanego importu używają rzeczywistego `python3 -I`.
