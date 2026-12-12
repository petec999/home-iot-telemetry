# Viomi V8 3.5.3_0017 — kwalifikacja struktury zmienionego schematu

## Stan dowodów po wykonaniu V2

Dwa zgodne odczyty SSH na rzeczywistym, zadokowanym robocie w dniu 07.12.2026 zostały wykonane **wyłącznie po osobnej zgodzie**. Plan V2 zakończył się `state=done`, `returncode=0`; nie wysłano poleceń do odkurzacza, nie zapisano map ani konfiguracji HA.

Trzy siatki odnoszą się do tego samego układu metrycznego i liczą po 640 000 surowych komórek:

| Relacja do aktualnej siatki w schemacie | Komórki |
|---|---:|
| Wszystkie trzy identyczne | 615 935 |
| Różne tylko w `finished` | 6 145 |
| Różne tylko w `unfinished` | 14 100 |
| `finished` i `unfinished` zmienione w tę samą wartość | 2 140 |
| `finished` i `unfinished` zmienione w różne wartości | 1 680 |

Schematowa siatka jest bajtowo identyczna z zapisaną siatką parteru; `finished` różni się w 9 965 komórkach, `unfinished` w 17 920, a oba między sobą w 21 925. Zmiany `finished` i `unfinished` nakładają się w 3 820 komórkach (2 140 jednakowych wartości i 1 680 różnych wartości), ale to **nie** dowodzi kolejności powstawania danych.

**Ważny wynik:** bieżący **cały plik schematu** różni się od zapisanego, choć jego nagłówek i osadzona siatka są identyczne. Długość pozostałych bajtów po siatce jest taka sama, lecz ich treść się zmieniła. Zmieniły się także `resume_data.info` i `carto_slam.data`. Katalog map pozostał identyczny. Dotychczasowy analizator V2 nie przyporządkowuje tych zmian do konkretnych pól schematu.

## Nowa kwalifikacja — kod, a nie wdrożenie

