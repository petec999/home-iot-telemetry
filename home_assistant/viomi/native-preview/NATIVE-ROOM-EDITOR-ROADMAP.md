# Viomi V8: natywny edytor pomieszczeń dla wszystkich obsługiwanych map

Status: **wymaganie i kontrakt techniczny, nie wdrożona funkcjonalność**.

**Cel właściciela (09.12.2026):** podział, łączenie i zmiana nazw mają
modyfikować **natywne pomieszczenia na istniejącej mapie robota**,
a nie tylko wizualne warstwy HA, diagnostyczne maski K/U czy strefy sprzątania.
Po wczytaniu kolejnej, obsługiwanej mapy ta sama funkcjonalność ma działać
bez przepisywania kodu pod inną kondygnację, identyfikator pokoju lub obraz.

## Obowiązkowa ogólność

- **Bez hardcode** kondygnacji, K11, „Kuchni”, liczby pokoi, współrzędnych
  i aktualnie zapisanych map. Każda nowo załadowana, zgodna mapa jest
  automatycznie rozpoznawana i otrzymuje osobny model oraz projekt zmian.
- Identyfikacja po: tożsamości urządzenia, adapterze firmware, natywnym
  map ID, hashu siatki, hashu schematu oraz odpowiadającej listy map
  i wersjach formatów. Same nazwy „parter/piętro” albo K11 nie wystarczą.
- Operacje: split, merge, rename, undo; z nowym **natywnym ID pokoju**
  zidentyfikowanym w firmware, a nie sztucznym K/U z PNG.
- Zapis musi dawać trwały rezultat także bez Home Assistant, po restarcie
  urządzenia i ponownym załadowaniu tej samej mapy.
- Nowa lub zmieniona baza mapy nigdy nie dostaje automatycznie zmian
  poprzedniej mapy. Różnica hashy/formatów oznacza konflikt.
- Format, który rozumiemy tylko częściowo, może mieć wyłącznie
  tryb odczytu. Nigdy nie pokazuj przycisku „Zapisz w robocie”, dopóki
  nie ma sprawdzonej i bezpiecznej drogi zapisu natywnego.

## Przepływ dla dowolnej przyszłej obsługiwanej mapy

1. **Discovery** — lista rzeczywiście dostępnych map, ich tożsamości,
   stan aktywności, wersja firmware, pełny spójny snapshot.
   Nie utożsamiaj samych etykiet kondygnacji z aktualną mapą robota.
2. **Parse** — zdekodowanie natywnych definicji obszarów, pokojów,
   identyfikatorów, drzwi, kotwic, planów sprzątania i restrykcji.
   Wyraźne rozróżnienie między natywną semantyką a maską inferowaną.
3. **Edit** — dowolny istniejący pokój można wybrać i podzielić
   przez linię; zweryfikować spójność obu części, zachować resztę
   mapy oraz poprawnie przypisać obie natywne definicje i nowy ID.
   Merge i rename korzystają z identycznego adaptera.
4. **Preview/diff** — pokazać zmiany w rzeczywistych natywnych rekordach,
   pełne identity checks, bez pisania do urządzenia.
5. **Serialize** — dopiero po odtworzeniu pełnego obsługiwanego
   formatu przygotować spójny komplet plików. Wymaga bezstratnego
   no-op roundtrip (identyczne bajty) i niezależnej kontroli pól.
6. **Commit + recovery** — zablokowany przed konfliktem stan urządzenia,
   kompletna zweryfikowana kopia, transaction journal i odzyskiwanie.
   Nie zastępuj pojedynczego pliku scheme_data.info bez zgodnej listy.
   Każdy zapis wymaga osobnego, jawnego zatwierdzenia.
7. **Verify on device** — natywny odczyt musi pokazać dwa nowe pokoje
   i poprawne granice oraz przetrwać reload/restart.
   Test ruchu/sprzątania wymaga oddzielnej zgody i nadzoru.

## Co wiemy, a czego jeszcze nie

