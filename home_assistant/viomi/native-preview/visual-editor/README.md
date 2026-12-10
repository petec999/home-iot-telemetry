# Viomi V8 — wizualny edytor kopii map (MVP)

**Stan 09.12.2026:** w HA działa poprawiony edytor PNG-only (SHA-256 748ad81ef20c3b79b0f8a3850178050086d48b3950ccc4304d36fb1d1044509a), potwierdzony zrzutem GUI. **Nowa funkcja rozdzielania istniejących K/U (K11 → K11 + Kuchnia) jest wyłącznie w gałęzi projektu, nie zainstalowano jej w HA i nie wyeksportowano jeszcze prywatnej maski.**
Ten edytor jest nową, **osobną** kartą Lovelace; nie zastępuje działającego
`viomi-room-map.js`, jego V4 ani Floor Control.

## Co już można robić

- Otwierać archiwalne, podpisane prywatne PNG parteru i piętra z uwierzytelnionych Mediów HA.
- Rysować własne wielokątne *obszary wizualne* przez klikanie kolejnych punktów
  (minimum trzy), a następnie „Zamknij obrys”.
- Nadawać i zmieniać polskie nazwy swoich obrysów, wybierać obrys,
  przeciągać wierzchołki i usuwać go.
- Dzielić **jeden wypukły** obrys prostą wyznaczoną dwoma kliknięciami. Edytor
  odmawia podziału wklęsłych wielokątów albo linii, która nie dzieli obszaru.
  Po podziale powstają dwie niezależne nazwy z sufiksami A/B.
- Łączyć dwa obrysy logicznie w jeden podpisany rekord z kilkoma częściami;
  nie wykonuje to geometrycznej unii masek i nie tworzy nowej mapy nawigacyjnej.
- Umieścić własne wizualne nazwy K10/U1 w wybranym punkcie obrazu. Nie są
  to zweryfikowane, nowe pokoje sprzątania. Wbudowane napisy w PNG pozostają.
- Cofnąć/ponowić zmiany, wybrać wysokość edytowanej części obrazu (oddzielić
  mapę od tekstowej legendy), zapisać ustawienia lokalnie w przeglądarce,
  wyeksportować prywatny JSON i zaimportować go na tym samym lub innym urządzeniu.

## Odporność na podmianę i prywatność

Karta pobiera bezpośrednio dwa uwierzytelnione archiwalne PNG, których wyłącznie
dopuszczone nazwy są zapisane w kodzie. Wylicza SHA-256 z **rzeczywistych bajtów każdego PNG**
i wiąże osobne wizualne poprawki z parą `floor / image_sha256`. Nie
odczytuje indeksu `saved-map-gallery-v1.json` przez `/media/local`:
Home Assistant w tym miejscu obsługuje tylko pliki media (obrazy/audio/wideo),
natomiast JSON zwraca HTTP 404. Poprzedni kod błędnie próbował go pobierać,
powodując czerwony komunikat i powtarzanie ładowania.

Wizualny identyfikator obrazu **nie jest** ID natywnej mapy ani hashem siatki SLAM.
Nie potwierdza aktywnego piętra i nie daje prawa do nawigacji. Zmiana
zawartości PNG spowoduje inny identyfikator zapisanych poprawek; nie
przenosimy ich automatycznie na nowy obraz. Import poprawki z innego piętra
lub obrazu jest odrzucany. Dokumenty zawierają
`snapshot_only=true` i `navigation_actions_allowed=false`.
Nie ma automatycznego ponawiania na każdą aktualizację stanu HA:
po błędzie użytkownik może użyć przycisku „Ponów odczyt map”.

Pliki źródłowe JS w `/config/www` są publicznie dostępne dla osób
mających dostęp sieciowy do HA — zatem **nie zawierają** map, rzeczywistych nazw,
adresów, tokenów ani prywatnych współrzędnych. Mapy są pobierane wyłącznie
z `/media/local/viomi-native-preview/` przez uwierzytelniony
`media_source/resolve_media` i tylko dla dwóch dozwolonych plików PNG.
Prywatny JSON i dane zapisane w `localStorage` istnieją na komputerze/przeglądarce
użytkownika, **nie w istniejącym rejestrze HA**. Eksportu nie publikować
w repozytorium i nie udostępniać osobom trzecim. Dostęp innych skryptów
z tej samej przeglądarkowej domeny HA do `localStorage` pozostaje możliwy.

