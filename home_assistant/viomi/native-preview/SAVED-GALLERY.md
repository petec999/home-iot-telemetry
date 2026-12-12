# Galeria zapisanych kopii Viomi — odrębna od aktualnie używanej mapy

**Cel:** nawet kiedy firmware przechowuje tylko tymczasowe `unfinished_*` i nie przechodzi pełnej walidacji aktualnie używanej mapy, karta Home Assistant może nadal wyświetlać **dwie zapisane kopie** z zaakceptowanymi przez użytkownika nazwami. Nie oznacza to, że jedna z kopii znajduje się obecnie w robocie.

## Co się zmienia

- `saved_gallery_index.py` odczytuje prywatny rejestr nazw i manifest renderów, ponownie sprawdza **obie** archiwalne natywne mapy przez istniejący walidator i porównuje pełne SHA-256 siatek oraz SHA plików PNG. Publikuje w uwierzytelnionym Media HA osobne stabilne aliasy `saved-parter-named.png` i `saved-pietro-named.png` oraz prywatny indeks stanu.
- `patch_saved_gallery_card.py` dodaje do istniejącej karty wyłącznie osobną sekcję **Zapisane mapy z nazwami** z wyborem parteru/piętra i przyciskiem „Odśwież kopię”. Skrypt działa bez potwierdzenia aktualnej mapy. Przy każdym podglądzie wyraźnie ostrzega, że oglądany obraz jest **archiwalny** i nie potwierdza położenia urządzenia.
- Obrazy są otwierane przez `media_source/resolve_media` i pobierane z `fetchWithAuth`; adres musi wskazywać dokładnie lokalny plik w Media HA, bez obcego hosta, przekierowań i skryptów. Nazwy i geometria nie trafiają do `/config/www`, publicznego GitHub ani inline JS.
- `install_saved_gallery.py` sprawdza SHA istniejącej karty, robi kopię poprzednich bajtów, publikuje obrazy i atomowo dodaje frontend, zachowując możliwość powrotu do wcześniejszej wersji. Nie restartuje Home Assistant, mostka SSH ani robota.

## Bardzo ważny rozdział odpowiedzialności

**Galeria zapisanych kopii nie wpływa na warunek `proof()` aktualnie używanej mapy.** Nie wywołuje `vacuum.start`, nie przełącza pięter, nie modyfikuje natywnych ZIP-ów, nie dotyka ograniczeń `nativeCloudLocked` i nie omija blokad sprzątania pokoi. Widoczne zapisane pokoje K/U nadal są diagnostyczne, nie są wiarygodnymi celami nawigacyjnymi.

## Cykl mapy: zarejestrowany problem z referencyjnej jednostki

Po krótkich przejazdach i zatrzymaniu na stacji odczyt SSH zgłosił brak gotowych `carto_slam.data` oraz `resume_data.info`, za to obecność `unfinished_carto_slam.data` i `unfinished_data.info`. Wymiary siatki MRPT i układ współrzędnych zgadzają się z zapisaną mapą parteru, ale około **2,8% komórek** różni się. Natywny schemat mapy również uległ zmianie. Nie wolno z samego podobieństwa wnioskować, że można wykonać bezpieczną jazdę, ani wgrywać na ślepo starszych plików. Obecny mostek prawidłowo odmówił potwierdzenia aktywnej mapy.

## Walidacja i wdrożenie

Testy syntetyczne: dwie archiwalne mapy, różny SHA, niezgodne nazwy, brakujące lub zmienione PNG, odmowa symlinków, atomowy zapis, idempotencja instalacji, odrzucenie obcych wersji karty oraz sprawdzenie bezpieczeństwa kodu wyświetlającego zakładki (w tym składni JavaScript). Składnia frontendowego JavaScript jest sprawdzana przez Node.js w CI.

Wdrożenie przez mostek v4 wymaga przygotowania planu **przypiętego do pełnego commitu GitHub i SHA-256 plików**, osobnego potwierdzenia konkretnego wykonania oraz odczytu wyników. Zalecana forma: `kind=python`, `entry=install_saved_gallery.py` i dokładnie dwa moduły zależne `saved_gallery_index.py` i `patch_saved_gallery_card.py`, z pozostałymi zależnościami niezbędnymi do walidacji archiwów (`native_room_diagnostics.py`, `manual_area_names.py`, `private_named_hook.py`). Wszystkie pobierane źródła to publikowany, sprawdzony snapshot. Po udanym `returncode=0` użytkownik odświeża stronę HA (Ctrl+F5), ale nie potwierdza aktualnej mapy dopóki warunki `proof()` pozostają niespełnione.

**Aktualizacja po zmianie nazw/map:** obecny publisher uruchamia się na żądanie, po zapisaniu nowych nazw i ponownej walidacji archiwów. To nie jest jeszcze pełna usługa automatycznego nasłuchiwania zmian ani edytor nazw w GUI. Nie należy tak jej reklamować.
