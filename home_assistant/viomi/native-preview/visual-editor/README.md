# Viomi V8 — wizualny edytor kopii map (MVP)

**Stan: kod i testy w gałęzi PR #2. Nie jest jeszcze zainstalowany w domowym Home Assistant.**
Ten edytor jest nową, **osobną** kartą Lovelace; nie zastępuje działającego
`viomi-room-map.js`, jego V4 ani Floor Control.

## Co już można robić

- Otwierać archiwalne, podpisane prywatne PNG parteru i piętra z uwierzytelnionych Mediów HA.
- Rysować własne wielokątne *obszary wizualne* przez klikanie kolejnych punktów
  (minimum trzy), a następnie „Zamknij obrys”.
- Nadawać i zmieniać polskie nazwy swoich obrysów, wybierać obrys,
  przeciągać wierzchołki i usuwać go.
- Dzielić **jeden wypukły** obrys prostą wyznaczoną dwoma kliknięciami. Edytor
  odmawia podziału wklęsłych wielokątów albo linii, która nie dzieli obszaru.
  Po podziale powstają dwie niezależne nazwy z sufiksami A/B.
- Łączyć dwa obrysy logicznie w jeden podpisany rekord z kilkoma częściami;
  nie wykonuje to geometrycznej unii masek i nie tworzy nowej mapy nawigacyjnej.
- Umieścić własne wizualne nazwy K10/U1 w wybranym punkcie obrazu. Nie są
  to zweryfikowane, nowe pokoje sprzątania. Wbudowane napisy w PNG pozostają.
- Cofnąć/ponowić zmiany, wybrać wysokość edytowanej części obrazu (oddzielić
  mapę od tekstowej legendy), zapisać ustawienia lokalnie w przeglądarce,
  wyeksportować prywatny JSON i zaimportować go na tym samym lub innym urządzeniu.

## Odporność na podmianę i prywatność

Przed pokazaniem obszarów karta sprawdza istniejący prywatny indeks
`saved-map-gallery-v1.json` i **rzeczywisty SHA-256 dwóch prywatnych PNG**.
Karta wymaga `snapshot_only=true`, `navigation_actions_allowed=false`
i `robot_current_floor_verified=false`. Osobne dokumenty edycji są związane
z pełnym `floor / map_id / grid_sha256`; zmiana któregokolwiek elementu
blokuje import poprzednich poprawek. Nie przenosimy geometrii automatycznie
na nową wersję mapy. Brak identyfikacji skutkuje odmową, nie wyborem „najbliższej” mapy.

Pliki źródłowe JS w `/config/www` są publicznie dostępne dla osób
mających dostęp sieciowy do HA — zatem **nie zawierają** map, rzeczywistych nazw,
adresów, tokenów ani prywatnych współrzędnych. Mapy są pobierane wyłącznie
z `/media/local/viomi-native-preview/` przez uwierzytelniony
`media_source/resolve_media` i tylko dla trzech dozwolonych nazw.
Prywatny JSON i dane zapisane w `localStorage` istnieją na komputerze/przeglądarce
użytkownika, **nie w istniejącym rejestrze HA**. Eksportu nie publikować
w repozytorium i nie udostępniać osobom trzecim. Dostęp innych skryptów
z tej samej przeglądarkowej domeny HA do `localStorage` pozostaje możliwy.

Edytor **nie** wysyła `vacuum.*`, `set_map`, MQTT, `shell_command`
ani żadnych zapisów do Floor Control. Same obrysy i nazwy nie nadają
uprawnień do sprzątania pokojów lub zmiany wirtualnych ścian. Nie modyfikuje
`parter.zip`, `pietro.zip`, schematu SLAM ani oryginalnego registry nazw.
W szczególności nie rozwiązuje jeszcze problemu niepotwierdzonej mapy aktywnej.

## Weryfikacja offline

Z katalogu głównego repo:

```bash
node --check home_assistant/viomi/native-preview/visual-editor/visual_editor_engine.js
node --check home_assistant/viomi/native-preview/visual-editor/visual_editor_ui.js
node --check home_assistant/viomi/native-preview/visual-editor/viomi_visual_editor.js
node home_assistant/viomi/native-preview/visual-editor/test_visual_editor.cjs
```

Testy sprawdzają przecięcia i limity geometrii, zmianę nazw,
wypukły podział zachowujący pole, odmowę dla wklęsłych obrysów,
logiczne łączenie, błędne importy, tożsamość dwóch pięter, odmowę
przy obcym SHA obrazu i zewnętrznych adresach, a także całkowity
brak komend sterujących urządzeniem.

## Przygotowanie karty Home Assistant

Po zatwierdzeniu osobnego planu instalacyjnego:
1. Zapisz **dokładnie przetestowany** `viomi_visual_editor.js` jako
   `/config/www/viomi/viomi-visual-editor.js`. Nie zastępuj
   `/config/www/viomi/viomi-room-map.js`.
2. W HA: **Ustawienia → Pulpity → … → Zasoby** dodaj moduł JavaScript
   pod `/local/viomi/viomi-visual-editor.js?v=visual-editor-<16-znaków-SHA>`.
   Zasób ma być nowy, nie zmieniaj starego zasobu Viomi.
3. W edycji pulpitu utwórz nowy widok, najlepiej `Panel`, z jedną kartą
   o konfiguracji:

   ```yaml
   type: custom:viomi-visual-editor
   ```

4. Przeładuj stronę (Ctrl+F5), otwórz obie prywatne mapy i dopiero wtedy
   rysuj obrysy. W pierwszej wersji zapis lokalny wymaga przycisku
   „Zapisz w tej przeglądarce”, a eksport/import służy do przenoszenia edycji.

**Nie deklarować „wdrożone” na podstawie zielonego CI ani przygotowanego
planu mostka.** Weryfikacja rzeczywistej karty w przeglądarce HA jest osobnym
warunkiem odbioru.

## Granice MVP i następne kroki

Dziś edycje są **wizualnymi adnotacjami** na archiwalnym PNG, a nie
zmianą wyjściowych masek obszarów K/U algorytmu MRPT. W szczególności:
istniejące 11 nazw zatwierdzonych wcześniej przez użytkownika pozostaje
w prywatnym rejestrze `native-area-names-v1.json`; nowy lokalny overlay
nie nadpisuje ich i nie zmienia legendy obrazka. Kolejna wersja może
udostępnić **prywatny** backend HA ze stanem i synchronizacją tych nazw
(po kontroli istniejących ID/hash, rozwiązywaniu konfliktów i oddzielnej
zgodzie na zapis). Dopiero wtedy możliwa jest pełna edycja pierwotnych
K/U przez GUI bez ręcznej obsługi terminala.

Żadnej automatycznej migracji tych adnotacji do nawigacji robota.
