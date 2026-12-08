# Viomi V8 — punkt kontynuacji projektu (2026-12-07)

> Stan techniczny do kontynuacji pracy między czatami. Repozytorium jest publiczne: **nie** zamieszczać tu archiwów map, geometrii domu, prywatnych nazw pomieszczeń, tokenów, adresów sieciowych ani danych uwierzytelniających. Aktualny stan urządzenia weryfikować ponownie, a nie traktować poniższych odczytów jako bieżących.

## Co rzeczywiście działa

- W prywatnym Home Assistant zachowano dwa odrębne, sprawdzone archiwa natywnych map parteru i piętra, prywatne nazwy jedenastu zaakceptowanych pomieszczeń oraz archiwalną galerię obrazów obu kondygnacji.
- Przełączenie z piętra na parter było wcześniej zweryfikowane, lecz **nie dowodzi** tożsamości obecnej mapy po ostatnim cyklu.
- Karta HA ma zainstalowany podgląd sprzątania **V2**: ostrożne łączenie próbek X/Y, domyślnie ukryty dodatkowy ślad, ręczne zaznaczanie ładowarki parteru. Znacznik jest lokalny dla przeglądarki; nie jest współrzędną nawigacyjną.
- Po zakończonym sprzątaniu 2026-12-07 (~50,36 m², 52 min) robot wrócił do ładowarki. W kolejnej kontroli HA wskazywał `docked`, ładowanie i 100% baterii, lecz pozycje X/Y były niedostępne.
- Obraz mapy z chmury zatrzymał się na starszym rastrze, mimo nowszych udanych odczytów. Wbudowana w obraz ikona robota może więc nie pokrywać się z rzeczywistą ładowarką. Gotowa poprawka **V3** jedynie ujawnia ten fakt; **nie została zainstalowana**.

## Dwa niezależne blokery natywnego Floor Control

1. **Porównanie dekodera i zapisanego manifestu:** w JSON liczbowo indeksowane klucze histogramu stają się napisami. Porównanie bez normalizacji daje fałszywy błąd `Stored structural analysis differs from current decoder`. Gotowy patch w `build_decoder_json_fix.py` normalizuje analizę w jednej linijce, bez wyłączania testów integralności. Poprzedni pakiet instalacyjny był niereprodukowalny przez czas wpisów ZIP; nowy pakiet ma powtarzalne bajty, stałe daty i testy CI. **Poprawka nie jest jeszcze zainstalowana w HA.**
2. **Obecność obu typów plików:** po pełnym cyklu dwukrotne odczyty SSH wykazały równocześnie komplet `carto_slam.data` + `resume_data.info` i parę `unfinished_*`. Strict inventory dotychczasowego Floor Control nie rozpoznaje tego układu. Sama normalizacja JSON **nie** naprawia tego drugiego blokera.

W konsekwencji: `floor=''`, `review=1`, obecnej kondygnacji **nie potwierdzono**. Nie przywracać map, nie usuwać `unfinished_*`, nie uruchamiać robota, nie odblokowywać pokojów/stref i nie restartować HA w celu zgadywania stanu.

## Najnowsza gotowa praca w repozytorium