Edytor **nie** wysyła `vacuum.*`, `set_map`, MQTT, `shell_command`
ani żadnych zapisów do Floor Control. Same obrysy i nazwy nie nadają
uprawnień do sprzątania pokojów lub zmiany wirtualnych ścian. Nie modyfikuje
`parter.zip`, `pietro.zip`, schematu SLAM ani oryginalnego registry nazw.
W szczególności nie rozwiązuje jeszcze problemu niepotwierdzonej mapy aktywnej.

## Nowy tryb: podział istniejącego K11 na „K11” i „Kuchnia”

Dla parteru używamy faktycznej **diagnostycznej maski pikseli K11 z zapisanego
natywnego archiwum ZIP**, a nie narysowanego od zera wielokąta. Zaznaczona
przez użytkownika kreska pionowa na zrzucie rozdziela środkowo-lewą część
(K11) od prawej części (Kuchnia, wraz z jej górnym odgałęzieniem).
Samo zdjęcie nie podaje kalibracji pikseli do źródłowego PNG, więc w GUI
trzeba potwierdzić dokładne dwa końce linii na już wyświetlonej mapie;
nie wolno cicho stosować niezweryfikowanej transformacji zrzutu ekranu.

### Prywatny eksport maski (nie wykonano w HA)

Nowy skrypt export_native_masks.py (domyślnie dry-run; --apply wymaga
osobnego zatwierdzenia) robi wyłącznie odczyt zweryfikowanego
floor-control/parter.zip, porównuje *bajty* odtworzonego nazwanego obrazu z
istniejącym /media/viomi-native-preview/saved-parter-named.png, sprawdza
oryginalny rejestr nazw i wylicza etykiety K/U. Jako **NOWY** plik prywatny,
nigdy nadpisywany, może opublikować:

/media/viomi-native-preview/saved-parter-native-mask-<16 znaków SHA źródłowego PNG>.png

Plik jest bezstratnym, dokładnie wyrównanym piksel-po-pikselu rastrem (z
zachowaniem rozmiaru całego obrazu, także legendy); kanały RGB:
(id,1,0) = K<id>, (0,2,id) = U<id>, (0,0,0) = brak obszaru.
Znaczniki PNG ViomiSourceSHA256, ViomiGridSHA256, ViomiFloor wiążą
go z prywatną mapą. Żadna geometria, prywatne nazwy, hashe ani zrzuty
z domu nie trafiają do publicznego repozytorium.

### Obsługa w edytorze (nowy kod, jeszcze niewdrożony)

1. **Wczytaj oryginalne K/U** — pobiera wyłącznie prywatny PNG przez
   uwierzytelniony media_source/resolve_media, potwierdza pełne SHA
   mapy oraz rozmiar i znaczniki PNG.
2. Na parterze edytor automatycznie zaznacza istniejący **K11**
   (po sprawdzeniu obecności maski). Inny K/U można wskazać kliknięciem.
3. **Rysuj linię podziału** — dwa końce, na przeciwnych krawędziach
   połączenia. Algorytm sprawdza 4-spójność i dopuszcza podział tylko,
   gdy dokładnie dwie sensownej wielkości części powstają bez utraty
   lub dodania ani jednego źródłowego piksela.
4. Podgląd pokazuje lewą część **K11** i prawą **Kuchnia**
   (nazwa edytowalna), z zachowaniem nieregularnych zewnętrznych granic
   i górnego odgałęzienia prawej części.
5. **Zapisz podział lokalnie** zapisuje wyłącznie wersjonowany,
   przypięty do SHA projekt w lokalnej przeglądarce, z weryfikacją
   liczby pikseli przy ponownym odczycie. **Eksportuj prywatny podział**
   pobiera JSON na lokalny komputer. **Cofnij podział** usuwa tylko
   lokalny projekt. Oryginalny K11, rejestr nazw, mapy SLAM i sterowanie
   robota pozostają nienaruszone.

To jest **rzeczywisty podział źródłowej maski diagnostycznej K11**,
ale wciąż nie jest to podział pokoju nawigacyjnego Viomi. Nowa nazwa
„Kuchnia” jest nazwą prawej części projektu, nie przyznanym przez firmware
kodem K14. Scentralizowany zapis projektu do prywatnego katalogu HA i
ewentualna integracja z faktycznym sterowaniem wymagają dalszej
autoryzacji oraz osobnej kwalifikacji danych nawigacyjnych.

