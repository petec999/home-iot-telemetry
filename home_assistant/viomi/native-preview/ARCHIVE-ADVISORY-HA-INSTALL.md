# Viomi — odczytowe rozpoznanie archiwum w karcie HA

## Co jest potwierdzone

07.12.2026 zatwierdzony jednorazowy odczyt `observe_floor_identity.py` zwrócił `archive_content_candidate=parter` na podstawie dwóch zgodnych odczytów SSH oraz dwóch niezależnych, bezkonfliktowych kopii archiwalnych. Stałe sekcje schematu, map ID i katalog zgadzały się z parterem; bieżąca siatka `finished` nadal różniła się od schematu w 9 965 komórkach, a para `unfinished_*` była obecna. **Wynik nie upoważnia do sprzątania pokoi, restore, resetowania ani zmiany piętra**.

## Co utworzono już w prawdziwym HA

W MQTT Home Assistant zarejestrowano **jeden nowy komponent czujnika diagnostycznego** przez oficjalne MQTT Discovery:

- Identyfikator encji: `sensor.viomi_archiwalny_kandydat_mapy`.
- Unique ID: `viomi_v8_archive_candidate_readonly_v1`.
- Retained **wyłącznie konfiguracja**: `homeassistant/sensor/viomi_v8_archival_observation_v1/config`.
- Temat wiadomości stanu: `home-iot-telemetry/viomi/v8/archive_advisory/v1/state` (wartość tekstowa `obserwacja`).
- Temat JSON atrybutów: `home-iot-telemetry/viomi/v8/archive_advisory/v1/attributes`.
- Wiadomości stanu i atrybutów **bez retain**, `expire_after=180` s. Po czasie sensor przechodzi w `unavailable`. Bez `command_topic`. Nie zmieniano `input_text.viomi_floor_status`.
- **Początkowy stan jest `unavailable`**, bo nie publikowano fikcyjnego „świeżego” raportu. Wcześniejszy zweryfikowany parter nie był kopiowany ze zmienionym timestampem.

Wycofanie **samej rejestracji czujnika**: w HA wyślij przez `mqtt.publish` pusty payload (`""`) z `retain=true` na `homeassistant/sensor/viomi_v8_archival_observation_v1/config`. To usuwa wyłącznie ten nowo dodany sensor. Nie uruchamiać tego automatycznie, jeśli w przyszłości dojdą inne zależności.

## Co jest w kodzie i jak działa

- `mqtt_floor_advisory.py` przyjmuje wyłącznie znormalizowane pola wyniku, 2 zweryfikowane i rozłączne archiwa, jasne odmowy uprawnień, poprawne liczniki SLAM i czas nie starszy niż 180 sekund. Wszystko inne odrzuca. **Nie przekazuje** danych geometrii, nazw, kluczy SSH, ID ani prywatnych hashy.
- `publish_archival_floor.py` wykonuje **jednorazowy** uprzednio zatwierdzony odczyt `observe_floor_identity.main()`, a dopiero po sukcesie wysyła do serwisu `mqtt.publish` dwie wiadomości: najpierw allowlisted JSON atrybutów, później neutralny stan `obserwacja`. MQTT jest wewnątrz domowego HA, nie jest publicznym endpointem. Bez automatycznego harmonogramu.
- `archival-floor-advisory-ui.js` odrzuca niekompletne, nieświeże i sprzeczne wyniki; `patch_archival_advisory_card.py` dołącza ten kod jako osobną, **nieinteraktywną** sekcję do dokładnie rozpoznanej wersji V2 karty. Jego archiwalny status jest tylko tekstem. Wszystkie istniejące funkcje pokojów, ścian i kontroli map pozostają w pierwotnej implementacji.
- `install_archival_advisory_ui.py` **wymaga** znanego SHA-256 źródłowej karty V2, dokładnie jednego modułu Lovelace i zarejestrowanej encji MQTT. Tworzy prywatny backup karty i starego URL zasobu, zapisuje atomowo nową kartę, zmienia tylko jeden URL zasobu, weryfikuje. Po błędzie próbuje automatycznie przywrócić poprzednie bajty i URL.
- `rollback_archival_advisory_ui.py` osobno przywraca ostatni zweryfikowany backup tylko jeśli aktualny plik i URL nadal odpowiadają konkretnemu installowi. **Nie** nadpisuje obcych zmian, nie modyfikuje MQTT, robota, Floor Control ani map.

## Warunki wdrożenia

Nowe skrypty wykonawcze działają z uprawnieniami terminala HA i są chronione przez Maintenance Bridge v4. **Przygotowanie planu niczego nie wykonuje.** Instalacja karty i publikacja pierwszego świeżego odczytu są dwoma **odrębnymi** planami z pełnymi commitami i SHA-256; każdy potrzebuje osobnej, świadomej zgody użytkownika na konkretny ID i digest. Po uzyskaniu obu zgód wykonać **najpierw instalację**; tylko jeśli przejdzie i nowa karta zostanie potwierdzona, **następnie publikację**. Jeśli publikacja odmówi, pozostawić sensor `unavailable`, nie uznawać poprzedniego wyniku za świeży.

Brak automatycznego pollingu oznacza, że wyniki wygasają po 180 sekundach. Ewentualny cykliczny odczyt wymaga osobnego, jawnego projektu, limitów częstotliwości i zgody. Nie instaluje się takiego odczytu przypadkiem wraz z kartą.

## Testy

Workflow Viomi uruchamia offline testy Python modułu MQTT, odmów publikacji, instalatora, automatycznego rollbacku i narzędzia ręcznego rollbacku, testy JS formatowania oraz symulację renderowania panelu w nieprawdziwym DOM. `node --check` weryfikuje połączony formatter i sufiks karty. Zielone CI nie jest dowodem instalacji w prawdziwym HA. Przy rzeczywistym wdrożeniu sprawdzić encję, zasób Lovelace i wizualny tekst panelu; żaden test nie może włączyć sprzątania.

Pliki statusu MQTT zawierają tylko informację diagnostyczną. Nie publikować prywatnych danych map ani w repozytorium, ani w MQTT.
