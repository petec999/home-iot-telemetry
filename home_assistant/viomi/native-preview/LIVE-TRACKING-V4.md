# Viomi V8 — podgląd ruchu V4, prawdziwa świeżość i spójny ślad

## Dlaczego powstała V4

Krótki, jawnie autoryzowany test ruchu **08.12.2026** potwierdził, że lokalna integracja dostarcza prawdziwe `position_x`, `position_y`, `position_heading` i `position_sampled_at` w czasie `cleaning` i `returning`. Raster `image.salon_mi_robot_vacuum_mop_p_live_map` też był odświeżany podczas ruchu; po fizycznym `docked` współrzędne przeszły z powrotem na `null`. W trakcie powrotu atrybut `charging=on` pojawiał się nawet przed `docked`.

Poprzedni frontend podglądu (V2, zainstalowana karta SHA-256 `065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08`) oceniał świeżość mapy m.in. na podstawie `map.last_updated`. Wcześniejszy stan faktycznego rastra był jednak starszy o **ponad 14 godzin**, mimo świeżego `last_successful_update_timestamp` integracji. Sama aktualizacja encji HA **nie jest nowym rastrem**. Ponadto przez krótki czas po dokowaniu mogły pozostawać jeszcze uprzednie, odczytane w ruchu pozycje.

## Zakres poprawki V4

[`patch_live_tracking_v4.py`](patch_live_tracking_v4.py) kompiluje gotowy sufiks z ochroną V2 i wcześniej przygotowanym opisowym panelem V3, ale uzupełnia go o:

1. **Dwa niezależne potwierdzenia świeżości obrazu.** Porównuje `image.state` (znacznik rzeczywistego rastra), `last_successful_update_timestamp` (ostatnie udane odpytanie) i `last_updated` (znacznik HA). Nie pozwala uznać starego rastra za aktualny tylko dlatego, że zmienił się atrybut encji. Wymaga wieku rastra do 120 s, a ostatniego pollingu do 90 s.
2. **Warunki żywego znacznika.** Punkt X/Y można pokazać tylko dla `cleaning` albo `returning`, gdy próbka pozycji jest młodsza niż 45 s, raster jest kwalifikowany oraz czas próbki pozycji i rastra różni się najwyżej o 30 s. Po `docked` albo `idle` znak natychmiast znika.
3. **Uczciwy obraz historyczny.** Stary PNG z mapy nadal może być oglądany. W takim przypadku ukryty jest tylko *dodatkowy ślad* i bieżący punkt robota; pozostaje komunikat ostrzegający o rzeczywistej dacie rastra i czasie nowego pollingu.
4. **Przerwy trasy.** Są nadal zasady V2: pary sensorów X/Y w oknie ≤2,5 s; brak linii przy odstępie >25 s, przeskoku >3,5 m lub nierealnej prędkości. Dodatkowo odrzucenie punktu poza obrazem **przerywa** linię, zamiast pozwalać jej przeciąć nieznany obszar.
5. **Rozdzielenie kolejnych cykli.** Po przejściu z `docked` do `cleaning` lokalnie rozpoczyna nową serię. Zmiana samych granic pomieszczeń podczas SLAM nie resetuje trasy; zmiana *kalibracji* mapy już tak, bo oznacza potencjalnie inny układ współrzędnych.
6. **Bezpieczny znacznik stacji.** Przy `docked` nie wolno automatycznie przyjąć pozycji odczytanej **przed** przejściem do stanu `docked` jako dokładnej stacji ładowania. Przycisk „Stacja z pozycji robota po dokowaniu” wymaga udowodnionej świeżej próbki X/Y zarejestrowanej *po* zmianie stanu na `docked`. W aktualnym V8 po powrocie próbka jest zwykle `null`, więc opcja będzie prawidłowo niedostępna. Ręczne zaznaczenie ładowarki pozostaje lokalne dla przeglądarki.

**Ograniczenia:** front-end rysuje tylko pomocniczy overlay na **bieżącej mapie źródłowej**, nie na niezależnych PNG archiwalnych pięter. Nie potwierdza fizycznego piętra, nie odblokowuje `input_text.viomi_floor_status`, nie steruje robotem. Współrzędne nigdy nie są publikowane w publicznym repo. Jeżeli przeglądarka ma inną strefę czasową niż HA, konserwatywne porównanie czasów może ukryć punkt — to bezpieczniejszy wynik niż fałszywe „live”.

## Co realnie przetestowano

- `test_live_tracking_v4.py` — ścisła aktualizacja tylko z **identycznej V2**, odmowa przy obcym SHA/modyfikacjach oraz idempotencja.
- `test_live_tracking_v4.cjs` — **uruchamia prawdziwe funkcje wygenerowanego JavaScriptu** w Node i sprawdza aktualny raster, nieruchomy raster przy świeżym pollingu, nieświeże X/Y, rozbieżność próbki z rastrem, natychmiastowe ukrycie punktu w `docked`, synchroniczne parowanie X/Y, fizyczne limity przejazdu, zmianę kalibracji oraz brak akcji sterujących.
- Weryfikacja `node --check` i dodatkowe testy Python/Node uruchamiane w istniejącym workflow GitHub.

**Nie przeprowadzono jeszcze wizualnego testu wyświetlania V4 w przeglądarce ani instalacji w HA.** W HA pozostaje pierwotna karta V2 i działająca natywna galeria map V3. Nie wolno przedstawiać nowego kodu w GitHubie jako zainstalowanego. Wcześniejsze ograniczenia bezpieczeństwa dotyczące zdalnej podmiany custom JS nadal obowiązują i nie mogą być obchodzone.

## Kolejny etap

Gdy dostępna będzie dopuszczona ścieżka instalacji custom JS, V4 wymaga weryfikacji dokładnego SHA istniejącego V2, kopii pliku i URL zasobu Lovelace, osobnego zatwierdzenia instalacji oraz testu UI podczas naturalnego sprzątania. Dopiero wtedy można potwierdzić, czy pomarańczowy punkt i niebieski ślad są geometrycznie zgodne z rzeczywistym położeniem robota.

**Nie planujemy kolejnych ruchów robota wyłącznie w celu symulacji testu kodu.** Korzystamy z wyniku kontrolowanego cyklu z 8 grudnia i testów offline, zachowując istniejące mapy oraz Floor Control bez zmian.

## Dodatkowe zabezpieczenie historii sesji (08.12.2026)

Po testach integracyjnych dopisano ograniczenie odtwarzania historii do momentu rozpoczęcia aktualnego sprzątania z HA `vacuum.last_changed`, jeżeli ten moment jest wiarygodny. Otwarcie panelu dopiero podczas `returning`, bez obserwowanego początku cyklu, wyłącza automatyczne odtwarzanie starych próbek i zbiera wyłącznie kolejne świeże odczyty. Zapobiega to połączeniu krótkich, następujących po sobie sesji w jeden ślad nawet wtedy, gdy czasy próbek obu osi są poprawne.

Dodatkowo odczyt stacji z pozycji robota po zadokowaniu wymaga daty pomiaru **późniejszej niż przejście HA do `docked`** i wieku pomiaru nie większego niż 10 s. Nie wystarczy sam stan `charging=on`, który w prawdziwym teście utrzymywał się także podczas `returning`.

Testy `test_live_tracking_v4.py` i `test_live_tracking_v4.cjs` są uruchamiane przez prawdziwe GitHub Actions. Ostatni pomyślny commit testów: `9a272dec6e002e499c274f7b68784e02b31706c7`, **8/8 PASS**. Kod jest w repo, ale nadal **niezainstalowany w domowym HA**.