- `compare_current_saved_floor.py`: niezależny, **tylko odczytowy** odczyt dwóch zgodnych próbek SSH; porównuje *pełne ID mapy i SHA-256 siatki ukończonej* z obiema zweryfikowanymi kopiami. Oddzielnie raportuje odmowę strict-validator. Zawsze zwraca `active_floor_confirmation=false`, `floor_switch_or_restore_authorized=false`. Testy syntetyczne przeszły, **wynik rzeczywistego porównania z najnowszym stanem robota wciąż nie został pozyskany**.
- `manual-install-decoder-json-fix.sh`: zweryfikowany przez CI scenariusz do samodzielnego, jawnego wykonania przez właściciela z Advanced SSH & Web Terminal HA. Przypina dokładne commity i SHA-256 skryptów, robi porównanie map przed i po, suchy test paczki i atomową instalację z prywatną kopią i rollbackiem. **Nie został wykonany.** Nie uruchamiać go automatycznie ani przez obejście kontroli narzędzi.
- Jednorazowe plany Maintenance Bridge v4 przygotowane wcześniej nie zostały wykonane: próba uruchomienia wersji poprawki została zatrzymana przez kontrolę bezpieczeństwa narzędzia; istnieje też niezależny plan tylko do odczytu dla porównania map. Wcześniejsza zgoda na odrębny, zakończony niepowodzeniem plan **nie** jest zgodą na nowy plan.
- Gałąź robocza: `feature/viomi-native-room-diagnostics-20261207` / [PR #2](https://github.com/petec999/home-iot-telemetry/pull/2) (draft). Na commicie `4d72de31448b20319beb8e3cc979fa6359961750` wszystkie osiem zgłoszonych kontroli GitHub CI przeszło. Nie scalać na `main`, dopóki rzeczywista walidacja nie zakończy się powodzeniem.

## Kolejka zadań — kolejność i warunki akceptacji

1. **Rzeczywiste porównanie map, tylko odczyt.** Przy bezczynności robota i braku `pending.json` wykonać uprzednio przygotowaną i właściwie zatwierdzoną diagnostykę. Ustalić, czy **oba warunki jednocześnie** (pełne ID + SHA ukończonej siatki) wskazują dokładnie jedną zapisaną kondygnację. Odróżniać kandydaturę od zgody na sterowanie.
2. **Naprawa błędu normalizacji JSON.** Jeżeli dostępna jest zatwierdzona, zgodna z kontrolami bezpieczeństwa ścieżka: sprawdzić dokładne SHA starego kolektora i mostka, zrobić prywatny backup, zainstalować tylko poprawkę kolektora, przeładować tylko worker Floor Control i sprawdzić raport/rollback. Nie zakładać, że znika problem plików `unfinished_*`.
3. **Zbadać strict inventory** dla równoczesnych `finished` i `unfinished_*`. Najpierw testy i dowody z rzeczywistego zrzutu; ewentualna kwalifikacja nowego, znanego układu nie może przepuszczać dowolnych plików ani omijać SHA/ID/zgodności obu odczytów.
4. **Dokończyć V3 podglądu mapy.** Wdrożyć przez zgodny z zabezpieczeniami plan i sprawdzić wzrokowo w przeglądarce ostrzeżenie o starym rastrze oraz osobny znacznik ładowarki. Nie przesuwać ikony robota z obrazka przez zgadywanie współrzędnych.
5. **Dopiero po potwierdzeniu aktywnej mapy:** walidacja geometrii/kalibracji i pomieszczeń, trwały prywatny zapis ładowarki oraz edytor nazw, historia przejazdów i porównanie funkcji wersji domowej z publiczną. Żadna z tych rzeczy nie może automatycznie odblokować sprzątania pokoi.

## Jak odróżnić postęp od pozornego sukcesu

- Zielone CI = poprawność testów offline, **nie** potwierdzenie wdrożenia na robocie.
- `candidate_parsed` = dane dają się zdekodować, **nie** aktualna mapa zatwierdzona do sterowania.
- `docked` i ładowanie = stan urządzenia, **nie** świeża pozycja na rastrze chmurowym.
- Ukończone, zapisane archiwa = punkt odzyskania, **nie** prawo do automatycznego przywrócenia ich na urządzeniu.

Powiązane dokumenty: [LIVE-CLEANING.md](LIVE-CLEANING.md), [UNFINISHED-LIFECYCLE.md](UNFINISHED-LIFECYCLE.md), [ROOM-DIAGNOSTICS.md](ROOM-DIAGNOSTICS.md).

## Kontynuacja: weryfikacja uprawnień i kwalifikacja map (07.12.2026)

- Istniejące usługi diagnostyczne HA Maintenance Bridge działają w trybie **tylko do odczytu**. Odczyt źródła i SHA potwierdził dokładną wersję Floor Control oraz niezmieniony stary kolektor. Zdalny dostęp odczytowy **nie wymaga** nowych uprawnień ani wystawiania SSH do Internetu.
- Nowa wersja `compare_current_saved_floor.py` odrębnie sprawdza: spójność inwentarza, kompletne pliki zakończonej mapy i odpowiadający im schemat, kompletną/częściową parę `unfinished_*`, nieznane pliki, kwalifikację dekodera oraz dokładne i jednoznaczne dopasowanie ID + SHA ukończonej siatki do jednej z dwóch niezależnie zweryfikowanych kopii. Wynik `observed_saved_floor_finished_grid_match` jest **wyłącznie obserwacją**; pola `active_floor_confirmation` i `floor_switch_or_restore_authorized` pozostają `false`.
- Testy syntetyczne obejmują brak schematu, tylko jeden plik `unfinished_*`, dodatkowy nieznany plik, identyczne dwie kopie map, zgodność ID przy różnicy SHA, pełny zestaw i brak `unfinished_*`. Zachowano test czystego JSON mimo logów operatora, oraz test pinu SHA instalatora.
- Instalator operatora wskazuje niezmienny commit z nowym analizatorem i sprawdza jego SHA-256 przed użyciem. Nowy **jednorazowy plan tylko do odczytu** został przygotowany w już działającym HA Maintenance Bridge v4, ale **nie jest wykonany**. Uruchomienie wymaga osobnego, konkretnego zatwierdzenia zgodnie z kontraktem mostka. Nie rozluźniono historycznych ograniczeń wykonania i nie stosowano obejść.
- Weryfikacja rzeczywista ID/SHA ukończonej siatki nadal oczekuje. Do tego czasu **żadnych** automatycznych przełączeń/restore, usuwania `unfinished_*`, poleceń sprzątania ani deklaracji aktualnie używanej mapy.

## Potwierdzony wynik na referencyjnym HA — 07.12.2026 (plan wykonany)

**Wykonano** wyłącznie wcześniej przygotowany, wyraźnie zatwierdzony plan dwukrotnego odczytu SSH `compare_current_saved_floor.py` (kod zakończenia `0`; wynik w prywatnym Maintenance Bridge; plan jednorazowy ma status `done`). Nie uruchomiono sprzątania, przywracania ani zapisywania plików urządzenia/HA.

Wynik rzeczywisty:
- Dwa spójne odczyty, poprawny inwentarz bez nieznanych plików; zarówno pełna para plików ukończonej mapy, jak i pełna para `unfinished_*` są obecne.
- Ukończony identyfikator odpowiada archiwum **parteru**, ale skrót SHA-256 ukończonej siatki **nie** odpowiada archiwum parteru; nie odpowiada też piętru. **Nie ma dokładnego dopasowania jednocześnie ID+SHA do żadnej zapisanej kopii.**
- Dekoder zwrócił `candidate_parsed`, `simulation_eligible=true` i brak flag przeglądu, ale krytycznie `scheme_matches_finished_grid=false`. Dlatego `finished_candidate_evidence_qualified=false`, niezależnie od obecności zakończonych plików.
- Ścisły walidator Floor Control odrzuca tę kombinację. `observed_saved_floor_finished_grid_match=null`; `active_floor_confirmation=false`; `floor_switch_or_restore_authorized=false`. To wciąż nie dowodzi uszkodzenia firmware ani mapy, ale **wyklucza automatyczne zatwierdzenie obecnej kondygnacji**.
- Prywatne ID, SHA-256 siatek oraz surowe mapy **nie są publikowane w repozytorium**. Szczegóły widoczne wyłącznie w prywatnym raporcie HA.

**Priorytet diagnostyczny uległ zmianie:** odrębnie wyjaśnić (a) dlaczego ukończona siatka odbiega od zapisanej, (b) na czym polega niezgodność scheme vs finished grid, oraz (c) rolę pozostającej pary `unfinished_*`. Naprawa samego porównania JSON i ewentualna kwalifikacja inwentarza **nie wystarczy**, dopóki brak zgodności schematu i pełnego dowodu bieżącej mapy.

Dalsze testy na urządzeniu wykonuje się **wyłącznie po osobnej zgodzie na konkretny nowy plan**. W pierwszej kolejności preferować analizę już zapisanych prywatnych archiwów, bez poleceń do odkurzacza. Nie przywracać starego parteru w celu wymuszenia zgodności, nie usuwać `unfinished_*`, nie modyfikować statusu ręcznie.

**Następny krok przygotowany, ale NIE uruchomiony:** odrębny plan Maintenance Bridge v4 wykonujący istniejący `diagnose_unfinished.py` w domyślnym trybie offline: jedynie odczyt najnowszego **już zapisanego** prywatnego archiwum diagnostycznego i porównanie jego schematu oraz liczby zmienionych komórek z archiwum parteru. Bez SSH do robota, tokenu HA, restartów lub zapisów. Wynik może dotyczyć wcześniejszego momentu niż zatwierdzony przed chwilą zrzut na żywo; należy to jasno rozróżnić. Plan ma status `prepared` i **wymaga odrębnej zgody na jego konkretne wykonanie**; nie wykorzystywać poprzedniego zatwierdzenia ponownie.

## Diagnostyka offline wykonana; kolejna analiza przygotowana (07.12.2026)

- Na indywidualną, wyraźną zgodę właściciela wykonano przygotowany wcześniej jednorazowy plan Maintenance Bridge v4 `diagnose_unfinished.py` z kodem `0`; wynik nie był ucięty. **Nie było SSH do robota, żadnych zapisów ani poleceń sterowania.**
- W raporcie z **wcześniej przechowywanego** prywatnego archiwum: `current_files_state=unfinished_only`, dwa zgodne odczyty źródłowe, katalog i nazwa schematu zgodne z parterem, zawartość schematu różna, geometria odniesienia taka sama, **17 920 / 640 000 (2,8%) komórek odmiennych**. Ten wynik **nie odnosi się do późniejszego, pełnego cyklu**, w którym robot zachował jednocześnie `finished` i `unfinished_*`.
- Wcześniejszy zatwierdzony **bieżący** odczyt dwóch próbek SSH wykazał, że zakończona siatka ma ID parteru, ale inny SHA i `scheme_matches_finished_grid=false`. Samo naprawienie JSON ani zaakceptowanie dodatkowych plików `unfinished_*` nie usuwa tej rozbieżności.
- Powstał [`audit_scheme_grid_consistency.py`](audit_scheme_grid_consistency.py) oraz [testy syntetyczne](test_audit_scheme_grid_consistency.py). Odrębnie zestawia surowe komórki bieżących `finished`, `unfinished` i siatki osadzonej w schemacie z zachowaną, zatwierdzoną kopią parteru. Wyjściem są wyłącznie statystyki zmian i ostrzeżenia, bez danych geometrii i bez uprawnień nawigacyjnych. [Opis i ograniczenia](SCHEME-GRID-FORENSICS.md).
- Skrypt wymaga dokładnych SHA zainstalowanych dwóch modułów, spójnego inwentarza, znanych formatów MRPT i dwóch zgodnych odczytów na nieruchomym robocie. **Nie** dowodzi poprawności całego schematu ani przydatności mapy do jazdy. Nie wprowadzono żadnej poprawki produkcyjnej do Floor Control.
- W Maintenance Bridge przygotowano **nowy, odrębny, tylko odczytowy i niewykonany plan** dla tej analizy. Przypina pełny commit i SHA-256 źródła oraz zależność `compare_current_saved_floor.py`. Wymaga **osobnej zgody na to konkretne wykonanie**; zgoda na wcześniej ukończone zadanie offline nie uprawnia do uruchomienia nowego.

Po analizie konieczne będzie zdecydowanie, czy dalszy problem leży w bieżącym schemacie vs `finished`, w niedokończonym checkpointcie `unfinished`, czy w naturalnej aktualizacji komórek. Nie usuwać `unfinished_*`, nie przywracać starej mapy ani nie potwierdzać parteru automatycznie.

## Wynik porównania trzech siatek po pełnym cyklu (07.12.2026)

Właściciel **osobno zatwierdził** jednorazowy plan `audit_scheme_grid_consistency.py`. Maintenance Bridge v4 potwierdził `state=done`, `returncode=0`, `stdout` będący pojedynczym JSON, dwa zgodne odczyty SSH, `robot_commands=0`, `map_files_modified=false`, `ha_config_writes=0`. Ten plan jest zużyty i **nie wolno wykonywać go ponownie**.

W bieżącym zrzucie ukończonego sprzątania (dane wyłącznie statystyczne, bez map/ID/SHA):
- Siatka w **bieżącym schemacie** jest **identyczna z siatką zapisanej kopii parteru** (0 zmienionych komórek). To wyłącznie potwierdzenie **prefiksu siatki schematu**, **NIE** identyczności całego pliku schematu lub jego metadanych.
- `finished` różni się od zapisanej siatki parteru w **9 965 / 640 000 (1,557%)** komórkach.
- `unfinished` różni się od siatki parteru/schematu w **17 920 / 640 000 (2,8%)** komórkach.
- `finished` i `unfinished` różnią się wzajemnie w **21 925 / 640 000 (3,426%)** komórkach.
- Wszystkie mają zgodny układ metryczny. Dekoder wciąż zwraca `scheme_matches_finished_grid=false` i `candidate_qualified=false`, więc robot nadal **nie ma zatwierdzonego aktualnego piętra**.

**Interpretacja:** co najmniej trzy logicznie różne zestawy surowych danych mapy współistnieją. Ukończony SLAM jest bliżej starej siatki parteru niż niedokończony SLAM, lecz nie wolno wnioskować z tego o kolejności ich zapisów ani uszkodzeniu firmware. Być może pełne dane schematu są aktualizowane niezależnie od jego osadzonej siatki; trzeba rozdzielić ich porównanie. **Nie usuwać plików `unfinished_*`, nie podmieniać `finished`, nie dezaktywować zabezpieczenia `scheme_matches_finished_grid`.**

### Następny krok kodowy

Rozszerzono `audit_scheme_grid_consistency.py` o bezpieczne **trójstronne rozdzielenie różnic** (zmieniony tylko `finished`, tylko `unfinished`, oba tak samo lub oba inaczej) oraz odrębne porównanie pełnego pliku schematu: nagłówka, komórek i nieinterpretowanej części poza siatką. Pozwoli to sprawdzić, czy różne checkpointy mają wspólne zmiany, oraz czy poza niezmienioną siatką schematu aktualizują się inne dane. **Nie dowodzi to kolejności czasowej ani nie autoryzuje nawigacji.**

Dodatkowo wykryto brak faktycznego uruchamiania testów tego nowego analizatora w początkowym workflow CI. Zmieniono workflow, aby sprawdzał jego składnię i uruchamiał testy regresyjne. Kolejne wykonanie na HA wymaga **nowej, indywidualnej zgody na nowy przypięty plan**. W tej iteracji nie instalowano poprawek w HA.

## Drugi etap porównania — przygotowany, niewykonany (07.12.2026)

- Zatwierdzony indywidualnie odczyt V1 `audit_scheme_grid_consistency.py` ma status **`done`**, kod `0`; wynik jest opisany w [SCHEME-GRID-FORENSICS.md](SCHEME-GRID-FORENSICS.md). Nie powtarzać jednorazowego planu V1.
- Nowy kod V2 rozdziela: porównanie **całego pliku schematu vs archiwum parteru**, zmiany w jego części nagłówkowej i nieprzeanalizowanej części za siatką, porównanie innych plików checkpointu oraz **trójstronny** rozkład nakładania się różnic między bieżącym schematem, `finished` i `unfinished`. Dane geometrii oraz bajty map nie są drukowane.
- Skorygowano workflow CI, bo przed tą iteracją zielone ogólne kontrole nie uruchamiały dedykowanego zestawu `test_audit_scheme_grid_consistency.py`. Po zmianie testy V2 są już częścią prawdziwego joba GitHub Actions i przeszły; wynik CI nie zastępuje testu na HA.
- Nowy przypięty commitem i SHA-256 plan diagnostyczny V2 został bezpiecznie **przygotowany**, bez uruchamiania. Wymaga odrębnej, konkretnej zgody na odczyt dwóch stabilnych próbek SSH. Nadal bez komend robota, zapisów, restartów, potwierdzania piętra i przywracania map.
- Live HA po diagnozie: robot `docked`, ładowanie włączone, 100% baterii; Floor Control nadal `review=1` i błąd `Stored structural analysis differs from current decoder`. Nie zmieniano kodu działającego mostka.

## V2 schemat/SLAM — wykonanie potwierdzone (07.12.2026)

- Na konkretną zgodę użytkownika plan Maintenance Bridge V4 `audit_scheme_grid_consistency.py` V2 został wykonany (`state=done`, `returncode=0`, wynik nieucięty). Dwa zgodne odczyty SSH, zero komend robota, zapisów map i zmian konfiguracji. Plan jest zużyty, nie uruchamiać ponownie.
- W zrzucie aktywnym w tej chwili 640 000 komórek: **615 935** identycznych we wszystkich siatkach; **6 145** odmiennych wyłącznie w `finished`; **14 100** odmiennych wyłącznie w `unfinished`; **2 140** odmiennych identycznie w obu; **1 680** z trzema różnymi wartościami. Różnice `finished`/schemat: 9 965; `unfinished`/schemat: 17 920; `finished`/`unfinished`: 21 925. Wynik nie dowodzi chronologii ani uszkodzenia.
- Bieżący katalog map, prefiks nagłówka schematu i osadzona siatka **są identyczne z zapisaną kopią parteru**. Cały bieżący **plik schematu NIE jest identyczny** z archiwum: nieinterpretowana część za siatką zmieniła bajty, zachowując tę samą długość. Zmieniły się także `resume_data.info` i pełny `carto_slam.data`.
- Niezależny dekoder nadal zwraca `scheme_matches_finished_grid=false`, a Floor Control nadal nie potwierdza bieżącej kondygnacji. Nie wolno kasować `unfinished_*`, kopiować starego schematu ani znosić blokad `proof()`.
- Do diagnostyki **które pola schematu zmieniły się poza samą siatką** dodano `audit_scheme_semantic_sections.py` i testy. Osobno pinowany publiczny `native_mrpt.py` próbuje odczytać pełną odtworzoną gramatykę `CSchemeData v1`, a raport zawiera wyłącznie nazwy sekcji, boolean zgodności i liczby obiektów — bez wartości, nazw domowników, geometrii czy SHA prywatnych map. Przy nieznanej gramatyce raport ma `unsupported_full_grammar`, nie stwierdza uszkodzenia.
- Dodano uruchamianie nowych testów w prawdziwym workflow i sprawdzenie SHA-256 przypiętego dekodera z publicznego repo. **Nowy, odrębny plan odczytu został przygotowany, ale NIE jest wykonany; wymaga osobnego zatwierdzenia.** Produkcyjny Floor Control i HA pozostały bez zmian. Szczegóły: [SCHEME-SEMANTICS.md](SCHEME-SEMANTICS.md).

### Reguła dla następnej iteracji

Wynik wyodrębnienia pól schematu powinien rozstrzygnąć, czy zmieniły się tylko pozycje/ścieżki/obszary czy także ustawienia siatki i ściany. **Nawet jeśli parser przejdzie**, jest to rekonstrukcja gramatyki, nie dowód zachowania procesów stock firmware. Przed ewentualną modyfikacją walidatora trzeba osobno ocenić relację "tożsamość kondygnacji" vs "zmienna aktualna zawartość SLAM", oraz wykazać spójność po naturalnym zapisie na jednostce referencyjnej bez ryzyka uszkodzenia map.

## V3 — jednorazowa próba odrzucona, praca naprawcza (07.12.2026)

- Użytkownik **wyraźnie zatwierdził** jednorazowy plan Maintenance Bridge V4 `audit_scheme_semantic_sections.py` (porównanie pełnych zrekonstruowanych sekcji schematu). Plan został wykonany raz. Mostek potwierdził `state=failed`, `returncode=1`, brak stdout i zanonimizowane stderr `ERROR: read-only native scheme qualification failed (ValueError)`. **Nie otrzymano żadnego wyniku analizy schematu.** Ten ID planu jest zużyty; nie uruchamiać go ponownie.
- Wykonanie korzystało z kodu tylko do odczytu: bez komend nawigacyjnych, przywracania, zmian plików robota ani restartów. Nie wolno interpretować `ValueError` jako uszkodzenia mapy, schematu lub firmware. Poprzedni pełny odczyt siatek V2 nadal pozostaje ważny.
- **Nowy, niezależny odczyt HA po błędzie:** o ok. 18:05 CET lokalna encja `vacuum.viomi_v8_local` zmieniła stan z `docked` na `idle`; kolejny odczyt potwierdził `charging=off`, baterię 100% i świeży raport lokalny ok. 18:06. Inna, chmurowa encja wciąż pokazywała `docked`, ale jej `last_updated` pochodziło ze znacznie wcześniejszej pory. Nie jest wystarczająco świeżym źródłem do potwierdzenia aktualnej fizycznej lokalizacji.
- **Najbardziej prawdopodobne wyjaśnienie błędu V3:** pierwsza lub druga bramka `wrapper.docked()`, która zgodnie ze sprawdzonym kodem odrzuca każdy stan HA inny niż dosłownie `docked`. Nie można udowodnić dokładnego miejsca niepowodzenia z V3, bo celowo maskował wszystkie wyjątki tą samą wiadomością.
- **Poprawka w repo:** `audit_scheme_semantic_sections.py` w przypadku odmowy zwraca jeden JSON z bezpiecznym `failed_stage`, `error_type` i liczbą pomyślnych sprawdzeń stanu/dwukrotnego odczytu, kończąc kodem niezerowym. Nie usuwa kontroli dokowania ani blokad nawigacji. Nowe testy offline symulują odmowę przy pierwszym i drugim `docked()`, brak wycieku danych prywatnych oraz ścieżkę sukcesu. Obsługiwane są także nieudane importy parsera.
- **Nie podejmować próby V3.1 przy statusie `idle`:** najpierw musi istnieć wiarygodny lokalny stan `docked` na HA. Nie nadpisywać lokalnej informacji starym stanem chmury, nie wymuszać `docked` przez helpera, nie omijać bramki SSH. Jeżeli fizyczne położenie robota nie zgadza się z lokalnym statusem, najpierw ustalić przyczynę w samym odczycie `run_state` i `is_charge`.
- Samo badanie schematu nadal pozostaje **niewykonane**. Ewentualny nowy, poprawiony i przypięty wersją plan Maintenance Bridge V4 wymaga **nowej, szczegółowej zgody właściciela** i powinien służyć wyłącznie do odczytu, nie sterować robotem.

## V3.1 — gotowy jednorazowy plan, jeszcze niewykonany (07.12.2026)

- Nowy `audit_scheme_semantic_sections.py` drukuje przy niepowodzeniu **bezpieczny, pojedynczy JSON** z etapem odmowy (`first_docked_state_guard`, `second_docked_state_guard` lub inny) i kodem wyjścia 2, bez treści wyjątków. Nie zastępuje wymogu `docked` i nie modyfikuje natywnego kolektora.
- Testy syntetyczne sprawdzają odmowę przed pierwszym SSH, odmowę po pobraniu a przed walidacją zapisanej kopii oraz pełną ścieżkę sukcesu. Wszystkie **osiem** kontroli GitHub CI na zweryfikowanej wersji skryptu zakończyło się pomyślnie.
- Maintenance Bridge v4 przygotował **nowy, pojedynczego użycia plan** `python3 audit_scheme_semantic_sections.py` z przypiętymi czterema źródłami i SHA-256. **Jest tylko `prepared` i nie został wykonany.** Poprzedni plan V3 ma stan `failed` i nie wolno go ponawiać.
- **Nie wykonywać planu V3.1, dopóki świeża lokalna encja HA nie wskazuje `docked`.** Ostatnio potwierdzony stan lokalny `idle`, `charging=off`, 100% baterii; inna encja `docked` ma zbyt stary znacznik aktualizacji, żeby ją wykorzystać do obejścia tej kontroli. Należy odrębnie sprawdzić, czy robot rzeczywiście jest na stacji, oraz nie zakładać, że `idle` musi oznaczać awarię firmware.
- Nowe wykonanie wymaga **osobnej, aktualnej zgody na dokładny, wcześniej przygotowany plan** i pozostaje wyłącznie odczytowe. Nie zmieniano HA ani robota.

## V3.1 — wykonanie udane, bez zapisów (07.12.2026)

- Po nowej prośbie właściciela „spróbuj teraz” świeżo odświeżono lokalną encję `vacuum.viomi_v8_local` w HA. **Stan `docked`**, firmware `3.5.3_0017`, `has_map=on`, brak pracy i transakcji Floor Control (`busy=0`, `pending=0`); ostatni odczyt był aktualny w chwili dopuszczenia. `charging=off` pozostało odrębnym, niewyjaśnionym wskazaniem, ale nie jest warunkiem `wrapper.docked()`, który sprawdza aktualny stan, firmware i mapę. Nie fałszowano stanu HA.
- Następnie **wykonano dokładnie zatwierdzony jednorazowy plan V3.1** `audit_scheme_semantic_sections.py` na czterech źródłach ze zweryfikowanymi SHA, łącznie z parserem `native_mrpt.py`. Maintenance Bridge v4 potwierdził `state=done`, `returncode=0`, `outcome=completed`, dwa zgodne odczyty SSH, zero zapisów map, restartów, komend robota i zmian konfiguracji. Plan jest zużyty; nie uruchamiać ponownie.
- **Najważniejszy wynik:** obie pełne struktury `CSchemeData v1` dały się zdekodować od początku do końca, z walidacją komórek przez niezależny prefiks MRPT. Przez porównanie wartości sekcji bieżącego schematu ze sprawdzonym archiwum parteru **jedyną różniącą się sekcją jest `two_poses`** (tablica ma po dwa obiekty pozycji w obu plikach). Raport `two_poses=false` **nie dowodzi, czy zmieniła się jedna, czy obie pozycje**.
- Wszystkie pozostałe sekcje mają identyczne wartości: `scheme_fields_4_8`, `pose_list` (0), `areas` (3), `walls` (0), `doors` (4), `extra_pose_list` (1348). Zagnieżdżona siatka ma identyczne komórki **i** pozostałe ustawienia. To objaśnia, dlaczego cały schemat różni się bajtowo przy niezmiennej siatce. Nie publikowano prywatnych pozycji, geometrii, nazw ani pełnych SHA siatek.
- Interpretacja: odróżniono **zmianę pól pozycji w schemacie** od **odrębnych zmian w siatkach `finished` i `unfinished`**. Zmiana pozycji może być normalną aktualizacją lokalizacji; rekonstruowany parser nie dowodzi znaczenia tych pól podczas pracy stock firmware. Rozbieżność `scheme_matches_finished_grid=false` **nadal istnieje** i nie jest skutkiem zmienionych wartości `two_poses` w rozumieniu porównania siatek.
- **Nie zmieniono** logiki Floor Control, map robota ani blokad nawigacji. `active_floor_confirmation=false`, a pokoje/strefy pozostają zablokowane. Następny etap powinien rozdzielić **stałą tożsamość kondygnacji** od **zmiennej bieżącej zawartości SLAM**, ale dopuszczenie nawigacji wymaga odrębnych dowodów, a nie osłabienia jednego warunku.

## Rozdzielenie obserwacji archiwalnej kondygnacji od pozwolenia na jazdę (07.12.2026)

- Nowy `native-preview/observe_floor_identity.py` implementuje **wyłącznie doradcze rozpoznanie kandydata na kondygnację z archiwum**. Sprawdza w pojedynczej, ścisłej transakcji odczytu: aktualną encję `docked` przed i po, dwa stabilne odczyty SSH, ścisły inwentarz bez nieznanych plików, faktyczne SHA dekodera ukończonej siatki, zgodne metryczne ramy scheme/finished i brak `pending.json`.
- Na podstawie **dwóch niezmiennych, sprawdzonych kopii** wymaga różnych ID i różnych odcisków schematowych siatek parter/piętro. Kandydat może zostać wskazany tylko przy **jednoczesnej zgodności ID, bajtów katalogu map, osadzonej siatki w schemacie i pełnych statycznych sekcji `CSchemeData v1`**. Zmiany w sekcji `two_poses` są dozwolone jako obserwacja; zmiany obszarów, ścian, drzwi, innych danych pozycji, ustawień siatki, nieznane pliki lub brak pełnej gramatyki powodują odmowę.
- Zmiana surowych danych `finished`/ `unfinished` **nie jest sama w sobie dowodem zmiany piętra**. Jednocześnie raport **nigdy** nie uprawnia do nawigacji, odblokowania pokojów ani przełączenia/odtworzenia map: `physical_floor_confirmed=false`, `active_floor_confirmation=false`, `navigation_authorized=false`, `restore_authorized=false`, `room_cleaning_authorized=false`. Wynik `archive_content_candidate=parter` byłby informacją archiwalną, nie stanem `input_text.viomi_floor_status.a`.
- Moduł emituje wyłącznie statystyki i pola boolean oraz etykietę parter/piętro; żadnej geometrii, numeru ID, sum prywatnych map, nazw pomieszczeń ani współrzędnych. Nie modyfikuje zainstalowanego `floor-bridge-control.py`.
- Dodano dedykowane testy odmawiające m.in. dla duplikatów archiwów, kolizji schematów, samego ID bez statycznej zgodności, zmian obszarów, niekompletnego `unfinished_*`, nieznanych plików, błędnej proweniencji SSH oraz niespójnego SHA surowej siatki. Zmieniono workflow GitHub, aby uruchamiał je w ramach `offline-tests`. Kontrole dla pierwszego commitu nowego modułu zakończyły się **8/8 PASS**.
- Dokumentacja: [FLOOR-IDENTITY-ADVISORY.md](FLOOR-IDENTITY-ADVISORY.md). **Dotychczas nie uruchomiono tej nowej klasyfikacji na prawdziwym HA.** Weryfikacja rzeczywista wymaga nowej, jawnej zgody na jeden konkretny plan Maintenance Bridge V4. Nie utożsamiać zielonego CI z wdrożeniem.

Najbliższa kolejność: dowiedzieć się w kontrolowanym, tylko odczytowym uruchomieniu, czy bieżące pliki otrzymują jednoznacznego archiwalnego kandydata `parter` mimo zmienionych danych SLAM. Nawet przy sukcesie nie zwalniać ścisłego sprawdzania aktualnego checkpointu mapy przed ewentualnymi komendami do odkurzacza.

## Test rzeczywisty archiwalnego kandydata — plan przygotowany, niewykonany (07.12.2026)

- Nowy `observe_floor_identity.py` i jego zestaw regresji mają pełne **8/8 PASS** na commicie z aktualnym workflow (w tym testy: dwa osobne archiwa, unikalność ID i odcisku schematu, utrzymana statyczna mapa przy zmienionym `finished`, odrzucenie nieznanych plików, odmowa przy braku `docked` i brak praw do nawigacji także przy pełnej zgodności).
- Utworzono **niezmienny, jednorazowy plan Maintenance Bridge V4 tylko do odczytu**; wszystkie pięć źródeł ma jawnie przypięty pełny commit i SHA-256 (w tym publiczny `native_mrpt.py`). Status z HA: **`prepared`**. Nie uruchomiono go, nie wysłano poleceń do robota ani nie zmieniono plików HA.
- Plan ma tylko zweryfikować **obserwacyjną** kandydaturę archiwalnego piętra przy dwóch świeżych odczytach SSH i istniejących ścisłych bramkach. Wymaga **osobnej, konkretnej zgody użytkownika** przed wykonaniem. Nie publikować identyfikatora, digestu ani tokenu autoryzacji planu w publicznym repo; szczegóły należą wyłącznie do prywatnego dialogu i HA.
- Nawet wynik `archive_content_candidate=parter` pozostanie **nieoperacyjny**: `physical_floor_confirmed=false`, `active_floor_confirmation=false`, `navigation_authorized=false`, `room_cleaning_authorized=false`. Nie zmieniać zainstalowanego `floor-bridge-control.py` ani automatycznie ustawiać `input_text.viomi_floor_status.a`.

## Dodatkowy warunek świeżego stanu HA przed klasyfikacją (07.12.2026)

- W testowym `observe_floor_identity.py` zauważono, że pierwotna funkcja `wrapper.docked()` przyjmuje ostatnią dostępną wartość encji bez sprawdzenia świeżości `last_reported`. Ze względu na wcześniejsze przełączanie stanów `idle` i `docked` wprowadzono dodatkową **obowiązkową** kontrolę `fc.docked(wrapper)` przed i po odczycie SSH.
- `fc.docked` pochodzi z **już zainstalowanego i hash-zweryfikowanego** `floor-bridge-control.py`: wymusza odczyt `homeassistant.update_entity`, sprawdza aktualny czas zgłoszenia i `docked`, firmware oraz mapę. Przy braku nowego raportu lub stanie `idle` test odmawia przed SSH. Nie wykonuje komend ruchu, zmian plików robota ani restartów.
- Dodano regresje sprawdzające dwie świeże próbki przy sukcesie oraz odmowę już na pierwszym nieaktualnym raporcie (w tym brak połączenia SSH).
- Wcześniejszy **nieuruchomiony** plan obserwacji archiwalnej kondygnacji bez tej dodatkowej kontroli został **zastąpiony** nowszym, przypiętym commitem i SHA-256 planem. Oba dotąd pozostają niewykonane; **nie uruchamiać starszego planu**. Dozwolony do kolejnego zatwierdzenia tylko **nowszy** plan z dodatkową bramką.
- Tak jak wcześniej, `archive_content_candidate` to jedynie **obserwacja zawartości archiwum**, a nie fizyczne potwierdzenie piętra ani zgoda na nawigację. Przed jakąkolwiek instalacją lub wykonaniem wymagane jest nowe, konkretne zatwierdzenie użytkownika. Nie ruszono produkcyjnego Floor Control.

## Zatwierdzony test rozpoznania kandydata parteru (07.12.2026)

- Na konkretną, jednorazową zgodę użytkownika wykonano przez Maintenance Bridge v4 dokładnie plan `observe_floor_identity.py` z wersji mającej obowiązkowe świeże kontrole `fc.docked(wrapper)` przed i po SSH. Stan planu `done`, `returncode=0`, `outcome=completed`, bez błędów i ucięcia raportu. **Oba** wymuszone świeże odczyty HA przeszły, każdy przy `docked` i wieku raportu `0.0 s`. Dwa natywne odczyty SSH były zgodne.
- Raport zwrócił `archive_content_candidate=parter` przy **dwóch zweryfikowanych archiwach**. Dla parteru identyczne były ID, katalog map, osadzona siatka oraz pełne stałe sekcje zrekonstruowanego schematu `CSchemeData v1`. Zmieniła się sekcja `two_poses` (nie rozstrzygnięto, czy jedna pozycja czy obie). Piętro nie pasuje ani ID, ani katalogiem, ani siatką schematu.
- Zgłoszona niezależnie niespójność aktualnego checkpointu pozostała niezmieniona: `scheme_vs_finished_changed_cells=9965`, `scheme_vs_finished_same_cells=false`, kompletna para `unfinished_*`. Raport nadal ma `checkpoint_qualified_for_navigation=false`, `physical_floor_confirmed=false`, `active_floor_confirmation=false`, `navigation_authorized=false`, `restore_authorized=false` i `room_cleaning_authorized=false`.
- Potwierdzono `robot_commands=0`, `robot_file_writes=0`, `ha_config_writes=0`. Zdalny plan **został zużyty**; nie uruchamiać go ponownie. Nie zmieniano `input_text.viomi_floor_status`, struktury map, logiki Floor Control ani ograniczeń pokojów/stref.
- **Wniosek:** archiwalna tożsamość bieżącego zestawu mapy wskazuje jednoznacznie parter; natomiast fizyczna lokalizacja i spójność live checkpointu wymagają odrębnego potwierdzenia, zanim możliwe będą komendy nawigacyjne. Nie wolno zamieniać tego wyniku obserwacyjnego w stan aktywnej kondygnacji.

Dalszy krok: dodać do repo bezpieczny, wyłącznie informacyjny kontrakt wyświetlania „Archiwalny kandydat: parter / mapa wymaga przeglądu”, z kontrolą świeżości raportu i bez powiązania z obsługą nawigacji. Wszelkie instalacje w HA wymagają osobnej konkretnej zgody; sam kod pozostaje w PR #2.

## Interfejs archiwalnego kandydata — kod przygotowany, HA niezmienione (07.12.2026)

- Dodano `archival-floor-advisory-ui.js` jako **nieinstalowany**, czysty moduł formatowania do przyszłego GUI. Wyświetla wyłącznie `Archiwalny kandydat: parter/piętro` i komunikat o różnicy SLAM oraz zablokowanym sprzątaniu; nigdy nie wyznacza aktywnego piętra i nie wyzwala akcji robota. Gdy raport jest nieobecny, niekompletny, sprzeczny albo starszy niż **180 s**, wynik to **niezatwierdzona mapa**, a nie przestarzałe „aktywny parter”.
- W nowej wersji (tylko w GitHub) `observe_floor_identity.py` drukuje `observed_at_epoch` na końcu poprawnego porównania, aby nie pomylić historycznego wyniku z aktualną sytuacją. **Ważne:** wcześniej zatwierdzony i wykonany na HA plan miał starszy przypięty kod **bez tego pola**. Jego wyniku **nie można** wkleić do nowego statusu jako świeżego, bo formatter odmówi. Potrzebny będzie osobny, nowy wykonany plan i prywatna, kontrolowana droga dostarczenia danych do GUI.
- JS waliduje wszystkie pola bezpieczeństwa raportu, dokładnie dwa różne archiwa, jednoznacznego kandydata, rozpoznaną niespójność SLAM i brak flag sterowania; wymusza stałe, niepodatne na HTML injection komunikaty. `activeFloor=null`, `canNavigate=false`, `canCleanRooms=false`, `canRestore=false` w każdym przypadku.
- Testy `test_archival_floor_advisory.cjs` i sprawdzanie składni Node zostały dodane do prawdziwego workflow. Pierwsze uruchomienie testów ujawniło **niespójny sztuczny przypadek piętra** (złączony z nadal dodatnimi warunkami statycznymi parteru); rygorystyczny renderer słusznie odmawiał. Skorygowano sztuczne dane do faktycznie wykluczających parter i dodano regresję dla ukrytego konfliktu podwójnego dopasowania.
- GUI **nie zostało jeszcze zintegrowane z kartą HA**; nie przygotowano automatycznego pollingu ani zapisu prywatnego statusu. Dalsze wdrożenie wymaga osobnego zatwierdzenia konkretnego, możliwego do wycofania zestawu zmian, bez ingerencji w produkcyjny Floor Control. Szczegóły: [FLOOR-IDENTITY-ADVISORY.md](FLOOR-IDENTITY-ADVISORY.md).

## Dodatkowy panel w HA — MQTT sensor zarejestrowany, panel przygotowany (07.12.2026)

- Na zlecenie właściciela `rob` sprawdzono dokładny SHA-256 **zainstalowanej karty V2** (`065e22f6…`) i mostka Floor Control (bez zmian) poprzez **dozwolone, tylko odczytowe** diagnostyki Maintenance Bridge. Nie wykryto aktualnego wdrożenia panelu V3 lub nowej archiwalnej etykiety.
- W rzeczywistym Home Assistant za pośrednictwem **natywnej akcji `mqtt.publish`** zarejestrowano jedną nową **encję diagnostyczną** `sensor.viomi_archiwalny_kandydat_mapy`, potwierdzoną w HA. Discovery ma retencję tylko konfiguracji, oddzielne tematy stanu i atrybutów, `expire_after=180` s, **brak command_topic**. Stan po utworzeniu **`unavailable`**, ponieważ celowo nie sfałszowano świeżości wcześniejszego wyniku z robota. Nie zmieniono Floor Control, map ani działania robota.
- Dodano `mqtt_floor_advisory.py` (ścisła minimalizacja wiadomości, odmowa przy obcych polach, nieświeżości, konfliktach archiwów lub flagach działań) oraz `publish_archival_floor.py` (zatwierdzony jednorazowy odczyt 2× SSH → **wyłącznie po sukcesie** 2 publikacje MQTT: nierejestrowane w brokerze atrybuty i neutralny stan). **Nie zainstalowano harmonogramu ani nie wykonano tego wydawcy**.
- Dodano odrębną, odczytową sekcję GUI jako `patch_archival_advisory_card.py` oraz oryginalny `archival-floor-advisory-ui.js` dołączany przez deterministyczny `archival_floor_formatter_bundle.py`. Chroniony SHA instalator `install_archival_advisory_ui.py` dodaje suffix do **dokładnie znanej karty V2**, robi prywatny backup pliku i URL Lovelace, zmienia je atomowo i przy niepowodzeniu przywraca. `rollback_archival_advisory_ui.py` obsługuje jawne wycofanie tylko przy zgodności SHA i ID/URL.
- Testy obejmują parser UI, wygasanie wyników, odmowę przy cudzych prawach do nawigacji, sztuczny rendering karty bez przycisków/akcji, bezpieczne usunięcie panelu, kanał MQTT i testy instalacji/rollbacku. Workflow ma prawdziwe joby Python/Node. Dokumentacja: [ARCHIVE-ADVISORY-HA-INSTALL.md](ARCHIVE-ADVISORY-HA-INSTALL.md).
- W Maintenance Bridge **przygotowano dokładne, jednozadaniowe plany** dla instalacji samej karty oraz oddzielnie jednorazowego odczytu i publikacji wyniku. Oba mają stan `prepared` i **NIE zostały wykonane**. Ich uruchomienie wymaga **oddzielnej zgody na konkretne ID i digest każdego planu**. Po zgodzie wykonać najpierw instalację z weryfikacją, a dopiero następnie jednorazowe odświeżenie statusu. Szczegóły planów należą do prywatnej rozmowy, a nie do publicznego repo.
- **Nie ma automatycznego odświeżania SSH**; wyniki będą wygasały po 180 sekundach. Ewentualny cykliczny nadzór potrzebuje odrębnego projektu i zgody. To nie powoduje zmiany aktywnej kondygnacji ani odblokowania pokojów.

Wycofanie samej nowej encji MQTT: opublikowanie pustego, zachowanego komunikatu na własny temat konfiguracji `homeassistant/sensor/viomi_v8_archival_observation_v1/config`. Nie usuwa to innych urządzeń MQTT. Wycofanie karty jest osobnym, SHA-guarded procesem bez restartu HA Core.

## Zablokowane wykonanie instalacji panelu MQTT (07.12.2026)

- Właściciel zatwierdził **dwa odrębne, ściśle określone plany Maintenance Bridge v4** w sekwencji: najpierw instalacja karty, dopiero po jej pozytywnej weryfikacji jednorazowa publikacja odczytu MQTT. Poprzedzający uruchomienie `inspect_exec` potwierdził poprawne i identyczne digesty oraz `prepared` dla obu.
- Próba `run_exec` **wyłącznie pierwszego** planu `install_archival_advisory_ui.py` została **zablokowana przez zabezpieczenia narzędzia OpenAI przed wykonaniem**. Nie otrzymano wyniku instalatora, backupu ani potwierdzenia aktualizacji Lovelace. Zgodnie z zatwierdzoną sekwencją **nie wywołano `run_exec` drugiego planu `publish_archival_floor.py`**. Nie stosowano alternatywnej metody ominięcia blokady.
- Odczytowe `inspect_exec` po odmowie wykazało, że **oba plany nadal mają stan `prepared`**, nie `done`. Dodatkowe wyłącznie odczytowe sprawdzenie plików HA: SHA-256 karty `/config/www/viomi/viomi-room-map.js` **pozostał taki sam** jak przed próbą (`065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08`); SHA-256 `floor-bridge.py` także bez zmian. Katalog projektu nie zawiera nowego backupu `archive-advisory-backup-*`.
- Lokalny stan HA o **20:07 CET**: `vacuum.viomi_v8_local=docked`, ładowanie włączone, bateria 100%; `sensor.viomi_archiwalny_kandydat_mapy=unavailable`, brak świeżej kandydatury; `input_text.viomi_floor_status` nadal nie potwierdza aktywnego piętra (`a=""`, `r=1`, `b=0`, `p=0`).
- **Wniosek:** bezpieczny kanał MQTT Discovery został wcześniej zarejestrowany, lecz **nowy panel nie został zainstalowany**, a **wynik nie został opublikowany**. Zablokowanego wykonania nie obchodzić innym kanałem. Zawartość repo, testy i rollback pozostają przygotowane do legalnie dopuszczonego procesu wdrożeniowego.


## Zablokowany wykonawca a bezpieczna natywna karta Markdown (07.12.2026)

- Na prośbę „odblokuj / dalej” sprawdzono uprawnienia połączenia Home Assistant. Połączenie miało już **pełny tryb uprawnień użytkownika**, mimo to wcześniejsza akcja `run_exec` instalatora została odrzucona przez **niezależne zabezpieczenia wykonania narzędzia OpenAI**. Nie zwiększano uprawnień; nie ponawiano blokowanego zadania ani nie przenoszono go do innego narzędzia.
- Sprawdzono publiczną dokumentację Home Assistant: oficjalny typ karty `markdown` ma wspierane szablony Jinja w `content`. To pozwala bez dodawania własnego JavaScriptu wyświetlać stan już zarejestrowanego `sensor.viomi_archiwalny_kandydat_mapy`.
- Utworzono [`archival-floor-standard-markdown-card.yaml`](archival-floor-standard-markdown-card.yaml), gotową, **nieinteraktywną** konfigurację do dodania jako **osobna** karta z interfejsu dashboardu. Nie zawiera komend, własnego JavaScriptu, akcji kliknięcia ani dostępu SSH. Tylko czyta sensor MQTT, `input_text.viomi_floor_status` i lokalny stan Viomi.
- Warunki `Archiwalny kandydat: parter/piętro`: aktualny raport nie starszy niż 180s, dwa odrębne archiwa, jednoznaczne statyczne dopasowanie, brak wszystkich flag uprawnienia do nawigacji, `docked`, Floor Control `a=""`, `r=1`, `b=0`, `p=0`. Każdy brak warunku pokazuje `Mapa niezatwierdzona` — również przy starym/znikającym MQTT.
- **Testy wykonane na rzeczywistym silniku Jinja podłączonego HA:** prawdziwy `unavailable` oraz pięć **syntetycznych, tylko testowych** scenariuszy: świeży `parter` → komunikat informacyjny; stary raport, sprzeczny drugi kandydat, aktywnie potwierdzona mapa, robot poza dokiem → `Mapa niezatwierdzona`. Każdy wynik zgodny z oczekiwanym. Nie publikowano sztucznych danych MQTT. Dodano statyczne testy regresji w prawdziwym workflow CI.
- Obecne połączenie HA nie udostępnia obsługiwanej usługi edycji kart dashboardu. Zatem sama konfiguracja jest przygotowana w GitHub, lecz **karta nie została jeszcze dodana do GUI**. Wymaga działania użytkownika przez edytor dashboardu HA, bez wykonywania zablokowanego instalatora.
- Nie wykonano warunkowo zatwierdzonego wcześniej planu SSH→MQTT, bo uzależniono go od udanej instalacji zablokowanego panelu. Nowy sensor MQTT nadal jest `unavailable`, nie jest źródłem potwierdzonego bieżącego piętra. Nie ruszono map, Floor Control ani stanu robota.
- Dokumentacja operacyjna: [`ARCHIVE-ADVISORY-STANDARD-CARD.md`](ARCHIVE-ADVISORY-STANDARD-CARD.md); oficjalne źródło HA: https://www.home-assistant.io/dashboards/markdown/.

## Natywny instalator Markdown do samodzielnego uruchomienia (07.12.2026)

- Na wyraźną prośbę użytkownika „podaj jako skrypt z GitHuba do wykonania” przygotowano **jeden samodzielny plik Python stdlib** `install_standard_markdown_dashboard.py` (bez zależności pip, bez własnego JS), który korzysta z **oficjalnego** Home Assistant WebSocket API `lovelace/config` i `lovelace/config/save`.
- Domyślne wykonanie jest wyłącznie odczytowym `dry_run`. Po `--apply` skrypt znajduje jednoznaczny widok zawierający `vacuum.viomi_v8_local`, dodaje **nową, oddzielną zakładkę** `Viomi — archiwum` z oryginalną kartą `markdown` oraz zachowuje wszystkie istniejące widoki. W razie kolizji kilku dashboardów, aktywnego trybu strategy, zajętej ścieżki zakładki lub nieoczekiwanej zmiany w międzyczasie przerywa bez zmiany HA.
- Skrypt zabezpiecza przed nadpisaniem cudzej edycji: przed zapisem ponownie odczytuje cały dashboard, tworzy pełną prywatną kopię z uprawnieniami `0600` i weryfikuje zapis z HA. `--rollback NAZWA_BACKUPU.json` przywraca tylko, gdy dashboard nadal zgadza się z postacią utworzoną przez konkretny instalator.
- Weryfikacja kodu: zawartość karty jest dosłownie wbudowana z `archival-floor-standard-markdown-card.yaml`. Utworzono `test_install_standard_markdown_dashboard.py` z symulacją identyfikacji, aliasowania domyślnego dashboardu 2026, trybu dry run, dodania zakładki, cofnięcia, konfliktu i idempotencji. Testy są dopięte do GitHub workflow; w chwili powstania tej notatki **nowy commit nie otrzymał jeszcze rezultatu GitHub Actions**, więc nie wolno obiecywać pomyślnego CI.
- Polecenie i kontrolna suma SHA-256 dla **jednego przypiętego commitu**, do świadomego uruchomienia w Advanced SSH & Web Terminal: [RUN-MARKDOWN-DASHBOARD-INSTALLER.md](RUN-MARKDOWN-DASHBOARD-INSTALLER.md). Tego skryptu **nie wykonano** na prawdziwym HA w tej rozmowie.
- To **nie jest** ponowienie wcześniej zablokowanego wykonania modyfikującego JS. Skrypt nie uruchamia `install_archival_advisory_ui.py`, nie modyfikuje źródłowej karty Viomi, nie wykonuje SSH do robota ani komend urządzenia. Jedyna operacja zapisu to oficjalne dodanie nowej zakładki dashboardu przez właściciela.
- Sensor `sensor.viomi_archiwalny_kandydat_mapy` nadal wymaga osobnego, świeżego odczytu; karta na początku poprawnie pokaże `Mapa niezatwierdzona`. Nie fałszować czasu historycznej obserwacji.

## Natywna zakładka Markdown — wykonana przez właściciela (08.12.2026)

- Właściciel samodzielnie uruchomił w Advanced SSH & Web Terminal dokładnie wersjonowany skrypt `install_standard_markdown_dashboard.py` z SHA-256 `e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b` (pobrany z commitu `67f312e5268e4e5c6a99f30cf2a6f3c70db77860`). W terminalu `sha256sum -c` zwrócił `OK`.
- Najpierw raport `dry_run`: jednoznaczny dashboard `lovelace`, widok `Odkurzacz`, plan `would_add` bez zapisów. Następnie `--apply`: `result=installed`, `dashboard_change_applied=true`, nowa osobna zakładka `viomi-archiwum`, `original_dashboard_unchanged_except_new_tab=true`. Ta operacja dotyczy standardowego Lovelace Markdown, nie modyfikuje niestandardowego skryptu JS ani map robota.
- Skrypt zgłosił backup `viomi-markdown-1796713344-fffbef1bbade.json`. Model niezależnie **potwierdził obecność backupu** przez odczytowe `stat` w HA: `/config/viomi-map-manager/markdown-dashboard-backups/`, plik 123232 bajty, jeden hardlink, uprawnienia `0600`, data modyfikacji 08.12.2026 ok. 08:02 CET. Nie otwierano poufnej zawartości dashboardu.
- Niezależny odczytowy `sha256sum` potwierdził, że oryginalna karta `/config/www/viomi/viomi-room-map.js` **wciąż ma SHA** `065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08` — oryginalny V2 bez nadpisywania. Raport instalatora potwierdza zapis nowego widoku i odczytową weryfikację przez WebSocket; model nie wykonywał ponownego własnego zapisu.
- O 08:03 CET 08.12.2026 lokalny HA wskazywał `vacuum.viomi_v8_local=docked`, ładowanie włączone, 100% baterii; `sensor.viomi_archiwalny_kandydat_mapy=unavailable`; Floor Control nadal `a=""`, `r=1`, `b=0`, `p=0`. Zatem nowa zakładka początkowo prawidłowo wyświetla „Mapa niezatwierdzona”.
- **Nie publikowano** historycznego wyniku jako świeżego, nie wykonano zablokowanego instalatora własnego JS ani uprzednio warunkowo zatwierdzonego planu `publish_archival_floor.py` (jego poprzednia zgoda dotyczyła innego, niewykonanego planu instalacyjnego). Dalszy świeży audyt+MQTT wymaga osobnego, aktualnego zatwierdzenia, bez naruszania blokad nawigacyjnych.
- Aby otworzyć zakładkę, użyj dashboardu `lovelace`, widoku `viomi-archiwum`. Ewentualne wycofanie: zatwierdzony lokalny skrypt z `--rollback viomi-markdown-1796713344-fffbef1bbade.json` (tylko gdy nikt później nie zmienił całego dashboardu).

