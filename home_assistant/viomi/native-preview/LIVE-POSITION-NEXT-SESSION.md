# Viomi V8 — świeża pozycja i ślad: plan weryfikacji bez sterowania robotem

## Stan sprawdzony w Home Assistant (08.12.2026)

- Nowy wizualny dashboard V3 został lokalnie uruchomiony przez właściciela; znaleziono backup `viomi-layout-v3-1796716525-2e6f7b7449b6.json` (131 151 B, prawa `0600`), starsze dwa backupy i nienaruszone obrazy `saved-parter-named.png` oraz `saved-pietro-named.png`.
- Po normalnym zadokowaniu V8 `vacuum.viomi_v8_local=docked`, ładowanie włączone, 100% baterii; `poll_mode=single`, `position_x=null`, `position_y=null`, `position_heading=null`, `position_sampled_at=null`. Sensory `sensor.viomi_v8_local_map_position_x` i `_y` nadal zgłaszają `unknown`.
- Użyto oficjalnej usługi `homeassistant.update_entity` do **jednego odświeżenia encji HA**, bez komend ruchu. Robot zgłosił świeży raport 08:57 CET, lecz X/Y pozostały `null`. **Nie ma nowej pozycji robota do wyświetlenia po zadokowaniu**. Jego miejsce w bazie wynika ze stanu urządzenia `docked`, nie z otrzymanych współrzędnych.
- `image.salon_mi_robot_vacuum_mop_p_live_map`: stan właściwego rastra `2026-12-07T18:17:57.219421` (czas lokalny), ale `last_successful_update_timestamp` przekroczył już `2026-12-08 08:57 CET`. Różnica pomiędzy rastrem a udanym odpytywaniem wyniosła ok. **880 minut**. Uaktualnienie encji i odpytywanie nie oznaczają, że raster, ślad i widoczna na nim ikona robota się zmieniły.
- Obraz źródłowy HA ma dokładnie **3 punkty kalibracyjne**, a wyliczone bez ujawniania współrzędnych wyznaczniki obu układów nie są zerowe. Zatem istnieje *matematyczna możliwość* wyznaczania położenia na **tej mapie źródłowej**, gdy pojawią się prawdziwe, świeże X/Y. Tych samych punktów NIE przenosić na zapisany PNG parteru/piętra — to oddzielne rasteryzacje i potencjalnie inne układy odniesienia.
- `sensor.viomi_v8_local_cleaning_history` ma już wynik wcześniejszej sesji: **52 minuty**, **50,36 m²**, zakończenie `docked`; sam dziennik zawiera metryki sesji, nie jest gotowym przebiegiem trasy.
- Odczytowe wykonanie natywnego szablonu Markdown HA potwierdziło poprawne rozróżnienie: **„Raster: 14 h 43 min temu”**, „Odczyt integracji nowszy niż raster o 882 min” oraz „Robot zadokowany, brak potwierdzonych X/Y”. Powiązany, samodzielny moduł UI (niezainstalowany) to [`viomi-live-freshness-markdown-card.yaml`](viomi-live-freshness-markdown-card.yaml).

## Co już jest w projekcie

Istniejąca oryginalna karta Viomi `/config/www/viomi/viomi-room-map.js` ma cały czas kontrolną sumę SHA-256 `065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08`, zgodną z działającą wersją podglądu sprzątania V2. Moduł `patch_live_tracking_v2.py`:

- Łączy niezależne historyczne próbki pozycji X/Y **jednorazowo 1:1**, tylko gdy różnica czasu nie przekracza **2,5 s**.
- Przerywa, zamiast sztucznie domalowywać niebieskie przekątne, przy przerwie większej niż **25 s**, skoku większym niż **3,5 m** albo nierealistycznej prędkości powyżej `0,60 m/s × Δt + 0,30 m`.
- Oddziela dodatkowy niebieski ślad HA od śladu w samym rastrze, ukrywając go domyślnie. Istnieje ręczny znacznik ładowarki, lokalny dla przeglądarki i nieużywany do nawigacji.