- Odtworzony z firmware 3.5.3_0017 parser native_mrpt.py rozumie
  CCustomerMapList v0, CCustomerPlan v0, CCleanRoom v0,
  CSchemeData v1 i CAreaGeneration v1 — **w odczycie**.
- Native CSchemeData zawiera siatkę SLAM, obszary/ściany/drzwi.
  CustomerMapList/CustomerPlan trzymają map IDs, pokoje oraz plany.
  Dokładny zapis nowego pokoju wymaga **spójnej aktualizacji**
  tych struktur; nie jest to podmiana bitmapy.
- Statyczna analiza firmware wykazała, że rozbieżność listy map
  z nazwami plików scheme_data.info może spowodować usunięcie schematu
  podczas uruchamiania. Wymagamy pełnego backupu i transakcji.
- Dotychczasowy same-map replay i Floor Control nie dowodzą, że
  firmware zaakceptuje strukturalnie zmodyfikowany zestaw z nowym pokojem.
- Zweryfikowany projekt K11 → K11 + Kuchnia (4657/2559 pikseli)
  jest **wyłącznie diagnostyczny**; nie dowodzi natywnej edycji.
- Installer obszarów użytkownika w domowej integracji HA nie jest
  natywnym edytorem firmware.

## Postęp implementacji — 09.12.2026 (offline; bez zapisu do robota)

Nie jest to kolejna wersja wizualnego edytora. Powstały osobne moduły
dla NATYWNYCH struktur V8 3.5.3_0017, w katalogu native-editor:

- customer_map_codec.py — niezależny parser + serializer CCustomerMapList
  v0 z CCustomerPlan, CCleanRoom, CRoomCleanPlan, CCleanVirwall i pozami
  CRobotPose2D. Zachowuje dosłownie surowe bajty nazw i bitowe reprezentacje
  float32/float64, także ujemne zero i mieszane wersje CPose2D.
  Weryfikacja: parse -> encode -> porównanie pełnych bajtów -> reparse.
- native_area_codec.py — parser + serializer kontenera CAreaGeneration v1;
  zachowuje anchor, 3 listy poz, potencjalne drzwi, dwie tablice liczb i
  wszystkie 5-bajtowe rekordy komórek. Znaczenie flag i ID pozostaje
  NIEZWERYFIKOWANE.
- native_scheme_container.py — parser + serializer kontenera CSchemeData v1,
  ponownie budujący kolekcję natywnych obszarów z powyższych rekordów.
  Grid MRPT, pozy i ściany/drzwi są nadal zachowywane jako walidowane
  surowe segmenty, NIE w pełni niezależnie serializowane.
- native_map_catalogue.py — rozpoznaje dowolną liczbę zgodnych map ze
  skojarzonych rekordów i plików scheme_data.info<map-id>, porównuje
  katalog z przypiętym drugim parserem MRPT, identyfikuje mapy po ID
  i SHA źródłowych struktur, wykrywa zniknięcie schematu, osierocony
  plik, rozbieżność liczby obszarów i niespójny aktywny grid.
  Żadne „parter”, „piętro”, K11 ani „Kuchnia” nie są zakodowane w tej logice.
- audit_saved_native_codec.py — prywatny, ściśle read-only audyt
  rzeczywistych archiwów zapisanych w HA, z kontrolą SHA wzorcowego
  dekodera i raportem WYŁĄCZNIE booleans/liczników, bez map ID, nazw,
  współrzędnych i prywatnych hashy.

Testy GitHub CI uruchamiają syntetyczne wiele-map/wiele-pokoi,
w tym niezależnie utworzone struktury MRPT z rekordami CAreaGeneration,
a następnie prawdziwy przypięty parser publiczny (SHA-256 w workflow).
Testują dokładność bajtów, ujemne zero, nieznane bajty nazw,
niespójność schematów i odmowę błędnych wejść.

**Interpretacja:** jest dowód roundtrip *na syntetycznych zgodnych danych*.
Nie ma jeszcze dowodu odtworzenia identycznych bajtów na rzeczywistych
archiwach Viomi użytkownika, nie rozumiemy semantyki tworzenia nowego ID
i nie mamy kwalifikowanego writer/reimport na robocie. Nadal:
native_room_write_supported = false.

