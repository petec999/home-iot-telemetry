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