W repo jest również nieinstalowany `patch_live_tracking_v3.py` ostrzegający o starej ikonie robota na mapie i opisujący `docked` w oznaczeniu ładowarki. Nie należy go instalować przez obejście blokady OpenAI. Nowy standardowy status w osobnym Markdown nie potrzebuje własnego JavaScriptu.

## Plan następnego, **naturalnie uruchomionego przez właściciela** sprzątania

1. **Nie uruchamiać robota z diagnostyki.** Gdy właściciel normalnie rozpocznie sprzątanie, sprawdzić w HA `vacuum.state=cleaning` / `returning`, aktualność `last_reported` i `position_sampled_at`. Interwał odczytu encji HA można dobrać z istniejącego mechanizmu (np. 15 s), bez dodatkowych komend do odkurzacza i bez zwiększania częstotliwości odpytania chmury.
2. **Kwalifikacja pojedynczej pozycji:** X i Y muszą być liczbami z tej samej aktualnej próbki; `position_sampled_at` z przedziału 0–45 sekund; ten sam bieżący obraz źródłowy z rasterem nie starszym niż 120 sekund oraz zgodna kalibracja 3 punktów. Gdy brakuje któregokolwiek warunku, nie rysować pomarańczowego znacznika jako pozycji „na żywo”.
3. **Przebieg śladu:** do dodatkowego śladu używać tylko synchronizowanych par X/Y w granicach 2,5 s i sprawdzać fizyczne odstępy. Gdy brakuje punktów, rysować przerwę — nie łączyć końców między pokojami.
4. **Kalibracja i etykiety:** transformacja współrzędnych robota na mapę źródłową jest dopuszczalna do wyświetlania. Na archiwalne mapy parteru lub piętra nie nanosić tego punktu, dopóki osobna kontrola statycznego transformu i tożsamości aktywnej kondygnacji nie przejdzie.
5. **Powrót do bazy:** brak X/Y po `docked` jest stanem `brak bieżącej pozycji`, a nie wskazaniem, że robot został w miejscu narysowanym na poprzednim obrazie. Ręcznie wskazany dok jest wyłącznie etykietą wizualną, nie dowodem geometrii.
6. **Przez cały test:** pozostawić `input_text.viomi_floor_status` w `review=1`, nie zatwierdzać samoczynnie `a=parter` i nie uruchamiać sprzątania pokoju/strefy. Archiwalna identyfikacja mapy nie jest zgodą na nawigację.
7. **Prywatność:** pełne pozycje i trasa mogą być analizowane wyłącznie lokalnie w HA. Do publicznego GitHuba zapisujemy tylko kod, statystyki poprawności odczytów, liczby zaakceptowanych/odrzuconych próbek i testy syntetyczne. Nigdy prywatne mapy, ID urządzenia, współrzędne domu ani pliki dziennika z raw telemetry.

## Kryterium sukcesu kolejnej sesji

Po naturalnym sprzątaniu powinny istnieć jednocześnie: co najmniej kilka kolejnych świeżych par X/Y, zgodność zmiany rastra z poruszaniem się urządzenia, poprawna kalibracja i ślad bez sztucznych przekątnych. Jeśli robot porusza się, ale X/Y nadal nie są dostępne, najpierw diagnozować lokalną metodę `get_curpos` i mapę źródłową, zamiast rysować sztuczny punkt na podstawie starej bitmapy.

**Status:** do 08.12.2026, 09:00 CET, robot stał w ładowarce. Brak realnego testu podczas nowego sprzątania; nie deklarujemy pełnego rozwiązania śledzenia pozycji.

## Test ruchu wykonany 08.12.2026 — potwierdzony przez HA