Przygotowany odczyt na prawdziwych zapisanych archiwach parter/piętro:
plan HA 04247780281f42ac8c8c88657b3617fa, zgoda
EXECUTE:5f32b1679386191f. Samo PRZYGOTOWANIE planu nie uruchamia kodu;
wykonanie wymaga oddzielnej zgody właściciela. Żadna modyfikacja
/robot/write została na tym etapie nie wykonana.

## Weryfikacja rzeczywistych archiwów — 09.12.2026

**PASS — tylko do odczytu**, zatwierdzony audyt
audit_saved_native_codec.py, plan 04247780281f42ac8c8c88657b3617fa,
uruchomiony na dwóch wcześniej zweryfikowanych archiwach z HA.

- Obie kopie map (parter, pietro) poprawnie odczytane przez
  rekonstruowany parser natywnego V8 3.5.3_0017.
- Dla obu archiwów CCustomerMapList v0 oraz kontener CSchemeData v1
  (z osadzonymi strukturami CAreaGeneration v1) po odczytaniu i
  niezależnym zapisaniu w pamięci dają **identyczne bajty**.
- Obie kopie zawierają po jednej rozpoznanej natywnej mapie;
  liczby natywnych pokojów i natywnych obszarów są zgodne.
  **Nie publikujemy rzeczywistych identyfikatorów, hashy, nazw,
  współrzędnych ani prywatnych plików mapy**.
- Return code: 0. all_floors_byte_exact=true,
  existing_files_modified=false, robot_accessed=false,
  robot_commands=0, native_room_write_supported=false.

Interpretacja: **pierwsza bramka rzeczywistego bezstratnego NO-OP
przeszła na obu istniejących archiwach**. Nie dowodzi to jeszcze
poprawności serializacji po zmianie liczby lub granic pokojów.
Nie ustaliliśmy semantyki powiązań CCleanRoom ↔ CAreaGeneration,
nowego natywnego ID ani zapisu/odczytu zmian w działającym firmware.
Dla nowo wczytanych map bezstratny test i kwalifikacja tożsamości
muszą być wykonywane od nowa, zamiast zakładać zgodność.

Kolejny etap: offline semantyczne mapowanie pokojów/obszarów/drzwi
i testy serializacji **zmodyfikowanego** zestawu na kopiach, bez
kontaktu z robotem. Nie uruchamiać zapisu map do robota do czasu
osobnej kwalifikacji i zgody.

## Postęp: korelacja pokoju i obszaru + kontrola zmiany wybranej mapy

Przygotowano nowe moduły w natywnym, **map-agnostic** backendzie,
bez hardcode K11/parter/piętro:

- native_room_binding.py: mapuje CCleanRoom.field_4 na drugie pole
  CAreaGeneration.two_uints (pierwsze pole jest obserwowanym indeksem
  obszaru), ale TYLKO jeśli wszystkie identyfikatory są unikalne, środki
  pokoi odpowiadają natywnym anchor poses z tolerancją 0.1 rozdzielczości
  siatki, a punkty kandydujących granic mają potwierdzenie w 5-bajtowych
  rekordach packed cells. Sprawdza też, czy plany czyszczenia odwołują się
  wyłącznie do znanych IDs — nie zakłada ich pełnej semantyki.
- audit_saved_room_binding.py: prywatny, wyłącznie read-only audyt
  powyższych relacji na archiwalnych mapach. Zwraca wyłącznie wyniki
  i sumaryczne liczby, bez nazw/koordynatów/natywnych room/map IDs.
- native_delta_guard.py: **symulacyjna** walidacja proponowanego podziału
  na dowolnej wybranej mapie. Sprawdza, że zmieniły się TYLKO katalog
  klienta i schemat wskazanej mapy. Wszystkie inne mapy są niezmienne
  bajtowo, grid SLAM, drzwi i restrykcje pozostają takie same, dwa
  docelowe pomieszczenia zachowują łącznie oryginalne rekordy graniczne,
  a każda jednostka ma spójne powiązanie room↔area i unikalny indeks.
  Odrzuca nieuprawnione zmiany w innym pokoju, zagubione komórki,
  kolizję ID i niespójny aktywny katalog. Nie konstruuje podziału,
  nie pisze plików, nie łączy się z robotem i NIE ogłasza urządzeniowego
  wsparcia dla nowego pokoju.

