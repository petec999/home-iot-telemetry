# Viomi V8 — rzeczywisty wynik chronologii sześciu zapisanych archiwów (08.12.2026)

## Źródło i poziom pewności

Właściciel uruchomił lokalnie `run-stored-checkpoint-timeline.sh` w Home Assistant Advanced SSH & Web Terminal. Launcher i cztery przypięte źródła SHA-256 zakończyły się `OK`; otrzymano pojedynczy raport JSON `viomi-private-checkpoint-timeline-v1`, z `capture_count=6` i `parsed_capture_count=6`. Raport bazuje **wyłącznie na istniejących prywatnych ZIP-ach**: `ssh_connections=0`, `robot_commands=0`, `robot_file_writes=0`, `ha_config_writes=0`.

Wszystkie podane poniżej liczby dotyczą porównywalnych siatek po 640 000 surowych komórek. **Nie są współrzędnymi**, rozpoznaniem ścian/pomieszczeń ani diagnozą uszkodzenia firmware. Znaczniki czasu z raportu UTC przeliczono na CET (UTC+1). **Nie umieszczono w repo** surowych plików, prywatnych map ID, hashy siatek, współrzędnych, nazw prywatnych pomieszczeń czy danych połączenia.

## Wyniki sześciu archiwów

| CET | Pliki checkpointu | Statyczny schemat względem archiwalnego parteru | Finished względem archiwalnego parteru | Unfinished względem archiwalnego parteru |
| --- | --- | --- | --- | --- |
| 05.12 19:40:26 | finished_only | osadzona siatka zgodna | 0 różnych komórek | brak |
| 07.12 10:08:36 | finished_only | brak zakwalifikowanego dopasowania z parterem | nie porównywać | brak |
| 07.12 10:29:31 | finished_only | osadzona siatka zgodna | 0 | brak |
| 07.12 11:11:36 | finished_only | osadzona siatka zgodna | 0 | brak |
| 07.12 13:06:14 | unfinished_only | osadzona siatka zgodna | brak | 17 920 (2,8%) |
| 08.12 10:32:45 | finished_and_unfinished | osadzona siatka zgodna | 9 965 (1,557%) | 17 500 (2,734%) |

**Pięć z sześciu** archiwów ma ten sam *punkt odniesienia siatki schematu oraz katalogu map* co zachowany parter. Nie jest to dowód, że **cały** plik `CSchemeData` był w tym czasie identyczny ani że robot fizycznie był na parterze. Osobna wcześniejsza analiza pełnego schematu wykazała, że dynamiczna sekcja `two_poses` może się zmieniać mimo niezmiennej siatki.

W archiwum z 7.12 10:08 brak dopasowania do referencji **parteru**. Raport nie porównywał tego punktu z osobno zachowanym **piętrem** — nie wolno wnioskować, że to na pewno piętro ani odrzucać go jako błędny ZIP.

## Zmiany między 7.12 13:06 a 8.12 10:32

- Pomiędzy tymi dwoma zapisami siatka `scheme` pozostała niezmienna: **0** różniących się komórek.
- `unfinished` zmienił **1 797** komórek (0,2808%) przy tym samym układzie metrycznym.
- Równocześnie liczba komórek `unfinished` różniących się od referencyjnej siatki parteru zmalała z **17 920** do **17 500**, czyli o **420**. Wynika z tego, że **co najmniej 420** komórek, które w starszym zapisie różniły się od referencji, w nowszym ma znowu wartość referencyjną. To porównanie wartości, a nie twierdzenie o naprawianiu ścian czy właściwym kierunku mapowania.
- W pierwszym z tych dwóch archiwów `finished` był **nieobecny**, więc **nie można policzyć zmiany finished między nimi**. W raporcie `preserved_scheme_but_finished_changed_consecutive_pairs=0` oznacza **brak par z dwoma porównywalnymi snapshotami finished i wykrytą zmianą**, a nie dowód, że `finished` w ogóle się nie zmieniał.
- O 8.12 10:32 różnica pomiędzy bieżącym `finished` a `unfinished` wynosiła **21 921** komórek (3,425%). To więcej niż różnice któregokolwiek z nich względem `scheme` (9 965 oraz 17 500) — **nie są to dwa identyczne checkpointy ani prosty wariant `unfinished = finished + identyczne dodatkowe różnice`**. Z samej liczby komórek nie można stwierdzić, który checkpoint jest nowszy, poprawniejszy lub ma priorytet w firmware.

## Co wyjaśniono, a czego jeszcze nie

Powyższe dowodzi obserwacyjnie, że przynajmniej w części okresu **siatka schematu pozostaje nieruchomym punktem odniesienia, gdy SLAM `unfinished` ewoluuje**. Jest to spójne z hipotezą różnego rytmu aktualizacji scheme i danych roboczych SLAM, lecz **hipoteza nie jest potwierdzeniem wewnętrznego protokołu Viomi**.