[`audit_scheme_semantic_sections.py`](audit_scheme_semantic_sections.py) próbuje odczytać **pełną** strukturę `CSchemeData v1` przy użyciu wcześniej opublikowanego, odtwarzanego dekodera [`native_mrpt.py`](https://github.com/petec999/viomi-v8-local-map-manager/blob/fad7bd5b955c67a0ed71da4d328d645c40ba8704/tools/native_mrpt.py). Dekoder musi być pobrany wyłącznie z **pełnego commitu** `fad7bd5b955c67a0ed71da4d328d645c40ba8704` i mieć SHA-256 `ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4`.

Odczyt porównuje wynik rekonstrukcji aktualnego schematu i zweryfikowanej kopii parteru, bez zwracania samych wartości pól. Dla każdej rozpoznanej sekcji wskazuje tylko **identyczne / zmienione** oraz liczbę elementów: dwa pola nagłówkowe, dwa obiekty pozycji, lista pozycji, dane obszarów, ścian i drzwi, oraz dodatkowa lista pozycji. Dodatkowo rozdziela zmianę komórek od zmiany pozostałych ustawień wewnątrz zagnieżdżonej siatki.

Wymagana jest pełna poprawna gramatyka obu plików i zgodność skrótów komórek między pełnym parserem a niezależnym odczytem ich prefiksu. Jeżeli parser nie rozpozna rzeczywistych danych, wynik to wyłącznie `unsupported_full_grammar`, **nie** wniosek, że schemat jest uszkodzony. Nazwy pól opierają się na rekonstrukcji firmware, więc nawet sukces parsera nie jest dowodem semantyki uruchomieniowej.

## Zasady bezpieczeństwa

- Raport nie zawiera surowych plików, współrzędnych, nazw pokoi, identyfikatorów map ani SHA prywatnych siatek.
- Wykonanie wymaga dwóch spójnych odczytów SSH z nieruchomego, zadokowanego robota, rozpoznanego kolektora, aktualnego stanu HA, zgodnego inwentarza i braku trwającej transakcji.
- Bez `set_map`, resetu, przywracania, sprzątania, zapisu plików na urządzeniu, restartów czy zmiany kodu Floor Control.
- Nie rozluźniać `scheme_matches_finished_grid`, `proof()` ani ograniczeń pokojów/stref. Obecna mapa nadal **nie jest zatwierdzona do sterowania**.
- Uruchomienie na referencyjnym HA, jeśli zostanie przygotowane, wymaga **nowej, szczegółowej zgody właściciela na dokładny, niezmienny plan** Maintenance Bridge v4. Zgoda na V2 dotyczyła wyłącznie V2.

## Pierwsze uruchomienie V3 — odmowa diagnostyczna

Plan z wcześniej udzieloną **indywidualną zgodą użytkownika** został wywołany dokładnie raz. Mostek Maintenance Bridge v4 potwierdził `state=failed` i `returncode=1`; zanonimizowany błąd `ValueError` nie identyfikuje etapu. **Nie wygenerowano raportu sekcji schematu.** Nie oznacza to uszkodzenia schematu ani mapy.

Odczyt HA wykonany po próbie wskazywał, że lokalna integracja zmieniła `docked` na `idle` około 18:05 CET i raportowała `charging=off`. Równolegle starsza encja chmurowa pokazywała `docked`, ale nie była aktualizowana od wielu godzin. Oryginalny kolektor ma bezwzględną kontrolę `docked()`: bieżący stan lokalnej encji musi być dokładnie `docked` przed i po dwukrotnym pobraniu. Naruszenie tej bramki jest **najbardziej prawdopodobnym**, ale nieudowodnionym w starym logu wyjaśnieniem `ValueError`. Nie zastępować tej kontroli chmurą ani nie znosić jej z uwagi na 100% baterii.

## Korekta V3.1 — diagnostyka etapu, bez obchodzenia warunków

Poprawiony `audit_scheme_semantic_sections.py` drukuje na stdout **jeden zanonimizowany JSON** również przy błędzie: `outcome=refused`, `failed_stage`, `error_type` oraz bezpieczne liczniki zakończonych etapów. Zwraca kod 2, aby Maintenance Bridge nadal oznaczył odmowę jako niepowodzenie. Nie ujawnia wartości wyjątków (mogłyby zawierać prywatne dane), nie modyfikuje natywnego kolektora, nie pomija żadnego sprawdzenia i nie wystawia komend sterujących.

Testy wymuszają awarię osobno w pierwszym i drugim `docked()`, dowodzą braku niezatwierdzonego odczytu SSH przy pierwszej odmowie, nieprzeciekania treści wyjątków i prawidłowej struktury JSON. Dodatkowo obejmują syntetyczny sukces. Wykonanie V3.1 na jednostce referencyjnej wymaga **nowej zgody na nowy plan** i sensowne jest dopiero, gdy lokalny stan HA ponownie potwierdzi `docked`. Nie zakładać, że problemem jest parser MRPT.

## V3.1 — potwierdzony wynik na prawdziwym urządzeniu

Po odświeżeniu lokalnej encji HA 07.12.2026 robot zgłaszał `docked`, firmware `3.5.3_0017` i `has_map=on`; Floor Control nie miał trwającej transakcji. Stara wartość `charging=off` pozostała niezgodna z oczekiwaniem dla stacji, lecz oryginalny `wrapper.docked()` sprawdza **stan** `docked`, firmware i `has_map`, a nie atrybut ładowania. Nie obchodzono bramek. Właściciel wyraźnie poprosił o ponowną próbę zgodnie z uprzednio zatwierdzonymi warunkami.

Jednorazowy plan `audit_scheme_semantic_sections.py` V3.1 **został wykonany z sukcesem** (`state=done`, `returncode=0`, `outcome=completed`, dwie spójne próbki SSH). Żadnych poleceń do odkurzacza, zapisu map, zmian HA ani restartu.

Dekoder natywny rozpoznał i w pełni skonsumował **obie** struktury `CSchemeData v1` (bieżący schemat kontra archiwalny parter), a odczyt zagnieżdżonych siatek został potwierdzony przez niezależny prefiks MRPT. Wynik:

| Sekcja | Obiekty aktualnie / archiwalnie | Czy identyczna? |
|---|---:|---|
| `scheme_fields_4_8` | — | tak |
| `two_poses` | 2 / 2 | **nie** |
| `pose_list` | 0 / 0 | tak |
| `areas` | 3 / 3 | tak |
| `walls` | 0 / 0 | tak |
| `doors` | 4 / 4 | tak |
| `extra_pose_list` | 1348 / 1348 | tak |
| Komórki i pozostałe ustawienia siatki MRPT | — | tak |

**Precyzja:** `two_poses` to **sekcja o dwóch elementach**; jej nierówność dowodzi zmiany przynajmniej jednego elementu, a niekoniecznie obu. Nie wynika z niej znaczenie tych pozycji w firmware. Nie publikowano żadnych wartości pozycji, geometrii, nazw ani prywatnych identyfikatorów.

Odkrycie tłumaczy **bajtową zmianę całego pliku schematu pomimo identycznej siatki i pozostałych sekcji**. Jest ono **odrębne** od faktu, że bieżące `finished` i `unfinished` zawierają różne surowe siatki. Sam schemat nie jest losowo różny, lecz to nadal **nie dowodzi bezpiecznego stanu mapy**. Pozostawiono blokadę `scheme_matches_finished_grid=false` i odmowę potwierdzenia aktualnej kondygnacji w Floor Control.

**Dalsza praca:** zbadać, czy wymaganie bajtowej identyczności aktualnej siatki SLAM ze schematem ma sens jako kryterium *tożsamości piętra*, czy powinno być odrębnym kryterium *spójności checkpointu do nawigacji*. Nie zmieniać walidatora ani nie odblokowywać pokojów bez niezależnie zweryfikowanego dowodu aktywnego piętra.