Testy na sztucznych mapach z różnymi liczbami pokojów oraz z celem
aktywnym i nieaktywnym przeszły w CI. Nie ustanawia to jeszcze semantyki
nowych pokoi w firmware i nie sprawdza skutecznego robotowego zapisu.

**Następna bramka z realnymi archiwami**: zatwierdzony przez właściciela
nowy odczyt read-only, przygotowany w bridge HA jako
execution  eb9d92b85f2f44efb79cc6c901160ef4
(approval  EXECUTE:33ed7108b6906d92).
Plan WYKONANY po zatwierdzeniu właściciela (09.12.2026), returncode 0.
Korelacja pokoju i obszaru potwierdzona na obu archiwach: **8/8**
(3 parter, 5 piętro), wszystkie punkty odniesienia zgodne, granice
1352/1415 punktów, 4/8 kandydackich rekordów drzwi.
Bez odczytu danych prywatnych poza zaufanym środowiskiem HA, zmian plików
lub połączenia z robotem. Nie ustanawia to prawa do tworzenia nowych IDs
ani do interpretowania ścian/drzwi z inferowanych K/U.

## Postęp: droga natywnej edycji przez komendę firmware

**09.12.2026 — nowa ścieżka badawcza, najpierw tylko offline.**
Zamiast zakładać konieczność nadpisywania CSchemeData, sprawdzamy
czy robot sam potrafi *native split / merge / rename* przez stary
protokół MiIO. Zidentyfikowane publiczne źródła:

- W archiwalnym przechwyceniu Viomi V7 istnieje mutująca komenda
  arrange_room z parametrami split/merge i rename_room jako osobna
  operacja. Valetudo realizuje te same operacje w generycznej klasie
  ViomiMapSegmentEditCapability. Są różnice w nazwach parametrów
  (mapID/roomID vs mapId/roomId).
- Publiczna lista komend dla viomi.vacuum.v8 również wymienia
  arrange_room i rename_room. Jest to **poszlaka**, nie sprawdzona
  odpowiedź tej konkretnej jednostki.
- MIoT v8 nie deklaruje odpowiadających natywnych akcji w usługach;
  opisy nowszych modeli Viomi mogą nie obowiązywać na 3.5.3_0017.
- Na V8 nie potwierdzono poprawnej wersji wire schema, rzeczywistego
  map ID i jego relacji do zapisanych MRPT customer plans, ani
  układu współrzędnych linii w stosunku do archiwalnego PNG.
- Brak odczytu pakietu Mi Home v8 (publiczny katalog jedynie
  potwierdza wpis; brak zweryfikowanych bajtów tego archiwum).

Nowe pliki:

- native_door_evidence.py i audit_saved_door_evidence.py — bezpieczny
  odczyt wyłącznie statystycznych korelacji natywnych drzwi bez
  publikacji geometrii i bez uznawania korelacji za semantykę.
- native_split_rpc_preview.py — prywatny, **NIEWYSYŁAJĄCY**
  podgląd dwóch historycznych wariantów arrange_room, wiązany
  z konkretnym SHA natywnej mapy, faktycznym ID pokoju i dwoma
  punktami oryginalnej, zweryfikowanej natywnej granicy.
  Nigdy nie przyjmuje dowolnych współrzędnych PNG ani nie
  daje uprawnienia do robotowych komend.
- probe_stock_room_rpc.py — specjalny statyczny skaner odzyskanego
  z oficjalnego firmware RobotApp i everest-server, szukający
  *dokładnych* nazw metod i pól. Skanuje tylko istniejący obraz
  offline, nie wykonuje vendor ELF, nie łączy się z robotem ani
  nie wypisuje prywatnych ścieżek/identyfikatorów. Samo
  znalezienie stringu nadal **NIE** dowodzi wykonującego handlera.