Wciąż nie znamy: (a) tożsamości archiwalnej punktu 7.12 10:08 względem osobnego piętra; (b) sekwencji wewnętrznych zapisów `finished`/`unfinished` w firmware pomiędzy rzadkimi snapshotami; (c) czy odrębne różnice mapy są spodziewaną adaptacją SLAM czy niespójnością; (d) która wersja powinna być używana do bezpiecznej nawigacji.

**Następny kierunek:** offline porównać archive z 7.12 10:08 z **drugą zweryfikowaną referencją piętra**, a dla ostatniego snapshotu porównać trzema klasami surowe zmiany `scheme`/`finished`/`unfinished` (wyłącznie statystycznie). Nie wykonywać przywracania map, kasowania `unfinished_*`, zmian `Floor Control`, uruchamiania sprzątania ani zmiany fizycznego piętra na podstawie tych wyników.

**Status uprawnień pozostaje bezwarunkowo negatywny:** `active_floor_confirmation=false`, `navigation_authorized=false`, `restore_authorized=false`, `room_cleaning_authorized=false`.

## Drugi krok: obie zweryfikowane kondygnacje (V2, kod gotowy)

Raport V1 odnosił wszystkie snapshoty tylko do parteru. **Nie potrafił zatem rozstrzygnąć, czy archiwum z 7.12 10:08 CET**, niepasujące do parteru, zgadza się z zachowanym piętrem. Dodatkowo V1 udostępniał tylko odległości parami dla ostatniego snapshotu — bez dokładnej klasyfikacji nakładania się różnic trzech siatek.

Dodano [`audit_stored_checkpoint_timeline_v2.py`](audit_stored_checkpoint_timeline_v2.py), który **offline i bez SSH do robota**:
- weryfikuje z osobna **obie** zachowane referencje `parter.zip` i `pietro.zip` (w tym zgodność `scheme` ↔ `finished` każdej), odmawia dwóm niedistinct/niezależnym referencjom;
- kwalifikuje najwyżej jedną etykietę `archival_grid_catalogue_candidate=parter/pietro` na podstawie jednoczesnej zgodności nazwy pliku schematu, katalogu map, osadzonej siatki schematu i układu metrycznego z **jedną z dwóch** referencji. Jest to **jedynie dopasowanie archiwalnych danych, nie potwierdzenie fizycznego piętra**, a pełne statyczne `CSchemeData` nadal wymaga osobnego sprawdzenia;
- dla snapshotów z kompletem trzech siatek `scheme`, `finished` i `unfinished` liczy dokładnie pięć kategorii komórek: wszystkie równe, zmienione wyłącznie w `finished`, wyłącznie w `unfinished`, zmienione na tę samą wartość w obu oraz różne we wszystkich trzech. Nie wypisuje wartości, współrzędnych ani hashy prywatnych danych.
- na każde nieznane archiwum zwraca `refused`, bez wpływu na inne poprawne snapshoty. Żaden wynik nie autoryzuje ruchu, przywracania map ani wyboru pokoi.

Testy `test_audit_stored_checkpoint_timeline_v2.py` na sztucznych ZIP-ach oraz kontrola [`run-stored-checkpoint-timeline-v2.sh`](run-stored-checkpoint-timeline-v2.sh) zakończyły się **8/8 PASS** na commicie `85061e71696023df63334ba01eb2c1bef473dc91`.

### Jednorazowe lokalne wykonanie tylko do odczytu

Nowy launcher jest przypięty do commitu `85061e71696023df63334ba01eb2c1bef473dc91` i ma sprawdzoną sumę SHA-256 `c5c1241a661a69c53eb8ece3c521b01a52c5b4e0c1b5b761f5ea904844f736db`. Sam pobiera i SHA-weryfikuje **pięć** konkretnej wersji źródeł Pythona, uruchamianych w izolowanym `python3 -I -B`.

```bash
REF=85061e71696023df63334ba01eb2c1bef473dc91
SCRIPT=/tmp/run-stored-checkpoint-timeline-v2.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-stored-checkpoint-timeline-v2.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "c5c1241a661a69c53eb8ece3c521b01a52c5b4e0c1b5b761f5ea904844f736db" "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT"
```

**Status:** kod V2 oraz testy gotowe; rzeczywiste sześć archiwów **nie zostało jeszcze przeanalizowanych V2**. Nie domniemywać, że archiwum 7.12 10:08 pasuje do piętra, dopóki ten raport tego nie zweryfikuje. Stary V1 pozostaje nienaruszony. Obie referencje, mapy, kontrola piętra i plik JS V4 nie są przez V2 modyfikowane.

## Zakończony odczyt V2 — jednoznaczne odniesienie piętra i rozkład trzech siatek