Właściciel wyraźnie polecił „rusz go kawałek i zobacz”. Przeprowadzono **jednorazowy krótki test**, korzystając wyłącznie ze standardowych usług `vacuum.start`, `homeassistant.update_entity` i `vacuum.return_to_base`, bez sterowania pokojami, zmian aktywnej mapy, ustawień Floor Control, restartów ani ręcznych zapisów map.

- **Preflight 09:08:22 CET:** świeży raport, `docked`, ładowanie włączone, 100% baterii; `position_x/y=null`; Floor Control `review=1`, `active_floor=""`, `busy=pending=0`. Usługi start/stop/return-to-base były obsługiwane. Jedna akcja `vacuum.start` została przyjęta przez HA.
- **09:09:19 CET:** `state=cleaning`, ale jeszcze brak X/Y. Raster mapy miał stary znacznik z poprzedniego dnia.
- **09:09:22 CET po zwykłym `update_entity`:** `state=cleaning`; pojawiły się jednocześnie prawdziwe X/Y, heading i `position_sampled_at` oraz identyczne odczyty z osobnych sensorów X/Y. **Stan rastra zmienił się na 09:09:22 CET**. To potwierdza, że lokalne próbkowanie pozycji i odświeżanie właściwego obrazu ruszają, gdy odkurzacz sprząta.
- Następnie bez zwłoki wysłano **jedną akcję** `vacuum.return_to_base`, zaakceptowaną przez HA. W kolejnych odczytach `state=returning`, `position_x/y` pojawiały się okresowo i zmieniały, a raster odświeżał się m.in. o 09:09:44, 09:09:55, 09:10:06, 09:10:50 i 09:11:56 CET. Nie każdy raport HA oznaczał nową próbkę pozycji. **Nie łączyć automatycznie tych punktów w linię** — istnieją odstępy, a część próbek jest powtórzona.
- **09:12:09 CET: powrót zakończony.** HA potwierdził `state=docked`, ładowanie włączone, bateria 98%, przyrost pola `cleaned_area≈0.58 m²`. Po zadokowaniu `position_x/y` i `position_sampled_at` znowu miały wartość `null`.
- **Floor Control nie został naruszony**: po zakończeniu nadal `review=1`, aktywne piętro puste. Nie ma podstaw do odblokowania nawigacji stref/pokoi lub twierdzenia, że aktywna mapa jest fizycznie potwierdzona.
- Publiczne repo nie zawiera surowych współrzędnych domu, geometrii trasy, prywatnego PNG ani danych identyfikujących odkurzacz. Zapisano jedynie stany, znaczniki czasu, pole powierzchni oraz informację, że współrzędne były wiarygodnie dostępne podczas ruchu.

**Wniosek techniczny:** głównym problemem nie jest brak obsługi X/Y ani kalibracji — podczas ruchu odczyty i raster pojawiają się i aktualizują. Obraz w HA po zadokowaniu może pozostać ostatnim rastrem z trasy, chociaż `last_successful_update_timestamp` integracji nadal postępuje. Istniejący frontend V2 powinien traktować brak aktualnej pozycji po zadokowaniu jako brak współrzędnych, a ręczny znacznik ładowarki jako odrębną informację. Ślad można konstruować z realnych nowych próbek X/Y z zachowaniem kontroli synchronizacji i przerw; nie trzeba wymyślać pozycji. **Nie twierdzić, że sprawdzono wizualnie overlay w przeglądarce** — test potwierdził telemetrię w HA, nie rendering piksela na karcie.


**Ważna obserwacja o atrybucie ładowania:** w trakcie `state=returning`, gdy robot miał świeże X/Y i jego bateria spadła do 98%, atrybut encji `charging` w jednym z raportów nadal miał wartość `on`. Dlatego **nie używać samego `charging=on` jako dowodu, że robot fizycznie stoi w bazie**; wymagany jest bieżący stan `vacuum.state=docked` i odpowiednia kontrola świeżości. Jest to spójne z koniecznością oddzielania ostatnio znanego atrybutu ładowania od bieżącego ruchu urządzenia.