Ustalono plan do wykonania tylko po oddzielnej zgodzie właściciela:
HA bridge execution dcc08d59ed4f442f97c82107e1de4ed2,
approval EXECUTE:c5d9cfc4fd82b742. Stan: PRZYGOTOWANY, nie uruchomiony.
Celem jest odczyt publicznych nazw komend w lokalnie
przechowywanym oficjalnym firmware V8, nie interakcja z robotem.

Szczegóły i linki do źródeł: [ROOM-RPC-RESEARCH.md](native-editor/ROOM-RPC-RESEARCH.md).

## 09.12.2026 — potwierdzenie obecności room RPC w V8 i tracing ARM

Oddzielnie zatwierdzony statyczny audyt prawdziwego obrazu stock
3.5.3_0017 zwrócił PASS. RobotApp zawiera dokładne, zakończone NUL
nazwy arrange_room, rename_room i pola pointArr, roomArr, mapID, roomID.
W everest-server nie zaobserwowano tych samych nazw w analizowanych
binariach. Jest to **dowód stringów**, nie jeszcze zweryfikowany
łańcuch wywołań ani kontrakt poprawnego żądania.

Wdrożono offline trace_stock_room_dispatch.py. Parser rozpoznaje
wyłącznie ograniczony ELF32 little-endian ARM, mapuje adresy PT_LOAD,
symbole funkcji oraz odwołania do metod przez 32-bitowe wskaźniki,
PC-relative A32 LDR i sąsiednie bezpośrednie BL. Testy niezależnie
zbudowanego ELF ARM przechodzą w GH Actions. Analiza jest tylko do
odczytu wcześniej zachowanego stock firmware, bez wykonania jego kodu,
bez dostępu do robota, bez edycji map lub plików HA.

Plan a909b4e5db184fb3bdf994d4a7283028 wykonano po zgodzie:
oba binaria najpierw zostały odrzucone jako unsupported_elf_shape,
przy błędnym returncode 0. Naprawiono analizator.

**Poprawiony plan ee3a0ef3ba5a4bd28f4a9d1a9b05f558
(EXECUTE:664dd96af0300943) WYKONANY po osobnej zgodzie**.
Returncode 0, faktycznie przeanalizowane 2/2 ELF32 ARM, 1 obraz.
RobotApp zawiera exact NUL arrange_room, rename_room oraz
mapID, roomID, pointArr, roomArr. everest-server nie zawiera
tych nazw. Odwołań przez proste wskaźniki i A32 PC-relative LDR:
0, symboli funkcji: 0. **Nie potwierdzono żadnego parsera RPC**.

Możliwe alternatywne ścieżki do dalszego statycznego badania
(adresy relatywne, GOT, Thumb, MOVW/MOVT i pośrednie wywołania)
są HIPOTEZAMI, nie ustalonym faktem. Tę analizę trzeba wykonać
oddzielnie, nie na działającym odkurzaczu.
Wszystkie przebiegi były tylko do odczytu, bez komend do robota.
Nie wolno wysyłać RPC ani zapisywać map na podstawie samych nazw.

Badania i źródła: [ROOM-RPC-RESEARCH.md](native-editor/ROOM-RPC-RESEARCH.md).

## 09.12.2026 — faktyczny ARM xref audyt i jego naprawa

Zatwierdzony read-only przebieg planu
a909b4e5db184fb3bdf994d4a7283028 wykrył zapisany obraz stock
firmware, ale oba binaria zwróciły unsupported_elf_shape i **żadne
nie zostało rzeczywiście przeanalizowane** (elf_programs_inspected=0).
Otrzymany returncode 0 był błędem raportowania. Nie należy go
interpretować jako PASS analizy ARM lub dowód braku handlera.