Właściciel uruchomił lokalnie `run-stored-checkpoint-timeline-v2.sh`; kontrola SHA-256 samego launchera i pięciu dokładnie przypiętych źródeł Python zakończyła się `OK`. Raport `viomi-private-checkpoint-timeline-v2` przetworzył **6/6 archiwów**, bez jakichkolwiek poleceń do robota, SSH, modyfikacji plików lub HA.

**Najważniejsze rozstrzygnięcie:** wcześniejsze niedopasowane do parteru archiwum z **7 grudnia, 10:08:36 CET** jest **archiwalnym kandydatem piętra**: przy weryfikowanej referencji `pietro.zip` schemat i katalog pasują, `scheme_vs_finished.changed_cells=0`, `finished_vs_archived.changed_cells=0`. **Pozostałych pięć** archiwów ma analogiczny referencyjny *punkt odniesienia siatki schematu oraz katalogu map* do parteru. Jest to **zgodność zapisanych danych**, a nie dowód fizycznego poziomu robota ani pełnego dopasowania wszystkich statycznych pól `CSchemeData`.

| Czas archiwum CET | Archiwalna referencja siatki i katalogu | Pliki | Zmiana finished do referencji | Zmiana unfinished do referencji |
|---|---|---|---:|---:|
| 05.12 19:40:26 | parter | finished_only | 0 | brak |
| 07.12 10:08:36 | **piętro** | finished_only | 0 | brak |
| 07.12 10:29:31 | parter | finished_only | 0 | brak |
| 07.12 11:11:36 | parter | finished_only | 0 | brak |
| 07.12 13:06:14 | parter | unfinished_only | brak | 17 920 |
| 08.12 10:32:45 | parter | finished_and_unfinished | 9 965 | 17 500 |

Ostatni z zapisów zawiera trzy porównywalne siatki po **640 000** komórek. Dokładny, kompletny podział wartości (*w obrębie tego jednego archiwum, bez twierdzenia o kolejności zapisów*):

| Klasa komórek | Liczba | Interpretacja |
|---|---:|---|
| scheme = finished = unfinished | **616 090** | Wszystkie trzy aktualne wartości identyczne |
| Tylko finished różny od scheme | **6 410** | unfinished ma wartość scheme |
| Tylko unfinished różny od scheme | **13 945** | finished ma wartość scheme |
| finished = unfinished, oba różne od scheme | **1 989** | Oba checkpointy zgadzają się co do zmienionej wartości |
| scheme, finished i unfinished wszystkie różne | **1 566** | Dwa checkpointy różnią się również między sobą |

**Kontrola spójności**: suma kategorii = **640 000**; suma różnic scheme–finished = 6410 + 1989 + 1566 = **9 965**; scheme–unfinished = 13945 + 1989 + 1566 = **17 500**; finished–unfinished = 6410 + 13945 + 1566 = **21 921**. Łącznie **23 910 komórek (3,736%)** różni się od scheme w co najmniej jednym z dwóch checkpointów. Oba checkpointy różnią się od scheme w tej samej komórce dla 3 555 pozycji; z nich 1 989 ma w checkpointach identyczną wartość, a 1 566 — różne wartości.

**Interpretacja uzasadniona materiałem:** istnieją oddzielne obszary surowych zmian checkpointów `finished` i `unfinished` oraz wspólne zmiany, podczas gdy osadzona siatka scheme zachowuje zgodność z referencją parteru. W przechowywanych danych jednoznacznie wystąpił zarówno archiwalny punkt odniesienia piętra, jak i parteru. **Nie wyprowadzamy** z tego informacji o tym, kiedy i gdzie fizycznie był robot, która siatka jest prawdziwa w sensie aktualnego stanu domu, czy o poprawności/szkodliwości działania firmware.

Zewnętrzne zgłoszenia dotyczące modelu `viomi.vacuum.v8`/firmware `3.5.3_0017` opisują problemy odświeżania mapy w pewnych trybach sprzątania (np. [Valetudo #607](https://github.com/Hypfer/Valetudo/issues/607)), ale **nie dokumentują**, że wewnętrzne `scheme`, `finished` i `unfinished` powinny być identyczne. Nie traktować ich jako dowodu root cause.

**Następny kierunek o największej wartości:** offline porównać **pełne statyczne sekcje** `CSchemeData v1` każdego przechowywanego schematu z właściwym archiwum parteru lub piętra, dopuszczając jedynie obserwowane dynamiczne `two_poses`. Niezależnie porównać daty i wartości ukończonego checkpointu w całej sekwencji. Tylko dodatkowe, bezpieczne dowody mogą uzasadniać zmianę procedury zatwierdzania; żadna z dotychczasowych analiz **nie** włącza `navigation_authorized`, `restore_authorized` ani `room_cleaning_authorized`.
