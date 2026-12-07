# Viomi — jednorazowe dodanie oficjalnej karty Markdown z GitHuba

To jest **oddzielny instalator standardowego dashboardu Home Assistant**, a **nie** wcześniejszy odrzucony przez mechanizm bezpieczeństwa instalator własnego JS. Działa na prośbę użytkownika, w jego własnym **Advanced SSH & Web Terminal**. W rozmowie ChatGPT nie uruchamiano tego skryptu ani nie omijano ograniczeń narzędzi.

## Jedna komenda do uruchomienia

```bash
REF=9cadb4d4ffb69d013cdf4b292cd72077f76772c6
FILE=/tmp/install-viomi-markdown-dashboard.py
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/install_standard_markdown_dashboard.py" -o "$FILE" &&
echo "2abcb088a42b680fc8db8d83120d06c44ab694d32429f66060e5f9255eda7b9c  $FILE" | sha256sum -c - &&
python3 -I "$FILE" --apply
```

Skrypt działa wyłącznie po poprawnym sprawdzeniu SHA-256 pobranego kodu. Nie pobiera paczek `pip`, nie wymaga zewnętrznych bibliotek Pythona ani klucza SSH do robota. Token autoryzacji Home Assistant bierze z istniejącej zmiennej środowiskowej `SUPERVISOR_TOKEN` dodatku (alternatywnie `HA_TOKEN`); **nigdy nie wklejaj tokenu do komendy, czatu ani repo**.

Do bezpiecznego podglądu planowanej zmiany zamiast `--apply` użyj:

```bash
python3 -I /tmp/install-viomi-markdown-dashboard.py
```

## Co robi

- Odczytuje przez oficjalne HA WebSocket API dashboardy/widoki i wybiera **jednoznaczny** widok zawierający encję `vacuum.viomi_v8_local`.
- Do **tego samego dashboardu** dodaje **nową zakładkę** `Viomi — archiwum`, ścieżka `viomi-archiwum`, z natywną, nieinteraktywną kartą Markdown. Nie zastępuje istniejącej mapy, kart, zasobów JS ani widoków.
- Przed zapisaniem jeszcze raz pobiera konfigurację dashboardu i odmawia, gdy została zmieniona. Tworzy lokalną kopię poprzedniego pełnego układu z prawami `0600` w `/config/viomi-map-manager/markdown-dashboard-backups/`.
- Zapisuje tylko `lovelace/config/save`, odczytuje ponownie i sprawdza dokładny wynik. Ma własną ścieżkę weryfikowanego rollbacku.
- Przy dwóch pasujących dashboardach odmawia. Można wskazać jednoznacznie `--dashboard URL_PATH` (lub `--dashboard default`) oraz opcjonalnie `--view PATH_LUB_TYTUL`.
- Ponowne uruchomienie przy identycznej, już istniejącej zakładce kończy się `already_installed`, bez zapisywania dashboardu.
- Nie wykonuje połączeń SSH do odkurzacza, komend nawigacyjnych, restartów ani zmian `floor-bridge.py`.

## Wycofanie

Instalator wypisuje `backup_filename`, np. `viomi-markdown-...json`. Cofnięcie wymaga ponownego użycia już pobranego, zweryfikowanego skryptu:

```bash
python3 -I /tmp/install-viomi-markdown-dashboard.py --rollback NAZWA_BACKUPU.json
```

Rollback odmawia, jeżeli ktokolwiek od tamtej pory zmienił ten dashboard, aby nie nadpisać cudzej pracy. Lokalny backup pozostaje dostępny.

## Ograniczenia

Ta instalacja nie publikuje nowego odczytu ze sprzętu. MQTT sensor `sensor.viomi_archiwalny_kandydat_mapy` już istnieje, ale będzie wyświetlać `unavailable` dopóki nie przyjdzie osobny, **świeży** i zatwierdzony raport. Standardowa karta pokaże wtedy `Mapa niezatwierdzona` — to prawidłowy, bezpieczny stan, nie awaria.

W HA wcześniejszy wynik wskazywał archiwalnego kandydata `parter`; jednak nie może być pokazany jako bieżący po upływie 180 sekund. Ten instalator nie ustawia automatycznego pollingu ani nie przyznaje prawa do sprzątania pokoi. Aby publikować nowe wyniki, potrzebne jest odrębne wykonanie tylko odczytowego audytu; nie udawaj bieżącego pomiaru na podstawie starego archiwum.

**Ważne:** na dzień przygotowania polecenia kod instalatora i testy syntetyczne zostały zapisane w repo, ale bieżące GitHub Actions nie zwróciły jeszcze wyniku nowego commitu. Nie przedstawiać tego jako potwierdzonego wdrożenia w prawdziwym dashboardzie. Ostateczne potwierdzenie pochodzi z komunikatu `result=installed` i ręcznego sprawdzenia nowej zakładki w HA.