Narzędzie poprawiono: obsługa nagłówków stripped ELF32 bez sekcji,
bezpieczne enum przyczyn odmowy, jawna klasa/architektura ELF
i kod zakończenia 2, jeżeli liczba przeanalizowanych ELF nadal wynosi 0.
Testy syntetyczne przeszły. Nowy, wyłącznie statyczny plan odczytu
**przygotowany, niewykonany**:
ee3a0ef3ba5a4bd28f4a9d1a9b05f558
(approval EXECUTE:664dd96af0300943).
Do uruchomienia wymaga osobnego zatwierdzenia właściciela.
Nadal zero komend do robota i zero zmian jego map.

## 09.12.2026 — mapa poleceń Viomi V8: rzeczywisty dispatcher i pola parsera

Po zrealizowaniu wcześniejszych read-only analiz w oficjalnym stock
3.5.3_0017, na prawdziwym ELF RobotApp potwierdzono:

- Jednoznaczne A32 MOVW/MOVT referencje do nazwy arrange_room
  (0x3853b0), rename_room (0x3853f0), a także mapID, roomID,
  type, lang, pointArr i roomArr.
- Identyczny wzorzec dyspozycji jak niezależnie zbadany map_plan:
  porównanie nazwy przez tę samą wewnętrzną funkcję i osobny BL do
  parsera. Kandydat arrange_room: BL 0x3853e0 -> 0x38a8e0;
  kandydat rename_room: BL 0x385420 -> 0x38b810.
- W obszarze wykonywalnym kandydackiego parsera arrange_room
  0x38a8e0..0x38b810: po jednym użyciu nazw mapID (+0x48),
  type (+0x60), roomID (+0x78), lang (+0x90),
  pointArr (+0x4e8), roomArr (+0x92c).
- Wszystkie sześć kluczy jest następnie odczytywanych przez **ten
  sam BL do 0x245690**, co niezależnie potwierdzono nowym audytem ARM.
  Jest to wspólna ścieżka dostępu do pól JSON, nie jeszcze dowód
  typów ich wartości lub działania polecenia.
- Ten sam ELF nie zawierał w rozpatrywanym schemacie
  wariantów mapId/roomId. Nie należy jednak uogólniać tego na
  inne wersje firmware.
- Wszystkie etapy zakończyły się bez zmian map i konfiguracji;
  robot_accessed=false, robot_commands=0.

**Ważna kwalifikacja:** jest to silnie potwierdzona statyczna ścieżka
nazwy polecenia do kodu parsera oraz jego kluczy JSON. NIE oznacza
jeszcze akceptacji przez działające V8, znajomości typów pól,
identyfikacji natywnej mapy, układu współrzędnych, operacji na
prawdziwych pokojach i utrwalania zmian.

W kodzie native_split_rpc_preview.py domyślną składnię prywatnej
symulacji przełączono na stock V8-0017 static keys z mapID/roomID.
Podgląd nie ma funkcji wysyłania RPC i nie upoważnia do robotowych
poleceń. Ciągle wymaga identycznego źródłowego SHA każdej mapy
i jej natywnie powiązanego CCleanRoom/CAreaGeneration. Testy PASS.

Dalsze prace: odtworzyć typy JSON i gałęzie type=0/1,
zweryfikować wymaganą tożsamość mapID i przeliczenie punktów
pointArr z natywnej siatki mapy. Dopiero po tych krokach
można osobno planować nadzorowany test sprzętowy z backupem
i oddzielną zgodą na mutujące polecenie.

Pełne ślady techniczne: [ROOM-RPC-RESEARCH.md](native-editor/ROOM-RPC-RESEARCH.md).

## 09.12.2026 — uniwersalny podział: od narysowanej linii do natywnej granicy

Dodano produkcyjnie izolowane, **OFFLINE / READ-ONLY** komponenty:
arm_room_value_flow.py, arm_room_parser_phases.py,
native_frame_registration.py oraz native_room_intent.py.
Wszystkie podlegają jednostkowym i regresyjnym testom GitHub Actions.

