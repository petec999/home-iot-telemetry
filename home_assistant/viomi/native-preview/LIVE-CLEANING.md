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


## Korekta V2 — nadmiarowe przekątne i ładowarka parteru

Po pierwszym wdrożeniu użytkownik zaobserwował nienaturalne niebieskie zygzaki, mimo prawidłowych aktualizacji mapy. Przyczyną w dodatkowym śladzie HA jest błędne łączenie **niejednoczesnych próbek dwóch niezależnych sensorów X i Y** (pierwotny algorytm dopuszczał różnicę do 30 sekund) oraz zbyt liberalne łączenie odległych punktów.

`patch_live_tracking_v2.py` zastępuje **dokładnie zweryfikowaną** zainstalowaną wersję V1 nową, nie nadpisując natywnych blokad karty. Zmiany:

- Dodatkowy ślad HA jest **domyślnie ukryty**. Główny obraz mapy nadal może zawierać ślad narysowany przez oryginalny renderer mapy. Przycisk **Pokaż dodatkowy ślad HA** pozwala je porównać. Wyłączenie naszego śladu nie usuwa śladu w obrazie źródłowym.
- Historia X/Y jest łączona **1:1**, wyłącznie gdy czas próbek różni się maksymalnie o **2,5 s**. Starych danych jednego czujnika nie wolno bezterminowo przenosić do nowszych danych drugiego.
- Przy odstępie dłuższym niż **25 s**, prędkości większej niż 0,60 m/s + 0,30 m tolerancji lub skoku dłuższym niż **3,5 m** ślad jest **przerwany**, a nie rysowany jako przekątna przez pomieszczenia. Nie oznacza to, że każdy zaakceptowany odcinek jest rzeczywistą trasą koło przeszkód — między próbkami może pozostać niedokładność.
- Osobny znacznik **„Ładowarka · parter”** można ustawić, klikając przycisk **Zaznacz ładowarkę (kliknij mapę)**, a następnie dokładne położenie stacji na aktualnym obrazie; po zadokowaniu można też użyć przycisku **Stacja z pozycji robota po dokowaniu**, o ile robot potwierdza `docked`, ładowanie i świeżą pozycję. W obu wariantach nie są wysyłane komendy do urządzenia.
- Znacznik jest **lokalny dla tej przeglądarki** (`localStorage`) i powiązany z kalibracją oraz geometrią pomieszczeń bieżącego obrazu. Jeżeli HA jednoznacznie rozpozna piętro, nie jest rysowany jako ładowarka parteru. Dla niezidentyfikowanego piętra konieczne jest potwierdzenie fizycznego parteru przez użytkownika. Nie jest to jeszcze zapis globalny w HA ani modyfikacja prywatnego PNG parteru.

`install_live_tracking_v2.py` sprawdza **dokładny SHA-256** aktualnego JS V1 (`9015f36b09b952469ba81edaf863a35844e425235872897a1145d8644ab9896c`), zapisuje jego kopię i wersję zasobu, a następnie atomowo wymienia tylko frontend oraz zmienia jeden adres modułu Lovelace na `?v=live-track-v2-...`. Nie resetuje HA, nie dotyka plików map ani nie steruje robotem. Wymaga jednorazowego zatwierdzenia konkretnego planu w Maintenance Bridge v4.

Weryfikacja: Python syntetyczny test bezpieczeństwa źródła i rollbacku instalatora oraz **rzeczywisty kod V2 w Node** z błędnymi próbkami X/Y, skokiem położenia, przerwą czasową i przeliczeniem współrzędnych ładowarki. Po wdrożeniu należy wzrokowo porównać overlay ze znanym położeniem robota; testy offline nie potwierdzają fizycznej dokładności.

## Korekta V3 — „robot na mapie gdzie indziej niż ładowarka”

Po pełnym cyklu robot rzeczywiście zadokował. Stan HA ok. 16:02 CET: `vacuum.viomi_v8_local=docked`, ładowanie włączone, współrzędne `position_x` i `position_y` **niedostępne (`null`)**. Użytkownik oznaczył ładowarkę w panelu, ale ikona robota w źródłowym obrazie nadal była w innym miejscu.

To nie jest automatycznie błąd kalibracji ręcznego znacznika: **mapa PNG zawiera swoją własną, historyczną ikonę odkurzacza**. Podczas gdy `last_successful_update_timestamp` encji obrazu przesuwał się z każdym udanym odpytaniem (np. 16:02–16:04), **stan samego obrazu** pozostał na 15:40:57. Nie można z samego odświeżenia encji wnioskować, że raster, pozycja lub ikona też są aktualne.

`patch_live_tracking_v3.py` nie nadpisuje obrazu i nie wymyśla nowych współrzędnych. Dodaje do karty widoczne ostrzeżenie, gdy robot jest zadokowany lub raster pozostaje niezmienny ponad 2 minuty mimo nowszych udanych odczytów, oraz dopisuje do **oznaczenia ładowarki** „robot w bazie (HA)”, gdy HA potwierdza dokowanie/ładowanie. Symbol robota narysowany wewnątrz oryginalnego PNG może nadal pozostać w dawnym miejscu, ale zostaje jednoznacznie oznaczony jako **niepotwierdzona, dawna pozycja**. Wymaga ręcznie wskazanej ładowarki i nie potwierdza jej geometrii automatycznie.

`install_live_tracking_v3.py` wymaga dokładnego SHA-256 zainstalowanej karty V2, robi prywatny backup pliku JS i zasobu, a następnie aktualizuje tylko frontend i jeden URL modułu Lovelace z nowym `?v=live-track-v3-...`. Bez resetowania map, restartów i poleceń do odkurzacza. Wykonanie wymaga oddzielnej zgody na konkretny plan w Maintenance Bridge v4.

Testy offline obejmują porównanie **rzeczywiście zaobserwowanych** znaczników czasu 15:40:57 (obraz) i 16:02:27 (udany polling), przypadek świeżego obrazu, brak znaczników czasu, zabezpieczenia akcji i testy aktualizacji/rollbacku. Skuteczność prezentacji w prawdziwej przeglądarce wymaga jeszcze obejrzenia po wdrożeniu.