**Ważne:** bez nowego pliku PNG maski tryb pozostaje niedostępny.
To nie jest błąd ładowania istniejących dwóch archiwalnych map.

### Wdrażanie ręczne po zablokowaniu zdalnego zapisu (09.12.2026)

Zatwierdzony przez właściciela zapis prywatnej maski został zablokowany przez kontrolę bezpieczeństwa narzędzia HA, zanim skrypt się uruchomił. Drugi krok (podmiana JS edytora) **nie został wykonany**, zgodnie z zależnością „najpierw weryfikacja maski”. Nie ponawiamy zablokanej operacji z innego automatu.

Zamiast tego przygotowano skrypt administracyjny
`owner_install_k11.sh` do **samodzielnego, świadomego uruchomienia przez właściciela w Advanced SSH & Web Terminal HA**. Skrypt nie jest wykonywany przez asystenta. Wymaga opcji `--apply`. Jego kod i wszystkie zależności pochodzą z przypiętych commitów i są weryfikowane SHA-256 przed użyciem. Przed zapisem kontroluje dotychczasowe SHA edytora i V4; sprawdza ponownie natywny ZIP i prywatną mapę PNG, tworzy wyłącznie nową maskę w Media, weryfikuje bajty odczytane z dysku, a **dopiero potem** atomowo wymienia osobny plik JS edytora. Nie modyfikuje oryginalnego V4, archiwalnych map, Floor Control ani stanu robota.

Ostateczne sprawdzenie interfejsu Lovelace i ręczne ustawienie wersji zasobu na
`/local/viomi/viomi-visual-editor.js?v=visual-editor-1006cd1328297385`
pozostają oddzielnym etapem. Otrzymanie `PASS` z wykonania skryptu właściciela jest konieczne przed ogłoszeniem instalacji zakończonej; samo zielone GitHub Actions nie wystarcza.

## Trwały prywatny plan podziału w HA (kod gotowy, jeszcze niewdrożony)

Użytkownik potwierdził odtworzenie K11/Kuchnia z localStorage i przesłał
**prywatny** eksport formatu viomi-native-candidate-split-v1. JSON nie został
wgrany do publicznego repozytorium i nie może trafić do publicznego /config/www.

Nowy skrypt private_native_split_store.py otrzymuje prywatny JSON z
zaufanego lokalnego pliku i porównuje jego SHA obrazu oraz maski z
faktycznymi prywatnymi PNG w HA. **Niezależnie od JavaScript** odtwarza
całą maskę K11, wykonuje linię cięcia z identycznym progiem pikselowym,
sprawdza dwie spójne części, bilans i rozmiary. Domyślnie działa
bez zapisu. Dopiero jawne --apply zapisuje (create-only, bez nadpisywania):

- /config/viomi-map-manager/private-room-splits-v1/parter.json (0600)
- /media/viomi-native-preview/saved-parter-native-plan-<16 znaków SHA obrazu>.png (0644)

Drugi plik to maleńki prywatny, uwierzytelniony PNG 1×1 przenoszący
kanoniczny JSON w polu tEXt w kodowaniu base64url, z pełnymi SHA.
To obejście **ograniczenia formatu serwowanego przez Media Source**,
nie obejście uwierzytelniania: Media Source nadal wymaga uprawnień HA,
a publiczny /local/www nie dostaje geometrii.

Nowe native_plan_media.js i visual_editor_ui.js potrafią pobrać plan
z HA tylko przez media_source/resolve_media i sprawdzają znów SHA
oraz geometrię na rzeczywistej masce. Jeśli przeglądarka nie ma własnego
projektu, odtwarzają podział automatycznie. Jeśli istnieje inny lokalny
podział, pozostawiają go i sygnalizują konflikt; przycisk
„Wczytaj zapis HA” służy do jawnej zamiany lokalnego projektu.
Nie ma automatycznego zapisu na serwer HA po edycji: zmiana lokalnej
nazwy lub granicy wymaga odrębnego, autoryzowanego importu/wersjonowania.

**Stan:** aplikacja w HA ma sprawdzoną lokalną wersję edytora z podziałem
K11. Kod synchronizacji jest w gałęzi PR #2, ale nie jest jeszcze
zainstalowany w HA; prywatny plan również nie został zapisany na serwerze.
Całe sprzątanie, Floor Control, oryginalne mapy SLAM i karta V4 pozostają
poza tą funkcją.