- Ostatni faktycznie przeprowadzony odczyt stock firmware:
  b114720c1beb4011aa8858163dc3e885 — PASS.
  W RobotApp pola scalar mapID/type/roomID/lang są odczytywane
  we wspólnym fragmencie, a ścieżki pointArr i roomArr mają tę samą
  początkową sekwencję BL do czterech helperów.
  Nie dowiedziono semantyki typu 0/1 ani vendor mapID/coordinate frame.
- arm_room_parser_phases.py kwalifikuje **oddzielne** bloki
  scalar validation, pointArr i roomArr zamiast przypisywać
  cały wspólny fragment błędnie do lang. Testy syntetyczne PASS.
  Próba wykonania nowego skanera na rzeczywistym obrazie firmware
  została **zablokowana przez kontrolę mostka**. Nie wykonano
  obejścia; test rzeczywisty tego modułu pozostaje niewykonany.
- native_frame_registration.py dopasowuje każdy nowy renderowany
  obraz mapy do natywnej siatki MRPT tylko przy >=4 zgodnych,
  źródłowo związanych punktach. Wspiera zmianę skali,
  translację, obrót i odbicie. Odrzuca niezgodne punkty
  kontrolne, zły SHA, deformację siatki i punkty poza mapą.
  Samo dostarczenie świadków przez kod wywołujący NIE jest
  dowodem ich autentycznego pochodzenia: wymagana osobna walidacja
  rzeczywistego źródła par ekran/natywny anchor.
- native_room_intent.py bierze dowolny wybrany native map ID i
  native CCleanRoom, a następnie weryfikuje tożsamość
  customer+scheme, CCleanRoom↔CAreaGeneration, native grid
  i dwa oddzielne dopasowania końców narysowanej linii do
  faktycznych kandydackich punktów granicznych tego pokoju.
  Odrzuca rozbieżne mapy, inny pokój, granice i duplikaty.
  Tworzy WYŁĄCZNIE PRYWATNĄ, NIEWYSYŁAJĄCĄ propozycję RPC
  z nazwami mapID/roomID potwierdzonymi statycznie w V8.
- Nie wykonano żadnej operacji nawigacji, sprzątania,
  firmware, zmian /config ani zapisu/odczytu robotowych map
  w ramach nowych narzędzi. Geometria użytkownika nie
  została dodana do publicznego GitHub.

**Następne bramki:** zweryfikować niezależnie pochodzenie
renderowanych punktów kalibracyjnych i dokładną ramkę współrzędnych
vendor pointArr; odtworzyć typy JSON i semantykę type; skorelować
mapID z natywną aktualnie załadowaną mapą; dopiero potem
opracować osobno zatwierdzany test sprzętowy z pełnym backupem
i odczytem nowych native CCleanRoom/CAreaGeneration.
Do tego czasu native_edit_supported pozostaje FALSE.

## Bramy jakościowe

- [x] Odczyt i kwalifikacja podstawowych natywnych snapshotów.
- [x] Prywatny diagnostyczny plan K11 + Kuchnia ze ścisłym SHA mapy.
- [ ] A: semantyka natywnych room IDs, granic, drzwi, kotwic i relacji
  z customer plans dla konkretnego adaptera firmware.
- [ ] B: bajtowo identyczny no-op native writer kompletu wspieranych
  plików, niezależny read/write/read i testy uszkodzeń.
- [ ] C: map-agnostic split/merge/rename i diff w natywnych rekordach,
  bez wpływu na pozostałe mapy i SLAM.
- [ ] D: bezpieczne, nadzorowane przywracanie/rollback i kwalifikacja
  rzeczywistego native write/read na urządzeniu.
- [ ] E: po wczytaniu dowolnej nowej obsługiwanej mapy GUI samodzielnie
  odnajduje pokoje, pozwala je edytować i potwierdza trwałość zmian.

**Do czasu E: brak pełnej natywnej edycji. Nie deklaruj gotowości
na podstawie działania wizualnego edytora lub testów sztucznych masek.**

Źródła: home_assistant/viomi/V8-map-restore-research.md;
tools/native_mrpt.py i tools/native_room_masks.py z publicznego
viomi-v8-local-map-manager; istniejący README edytora Viomi.
