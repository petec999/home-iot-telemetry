# Viomi V8 — „Sprzątanie na żywo” (wersja wyłącznie do odczytu)

Panel `VIOMI_LIVE_CLEANING_VIEW_V1` jest dodatkową sekcją **istniejącej** karty Home Assistant. Jego źródłami są `image.salon_mi_robot_vacuum_mop_p_live_map`, atrybuty `position_x`, `position_y`, `position_sampled_at` encji `vacuum.viomi_v8_local` i historia dwóch czujników pozycji. Nie zmienia starej sekcji „Aktualnie używana mapa”, `proof()` ani blokad sterowania.

## Zakres podglądu

- Pobiera obraz z już istniejącego, aktualizowanego źródła obrazu HA. Nie pobiera map z zewnętrznych usług przez przeglądarkę. Wymaga świeżej aktualizacji obrazu, w przeciwnym razie nie deklaruje aktualnej pozycji.
- Rysuje pomarańczową pozycję i niebieski ślad w **układzie obrazu z chmury**, wykorzystując trzy punkty `calibration_points` tej samej encji obrazu. Nie korzysta z kalibracji zapisanej mapy natywnej ani nie wydaje poleceń na podstawie współrzędnych.
- Odczytuje stan sprzątania, powierzchnię, czas i baterię z HA. Próbuje pobrać pozycje z rejestratora HA (maksymalnie do trzech godzin i aktualnej sesji) przez oficjalną operację WebSocket `history/history_during_period` z ograniczeniem dwóch encji. Przy braku danych zaczyna lokalny ślad od otwarcia panelu.
- Przybliża obraz do pomieszczeń rozpoznanych na bieżącym obrazie, dodaje przełącznik „Pełna mapa” i przycisk wyczyszczenia wyłącznie lokalnie zapamiętanego śladu. Nie zapisuje geometrii domu w repozytorium lub pamięci trwałej przeglądarki.
- Jeżeli mapę lub pozycję odczytano zbyt dawno, nie pokazuje aktualnego znacznika. Gdy brakuje kalibracji, odmawia rysowania śladu.

**Ograniczenia:** ślad z osobnych sensorów X/Y jest odtworzeniem przybliżonym, a nie odczytem fabrycznej ścieżki planowania. Mogą być przerwy w historii. Nie dowodzi to aktualnej natywnej mapy, zakończenia transakcji SLAM, poprawności granic pokoi ani możliwości sterowania strefami. Nie należy sugerować, że „włączono sprzątanie pokoi”.

## Instalacja i bezpieczeństwo

`patch_live_tracking_card.py` odmawia zmiany nieznanej wersji karty. `install_live_tracking.py` zachowuje prywatną kopię poprzedniej karty i starego URL zasobu Lovelace, sprawdza istniejący JS po SHA-256, atomowo dopisuje tylko panel i aktualizuje pojedynczy URL `/local/viomi/viomi-room-map.js?v=live-track-...`. W razie błędu próbuje wycofać dokładnie własną zmianę. Bez restartu HA i bez wysyłania żadnych komend do odkurzacza. Wykonanie wymaga **osobnej zgody na dokładny plan Maintenance Bridge v4**.

Testy offline: idempotencja, zgodność SHA i markerów bezpieczeństwa, brak metod sterowania, testy rollbacku starego zasobu i karty oraz `node --check` kodu JavaScript. **Testy automatyczne nie potwierdzają jeszcze wyglądu w przeglądarce ani kalibracji z rzeczywistym obrazem** — po wdrożeniu należy wzrokowo sprawdzić, czy pomarańczowy punkt odpowiada pozycji robota.

Wszystkie obrazy, archiwa map i współrzędne domu pozostają w prywatnym HA, nie w publicznym GitHub.