## Weryfikacja offline

Z katalogu głównego repo:

```bash
node --check home_assistant/viomi/native-preview/visual-editor/visual_editor_engine.js
node --check home_assistant/viomi/native-preview/visual-editor/visual_editor_ui.js
node --check home_assistant/viomi/native-preview/visual-editor/viomi_visual_editor.js
node home_assistant/viomi/native-preview/visual-editor/test_visual_editor.cjs
node home_assistant/viomi/native-preview/visual-editor/test_native_k_split.cjs
node home_assistant/viomi/native-preview/visual-editor/test_native_bundle.cjs
python home_assistant/viomi/native-preview/export_native_masks.py --self-test
```

Testy sprawdzają przecięcia i limity geometrii, zmianę nazw,
wypukły podział zachowujący pole, odmowę dla wklęsłych obrysów,
logiczne łączenie, błędne importy, tożsamość dwóch pięter, odmowę
przy niedostępnym indeksie JSON, nieautoryzowanych nazwach, zewnętrznych adresach
oraz wyłączenie migających automatycznych prób po błędzie, a także całkowity
brak komend sterujących urządzeniem.

## Przygotowanie karty Home Assistant

Po zatwierdzeniu osobnego planu instalacyjnego:
1. Zapisz **dokładnie przetestowany** `viomi_visual_editor.js` jako
   `/config/www/viomi/viomi-visual-editor.js`. Nie zastępuj
   `/config/www/viomi/viomi-room-map.js`.
2. W HA: **Ustawienia → Pulpity → … → Zasoby** dodaj moduł JavaScript
   pod `/local/viomi/viomi-visual-editor.js?v=visual-editor-<16-znaków-SHA>`.
   Zasób ma być nowy, nie zmieniaj starego zasobu Viomi.
3. W edycji pulpitu utwórz nowy widok, najlepiej `Panel`, z jedną kartą
   o konfiguracji:

   ```yaml
   type: custom:viomi-visual-editor
   ```

4. Przeładuj stronę (Ctrl+F5), otwórz obie prywatne mapy i dopiero wtedy
   rysuj obrysy. W pierwszej wersji zapis lokalny wymaga przycisku
   „Zapisz w tej przeglądarce”, a eksport/import służy do przenoszenia edycji.

**Nie deklarować „wdrożone” na podstawie zielonego CI ani przygotowanego
planu mostka.** Weryfikacja rzeczywistej karty w przeglądarce HA jest osobnym
warunkiem odbioru.

## Granice MVP i następne kroki

Dziś edycje są **wizualnymi adnotacjami** na archiwalnym PNG, a nie
zmianą wyjściowych masek obszarów K/U algorytmu MRPT. W szczególności:
istniejące 11 nazw zatwierdzonych wcześniej przez użytkownika pozostaje
w prywatnym rejestrze `native-area-names-v1.json`; nowy lokalny overlay
nie nadpisuje ich i nie zmienia legendy obrazka. Kolejna wersja może
udostępnić **prywatny** backend HA ze stanem i synchronizacją tych nazw
(po kontroli istniejących ID/hash, rozwiązywaniu konfliktów i oddzielnej
zgodzie na zapis). Dopiero wtedy możliwa jest pełna edycja pierwotnych
K/U przez GUI bez ręcznej obsługi terminala.

Żadnej automatycznej migracji tych adnotacji do nawigacji robota.

### Historical MRPT / 3i comparison (development branch)

The new independent comparison section imports a private
`viomi-private-dual-mask-display-v1` JSON from the offline preview
serializer. It is a display-only comparison, not a way to send a
split command or align the current HA image. Keep the JSON private.
Use the separate clear button to discard the view. This source
revision is not automatically deployed by the old SHA-pinned K11 installer.

### Natywny podział dowolnego pokoju (bez chmury)

Nowa sekcja MRPT w gałęzi rozwojowej wczytuje prywatny obraz
`saved-parter-native-workspace-v1.png` lub
`saved-pietro-native-workspace-v1.png` z autoryzowanych Mediów HA.
To osobna, archiwalna mapa; nie używa numerów ID robota. Wybierz
pokój, kierunek linii i dwa punkty poza pokojem. Wynik obliczany jest
lokalnie na obu maskach MRPT; odrzucane są m.in. przecięcia innego
pokoju, rozłączone części i niestabilny podział. Zamykanie podglądu
usuwa stan z pamięci. Nic nie jest zapisywane w robocie ani w mapach.
Pliki prywatnych masek oraz nową wersję zasobu GUI należy wdrożyć
oddzielnie, po zatwierdzeniu odpowiednich operacji.

