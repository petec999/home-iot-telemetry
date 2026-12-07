# Viomi V8 3.5.3_0017 — diagnostyka rozbieżności schematu i siatki

## Dlaczego powstała

Po pełnym cyklu sprzątania z 07.12.2026 dwa zgodne odczyty SSH wykazały równoczesne pliki zakończonego i niedokończonego SLAM. ID zakończonej mapy nadal odpowiada zapisanej kopii parteru, ale jej SHA-256 jest inny. Kluczowy sygnał: `scheme_matches_finished_grid=false` w dekoderze natywnym. Nie ma więc przesłanek do zatwierdzenia aktualnej kondygnacji ani do sterowania pokojami.

Odrębnie zatwierdzona, **wyłącznie offline** analiza wcześniejszego prywatnego archiwum `unfinished_only` zakończyła się prawidłowo. Wykazała zgodną geometrię odniesienia, niezmieniony katalog/nazwę schematu, zmienioną zawartość schematu oraz różnicę w 17 920 z 640 000 surowych komórek (2,8%). **To archiwum pochodzi sprzed ostatniego pełnego cyklu**, nie wolno utożsamiać jego procentu zmian z obecnym stanem ukończonej siatki.

## Nowy analizator

[`audit_scheme_grid_consistency.py`](audit_scheme_grid_consistency.py) jest jedynie narzędziem śledczym. Sprawdza w już sprawdzonym kolektorze dwa zgodne, autoryzowane **odczyty SSH** przy zadokowanym robocie. Bez zapisów na robocie/HA, poleceń sprzątania, przywracania ani restartów. Odczytuje uprzednio zweryfikowaną prywatną kopię parteru i tworzy następujące porównania surowych komórek:

- Bieżąca ukończona siatka ↔ ukończona siatka z archiwum parteru.
- Siatka osadzona w bieżącym schemacie ↔ bieżąca ukończona siatka.
- Siatka osadzona w bieżącym schemacie ↔ bieżąca `unfinished_carto_slam.data`.
- Bieżąca `unfinished_carto_slam.data` ↔ bieżąca ukończona siatka.
- Siatka z archiwalnego schematu ↔ archiwalna ukończona siatka parteru.

Każde porównanie wymaga zgodności wymiarów i wszystkich pięciu wartości metryki MRPT. Zwracane są liczba i ułamek różnych bajtów oraz do sześciu najczęstszych **surowych przejść bajtów**, bez współrzędnych, obrazów i surowych danych domu.

Analizator rozpoznaje wyłącznie **prefiks** gridu `COccupancyGridMap2D v5` i kontenera schematu `CSchemeData v1`, zgodnie z odtworzoną gramatyką stock 0017. **Nie waliduje pełnego schematu** i nie wyciąga wniosków o znaczeniu bajtów, fizycznych ścianach, pokojach ani nawigacji. Wątpliwy format zwraca stan `unsupported_or_incomplete_prefix` albo odmawia analizy, a nie zakłada zgodność.

## Warunki i interpretacja

- Wymagane są dokładne SHA-256 zainstalowanych dwóch modułów, brak `pending.json`, znany i spójny inwentarz oraz kompletna para zakończona i (jeśli występuje) kompletna para `unfinished_*`.
- Gdy schemat jest identyczny z `unfinished`, lecz różny od `finished`, może to sugerować **przesunięcie pomiędzy checkpointami**. Samo podobieństwo nie dowodzi przyczyny ani możliwości bezpiecznej naprawy.
- Gdy schemat jest różny od obu siatek, trzeba osobno badać proces aktualizacji scheme, a nie usuwać plików `unfinished_*`.
- Gdy ukończona mapa różni się tylko w niewielkiej liczbie surowych komórek od zapisanej, **nie** świadczy to samo w sobie o błędzie: mapy mogą się zmieniać w trakcie sprzątania.
- Żaden z wyników nie może automatycznie ustawić `active_floor_confirmation`, włączyć sprzątania pokoi, dopuścić przywracania map ani zmieniać walidacji `proof()`.

Wyniki pozostają w prywatnym Maintenance Bridge HA; **nie kopiować ID, pełnych SHA siatek, współrzędnych, surowych ZIP ani list nazw pomieszczeń na publiczny GitHub**. Sam kod i sztuczne testy nie zawierają danych domu.

## Wynik referencyjny — zatwierdzony odczyt na HA

Pierwszy **konkretnie zatwierdzony** odczyt `audit_scheme_grid_consistency.py` zadziałał na realnym robocie w trybie tylko do odczytu (`state=done`, `returncode=0`, bez komend robota i zapisów). Dwa odczyty SSH były zgodne. Wszystkie siatki mają ten sam układ metryczny. W bieżącym schemacie znajduje się **dokładnie taka sama siatka komórek jak w zweryfikowanym archiwum parteru** (0 zmienionych komórek). Natomiast bieżący `finished` różni się w 9 965 komórkach (1,557%), a `unfinished` — w 17 920 (2,8%). Różnica pomiędzy `finished` i `unfinished` obejmuje 21 925 komórek (3,426%). Są to odczyty surowych wartości, nie ocena geometrii fizycznego domu ani chronologia zdarzeń.

**Nie potwierdzono tożsamości całego pliku schematu.** Zbadano tylko osadzoną w nim siatkę. Niezgodność `scheme_matches_finished_grid=false` i blokady Floor Control pozostają zasadnie aktywne. Szczegóły identyfikatorów i sum map pozostają wyłącznie w prywatnym HA.

Dane już wykluczają prosty scenariusz, w którym `unfinished` zawiera wyłącznie wszystkie zmiany `finished` o identycznych wartościach plus kolejne komórki: wtedy różnica między nimi miałaby 7 955 komórek, nie 21 925. Nadal nie dowodzi to, który zapis jest starszy, czy którykolwiek jest uszkodzony.

## Rozszerzenie analizatora V2

Nowszy raport (`viomi-scheme-grid-forensics-v2`) dodaje:
- **Rozdział zmian między trzema siatkami**: komórki jednakowe, zmienione wyłącznie w `finished`, wyłącznie w `unfinished`, zmienione identycznie w obu oraz takie, w których wszystkie trzy wartości są różne. Nie zapisuje współrzędnych.
- **Podział schematu na trzy części**: nagłówek przed siatką, sama siatka oraz nieinterpretowane bajty po niej. Pozwala rozstrzygnąć, czy plik schematu zmienił się pomimo starej osadzonej siatki; **nie waliduje** całego obiektu schematu.
- Porównanie całych bajtów plików `scheme_data.info*`, `carto_slam.data`, `resume_data.info` i katalogu map względem zapisanej kopii parteru. Zwraca jedynie informację o identyczności, nie ich treść.

Naprawiono też lukę CI: wcześniejszy workflow nie uruchamiał wprost testów tej nowej diagnostyki. Teraz rzeczywisty workflow wykonuje testy syntetyczne `test_audit_scheme_grid_consistency.py` i kontrolę składni źródła. Kontrole CI najnowszego kodu są zielone. To nie jest zatwierdzenie przyszłego wykonania na robocie.

**Plan V2 został przygotowany, ale NIE jest wykonany.** Ponieważ wymaga ponownych dwóch odczytów SSH z terminala HA, obowiązuje indywidualna zgoda właściciela na dokładny, przypięty SHA plan Maintenance Bridge v4. Nie wykonuje się go na podstawie zgody udzielonej wcześniej na V1.
