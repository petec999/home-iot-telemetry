# Viomi V8 — chronologia prywatnych checkpointów SLAM bez SSH

## Po co to robimy

Po naprawieniu błędu porównania manifestu JSON (8 grudnia 2026) Floor Control nadal raportuje `review=1` i niezgodność `scheme_matches_finished_grid=false`. Poprzednie zatwierdzone odczyty wykazały, że schemat bieżącej mapy ma część statyczną zgodną z zachowanym parterem, ale `finished` i `unfinished` zawierają różne siatki.

**Nie wiadomo jeszcze**, czy schemat jest świadomie nieruchomym punktem odniesienia firmware, a siatki SLAM zmieniają się poprawnie, czy dochodzi do niespójnego zapisu. Nie wolno tego rozstrzygać tylko na podstawie jednego snapshotu.

W prywatnym `/config/viomi-map-manager/evidence/` znajdują się **6 wcześniej zebranych** archiwów diagnostycznych `candidate-*-native.zip` z 5, 7 i 8 grudnia. Ostatnie zostało zapisane w trakcie wcześniej autoryzowanego porównania. Są to osobne, wcześniej zapisane odczyty; ich daty nie dowodzą, że wszystkie reprezentują ten sam fizyczny poziom domu. W `/config/viomi-map-manager/floor-control/parter.zip` pozostaje zweryfikowane archiwum referencyjne.

## Gotowa nowa diagnostyka

[`audit_stored_checkpoint_timeline.py`](audit_stored_checkpoint_timeline.py) odczytuje **wyłącznie już istniejące prywatne ZIP-y**, bez usług Home Assistant, SSH do robota, poleceń ruchu lub jakichkolwiek zapisów danych map:

1. Używa istniejącego bezpiecznego parsera archiwów `diagnose_unfinished.py`, ograniczeń rozmiarów ZIP i sygnatur plików. **Dodatkowo** wymaga dwóch zgodnych odczytów, `remote_write_requested=false` i poprawnych SHA-256 oraz rozmiarów *wszystkich* elementów manifestu.
2. Porządkuje istniejące archiwa według **timestampów UTC z ich nazw**. Raport publicznie bezpiecznych pól zawiera jedynie daty, ogólne typy checkpointów, statystyki porównywalności i liczby zmienionych komórek. Żadne surowe mapy, pliki, nazwy pokojów, współrzędne, identyfikatory map ani ich SHA nie są wypisywane.
3. Porównuje `scheme`, `finished`, `unfinished` w jednym archiwum. Przy *jednoczesnej* zgodności nazwy pliku schematu, map catalogue, siatki schematu i metryki referencyjnej parteru dopuszcza **obserwacyjne** porównania z archiwum parteru.
4. Między sąsiednimi archiwami liczy zmiany ról `scheme`, `finished`, `unfinished` tylko przy zgodnym, rozpoznanym archiwalnym punkcie odniesienia; inaczej zwraca `not_comparable`, nie zgaduje piętra.
5. Przy uszkodzonym ZIP, częściowej parze `unfinished_*`, innym rozkładzie plików albo rozbieżnych metrykach odmawia porównania danego snapshotu. **Nie usuwa go ani nie naprawia**.

Wynik `preserved_scheme_but_finished_changed_consecutive_pairs` jest liczbą par sąsiednich zapisów, dla których osadzona siatka schematu pozostaje identyczna, a siatka `finished` zmienia się. Nie rozstrzyga on chronologii wewnętrznych zapisów, poprawności SLAM, obecności prawdziwego fizycznego parteru lub dopuszczalności nawigacji.

**Granica dowodu:** zgodność nazwy schematu, katalogu i siatki jest tu tylko wyrównaniem referencyjnym do statycznego parteru; nie zastępuje niezależnego pełnego parsera `CSchemeData` ani kontroli bieżącego `finished` przez Floor Control. Wszystkie flagi uprawnień do zmiany map, pokoi, restore i nawigacji pozostają zawsze `false`.

## Testy i instalacja

GitHub CI, commit `b674c8eae96eb539f4077ffb6ffe2a827a93efce`: **8/8 PASS**. `test_audit_stored_checkpoint_timeline.py` używa tylko sztucznych ZIP-ów do sprawdzania chronologii, uszkodzonych danych, kolizji referencji, braków plików, prywatności i praw nawigacji. `test_run_stored_checkpoint_timeline.py` kontroluje wersjonowanie źródeł i brak poleceń sterujących.

Właściciel może wykonać **jednorazowy wyłącznie odczytowy raport** w Advanced SSH & Web Terminal HA. Launcher korzysta z dokładnie czterech modułów Python pobieranych z niezmiennego commitu i weryfikowanych SHA-256. Sam launcher na commicie `b674c8eae96eb539f4077ffb6ffe2a827a93efce` ma sumę SHA-256 `2b6aa5fc0aece85f68ad706a6cd3c5267d72f6ba05756fbd43bfe1dfcba18987`.

```bash
REF=b674c8eae96eb539f4077ffb6ffe2a827a93efce
SCRIPT=/tmp/run-stored-checkpoint-timeline.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-stored-checkpoint-timeline.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "2b6aa5fc0aece85f68ad706a6cd3c5267d72f6ba05756fbd43bfe1dfcba18987" "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT"
```

Wystarczy skopiować wynik JSON bez dodatkowych plików — jego struktura nie zawiera prywatnych bajtów ani geometrii. Domyślnie analizowanych jest do 16 najnowszych zachowanych snapshotów (obecnie sześć); `--limit 3` zawęża analizę.

**Status:** przygotowanie kodu, pinów i testów zakończone. Asystent nie wykonał jeszcze tej analizy na prywatnych archiwach HA, ponieważ zdalna ścieżka wykonywania skryptów Python wcześniej była blokowana przez zabezpieczenia platformy. Nie należy utożsamiać zielonego CI z wynikiem z rzeczywistego domu. Pozostawiono niezmienione: produkcyjny kolektor JSON (`92a58123…`), frontend V4 (`d55bcc0a…`), wszystkie archiwa, mapy i Floor Control.