### Tymczasowy podgląd nazwy pokoju MRPT

W tym samym widoku wybierz pokój z natywnej maski lub listy,
wpisz proponowaną nazwę i kliknij „Podgląd nazwy”. Etykieta
wybranego pokoju pojawia się na liście oraz w komunikacie
podglądu. Funkcja wymaga uprzednio sprawdzonej maski i wiąże
propozycję z konkretną instancją archiwalnego widoku; nie można
przenieść jej na inny odczyt lub inne piętro. Walidacja tekstu
jest konserwatywna (1–60 znaków Unicode, bez niedozwolonych
znaków), bez normalizacji ani usuwania spacji. Propozycję można
cofnąć; zmiana pokoju, rozpoczęcie podziału i zamknięcie widoku
usuwają ją. Podgląd nazwy usuwa podgląd linii podziału.

Dotychczasowe prywatne PNG nie zawierają oryginalnych nazw
ani identyfikatorów robota. To wyłącznie etykieta w pamięci
przeglądarki, **nie** wywołanie Pythonowego walidatora MRPT
dla wpisanej nazwy. Nie ma eksportu, synchronizacji, zapisu
pliku ani żadnego polecenia do odkurzacza. Nie zmieniono
formatu PNG, schematu zasobów HA ani istniejących blokad.
Moduł offline native_room_name_preview.py pozostaje niezależną
ścieżką weryfikacji rzeczywistej hipotetycznej zmiany katalogu.
Wdrożenie GUI i sprawdzenie go w przeglądarce są osobnymi
etapami od testów CI.

### 10 grudnia — wdrożenie tymczasowego podglądu nazw

Po osobnej autoryzacji zainstalowano zasób JavaScript z commitu
`b8fc84fa32865db04c347cc18a4c3da1913238c7` (8/8 przebiegów CI
zakończonych sukcesem). Instalator zakończył się kodem 0, sprawdził
poprzedni zasób, zachował i zweryfikował jego prywatną kopię,
atomowo podmienił tylko plik JavaScript oraz potwierdził zgodność
nowego zasobu bajt po bajcie i za pomocą SHA-256. Nie modyfikowano
Lovelace, archiwów, map robota ani konfiguracji HA; nie wykonywano
restartu ani poleceń do odkurzacza.

Weryfikacja instalacji na poziomie pliku zakończona.
Odbiór w rzeczywistej przeglądarce HA nadal oczekuje:
odświeżyć kartę, wczytać obie kondygnacje, sprawdzić podgląd
i cofnięcie nazwy, zmianę pokoju oraz istniejący podział.
W razie buforowania zasobu przeładować stronę bez cache.
Nazwy pozostają tymczasowymi etykietami; nie jest to podgląd
zweryfikowanej zmiany MRPT dla tekstu wpisanego przez użytkownika.
Nie włączono żadnych uprawnień do zapisu map ani nawigacji.

### Prywatna propozycja do walidatora natywnego

Przycisk „Eksportuj do walidacji MRPT” pobiera plik
`viomi-prywatna-propozycja-nazwy-*.json` wyłącznie do użytkownika.
Nie ma automatycznego wysyłania, zapisu w HA ani sterowania.
Plik zawiera proponowaną nazwę, numer porządkowy pokoju,
sumy kontrolne dokładnej maski PNG, archiwum i trzech plików
źródłowych oraz wybraną politykę kopii nazw w planach.
Zachowuje prywatność; nie publikować pliku ani jego hashy.

Backend offline `native_workspace_rename_intent.validate` wymaga
niezależnie zakwalifikowanych SHA archiwum i PNG (PNG odtworzony
przez przypięty generator, nie hash dostarczony przez propozycję).
Weryfikuje struktury, CRC, piksele, źródła i natywne powiązanie
pokój–obszar. Porządkuje rzeczywiste ID tak samo jak generator
maski v1, a następnie wywołuje niezależny walidator hipotetycznej
zmiany nazwy. Raport nie zawiera prywatnych nazw, ID ani bajtów
katalogu. Nie jest to zintegrowane wywołanie online z karty HA;
plik musi zostać sprawdzony przez zaufany proces offline.
Nadal nie ma prawa do trwałego zapisu ani nawigacji.

