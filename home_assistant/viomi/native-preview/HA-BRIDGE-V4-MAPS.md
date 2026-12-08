# Viomi — aktualizacja dashboardu zdalnie przez istniejący HA Maintenance Bridge v4

**Cel:** nie obciążać właściciela kopiowaniem poleceń `curl` i ręcznym uruchamianiem skryptów w Advanced SSH & Web Terminal przy każdej zmianie.

## Zweryfikowany stan

08.12.2026 w prawdziwym HA potwierdzono obecność zainstalowanego mostka `/config/ha_maintenance_bridge` z komponentami `approved_execution.py`, `operations.py`, `submit.py`, `runner.py` i `policy.py`. W ChatGPT działa już wbudowana akcja `shell_command.maintenance_bridge_manage`, z osobnymi etapami `prepare_exec`, `inspect_exec` oraz `run_exec`.

**Nie potrzebujemy nowego portu ani zmiany ogólnej listy poleceń diagnostycznych.** Obecna możliwość `prepare_exec` potrafi pobierać z GitHuba konkretne pliki Python, sprawdzać ich SHA-256 i utworzyć jeden niezmienny plan. **`prepare_exec` nie wykonuje skryptu**. Do `run_exec` wymagane jest osobne, jednoznaczne zatwierdzenie użytkownika tego konkretnego planu; nie utożsamiać ogólnej prośby „kontynuuj” z kodem autoryzacji.

Wcześniejsza instalacja wstrzykująca niestandardowy JS została zablokowana przez niezależne zabezpieczenia platformy — nie wolno obchodzić tej blokady zmianą nazwy polecenia lub osłabieniem mostka. Obecny plan jest materialnie inną operacją: jednorazową zmianą **wyłącznie standardowego dashboardu Lovelace**, a nie JS / kodu robota.

## Nowa, dedykowana operacja

[`execute_maps_gallery_ha_v4.py`](execute_maps_gallery_ha_v4.py) wykonuje dokładnie następujące czynności:

1. Weryfikuje zainstalowane lokalnie przez Bridge zależności `upgrade_viomi_maps_dashboard.py` oraz `install_standard_markdown_dashboard.py`: brak symlinków, jeden hardlink, ograniczony rozmiar i **dokładnie przypięty SHA-256 obu plików**. Zawsze uruchamia się przez `python3 -I`.
2. Korzysta wyłącznie z Home Assistant WebSocket `lovelace/config` / `lovelace/config/save`, wykonując dry-run i ponowną kontrolę dashboardu przed zapisem.
3. Aktualizuje tylko starą, dokładnie rozpoznaną zakładkę `viomi-archiwum` na wizualny podgląd map parter/piętro i dodaje dwa pełnoekranowe podwidoki.
4. Sprawdza lokalne, wcześniej zatwierdzone pliki PNG z nazwami pokoi, tworzy pełny prywatny backup dashboardu `0600` i potwierdza wynik przez odczyt HA. Zależny instalator dysponuje jawnie kontrolowanym rollbackiem dla wprowadzonego układu.
5. Przy nieznanej wersji dashboardu, niejednoznacznym widoku, zmianie konfiguracji przez kogoś innego, braku PNG lub zmianie SHA — **odmawia**. Nie restartuje HA, nie dotyka `viomi-room-map.js`, `floor-bridge.py`, natywnych map robota ani encji sterowania.

Kod i testy są w PR #2. Testy obejmują **realne uruchomienie `python3 -I ... --self-test`**, odmowę po naruszeniu SHA oraz zachowanie `dry_run → apply` i `already_installed`. Kontrole CI: **8/8 PASS** dla commitu `be24a3a22517be3de6419b561700e24426d110b2`.

## Status uruchomienia

Mostek zaakceptował `prepare_exec` dla dokładnie trzech plików, z włączonym dostępem do HA API; status **`prepared`**. Skrypt nie został jeszcze uruchomiony; nie było zmian dashboardu. Dane ID, digest i kod autoryzacji tego konkretnego planu przekazuje się wyłącznie w prywatnej rozmowie z właścicielem, nie w publicznym GitHubie.

Następny krok po zatwierdzeniu dokładnego planu: wykonać `run_exec` **raz**, sprawdzić `state` i `returncode`; po sukcesie zweryfikować nową zakładkę, oba podwidoki i obecność backupu. Jeżeli zabezpieczenia platformy odmówią wywołania, zatrzymać pracę — bez alternatywnej ścieżki wykonania.

**Mostek v4 pozostaje niezmieniony.** Dalszą rozbudowę mostka planować tylko dla brakujących, konkretnych operacji. Nie rozszerzać bez potrzeby ogólnych uprawnień root lub dowolnego wykonywania poleceń.