### 10 grudnia — wdrożenie eksportu propozycji do walidatora MRPT

Po osobnej autoryzacji instalator zasobu z commitu
`7367bba1d006454866055593f547c57aeec54485` (8/8 przebiegów CI
zakończonych sukcesem, w tym test zgodności formatu propozycji
JavaScript–Python) zakończył się kodem 0.

Oba istniejące prywatne PNG zostały niezależnie odtworzone
w RAM z archiwów za pomocą poprzedniego, przypiętego generatora.
W obu przypadkach nowe i zainstalowane PNG były identyczne
bajtowo, a archiwa przeszły kontrolę integralności. Prywatne
sumy kontrolne nie są publikowane w repozytorium.

Zachowano kopię poprzedniego edytora; nowy zasób JavaScript
został atomowo podmieniony i zweryfikowany po odczycie.
Nie zmieniono PNG, archiwów, konfiguracji Lovelace ani map
robota, nie restartowano HA i nie wysłano poleceń do odkurzacza.

Instalacja pliku jest potwierdzona. Odbiór rzeczywistej karty
w przeglądarce oraz pełna walidacja propozycji na obu zapisanych
archiwach pozostają oddzielnymi etapami. Nie ma połączenia
online z walidatorem z poziomu karty; eksport jest prywatny,
a wykonanie walidatora wymaga osobnego, zaufanego odczytu.
Wszystkie blokady zapisu i nawigacji pozostają aktywne.

### 10 grudnia — walidacja propozycji na obu archiwach

Osobno autoryzowany audyt zakończył się kodem 0. Zainstalowany
zasób JavaScript, obie maski PNG i oba archiwa zweryfikowano
według wcześniej niezależnie ustalonych sum SHA-256 przed
testem i po nim. Wszystkie pliki pozostały niezmienione.

Dla trzech pokojów pierwszego archiwum i pięciu drugiego
przeszło łącznie 16 hipotetycznych zmian nazw (po dwie polityki
kopiowania nazw na każdy pokój). Wszystkie osiem prób domyślnych
zachowało nazwy w planach, a osiem prób jawnej aktualizacji
identycznych kopii starej nazwy zmieniło po jednej takiej kopii.
Zachowano wszystkie pola niezwiązane z nazwą, kolejność i liczbę
pokojów oraz inne pliki natywne. Odrzucono wszystkie 22 próby
z niezgodnym źródłem, nieprawidłowym numerem pokoju, nazwą,
polityką kopii lub niedozwolonymi flagami uprawnień.

W środowisku wykonawczym HA nie znaleziono Node.js. Propozycje
w tym audycie wygenerował zgodny z kontraktem Python
(`python_contract_fallback`), a nie rzeczywiście wykonany
zainstalowany kod JavaScript. Wcześniejszy test zgodności
JavaScript–Python na syntetycznej masce w CI pozostaje
odrębnym dowodem. Nie oznacza to odbioru całej ścieżki
w rzeczywistej przeglądarce ani automatycznego połączenia
karty z backendem. Nie wysłano poleceń do odkurzacza,
nie zmieniono HA, archiwów, masek ani map urządzenia.
Wszystkie blokady trwałego zapisu i nawigacji pozostają aktywne.

### Bezpośrednie sprawdzenie propozycji w HA (gałąź rozwojowa)

Przycisk „Sprawdź zmianę MRPT” wywołuje wyłącznie
`viomi_native_rename/validate` z prywatną propozycją jako tekstem JSON.
Wymaga osobno zainstalowanej i aktywowanej integracji walidatora oraz
konta administratora. Odpowiedź sprawdzana jest pod kątem dokładnego
schematu, zgodności polityki nazw i braku uprawnień do zapisu/nawigacji.
Zmiana nazwy, pokoju, archiwum, rozpoczęcie podziału, zamknięcie widoku
lub zmiana polityki kopii unieważnia poprzedni wynik, także wynik
spóźnionego żądania. Nie ma automatycznych prób po błędzie.

Wynik dotyczy hipotetycznej zmiany kopii MRPT; karta nie zapisuje
pliku ani nie steruje robotem. Eksport prywatnego JSON pozostaje
opcjonalny. Wdrożenie i weryfikacja rzeczywistego endpointu są odrębne
od testów CI.
