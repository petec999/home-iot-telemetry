# Viomi — od tekstowej tabliczki do map parteru i piętra

## Co zmienia nowy widok

Wbudowana zakładka `/lovelace/viomi-archiwum`, wcześniej zawierająca jedynie kartę Markdown z informacją o wyniku audytu, zostaje zastąpiona **wizualną galerią**. Nie modyfikujemy działającego widoku `Odkurzacz`, sterowania robotem, oryginalnego `viomi-room-map.js`, pakietów integracji ani archiwów map.

Nowy ekran **„Viomi — mapy”** przedstawia:

1. **Dwa rzeczywiste obrazy archiwów obok siebie** (przywrócone z wcześniej zatwierdzonego, prywatnego katalogu mediów HA): `saved-parter-named.png` oraz `saved-pietro-named.png`. Na PNG znajdują się naniesione nazwy pokoi. Kliknięcie przenosi do odpowiedniego podwidoku.
2. **Dwa pełnoekranowe podwidoki** `viomi-mapa-parter` i `viomi-mapa-pietro`, z dużą mapą, przyciskiem powrotu do galerii i przełącznikiem na drugie piętro. To zwykła nawigacja między widokami Lovelace, nie operacja mapowania odkurzacza. Podwidoki nie zaśmiecają paska zakładek.
3. **Status robota**: `vacuum.viomi_v8_local`, bateria, ładowanie i informacja o mapie w pamięci, tylko do odczytu.
4. **Bieżący obraz źródłowy HA** `image.salon_mi_robot_vacuum_mop_p_live_map`, oznaczony ostrzeżeniem, że obraz może być opóźniony — ikona robota na starym obrazie nie dowodzi jego aktualnej pozycji.
5. U dołu **ten sam, zachowany status Markdown** „Archiwalny kandydat / Mapa niezatwierdzona”. Gdy MQTT wygasa po 180 sekundach, zmienia się tylko ten status. Mapy archiwalne **pozostają widoczne**, ponieważ ich nie należy mylić z aktualną lokalizacją.
6. Opcjonalny przycisk przejścia do **istniejącego, niezmienionego** panelu `Odkurzacz`, używający wyłącznie akcji Lovelace `navigate`, jeśli oryginalny widok ma bezpieczną ścieżkę URL.

## Źródła obrazów

Używamy **oficjalnego** identyfikatora media-source dla natywnej karty `picture`. `/media/local` i `media-source://media_source/local/...` obsługuje natywny frontend HA bez dodatkowego JavaScriptu:

- `media-source://media_source/local/viomi-native-preview/saved-parter-named.png`
- `media-source://media_source/local/viomi-native-preview/saved-pietro-named.png`

Pliki zostały zweryfikowane odczytowym `stat` w HA 08.12.2026: parter 26 950 B, piętro 22 515 B, regularne obrazy PNG. Installer sam sprawdza jeszcze rozmiar, brak dowiązań oraz sygnaturę PNG **przed zapisaniem dashboardu**.

Oficjalna dokumentacja: https://www.home-assistant.io/dashboards/picture/ oraz https://www.home-assistant.io/dashboards/views/.

## Instalacja — świadomie przez operatora

Pełny launcher: [`run-viomi-map-gallery-v2.sh`](run-viomi-map-gallery-v2.sh). Pobiera dwa pliki Python wyłącznie z konkretnego commitu `a5297ab77485034417a96dd34420cd3d93f9d7bd`, sprawdza sumy SHA-256 obu i dopiero potem uruchamia je w terminalu Advanced SSH & Web Terminal:

- `install_standard_markdown_dashboard.py` — oryginalny obsługiwany WebSocket klient HA z wersji poprzednio użytej przez właściciela.
- `upgrade_viomi_maps_dashboard.py` — tylko aktualizacja wizualnego widoku.

Launcher bez parametrów wykonuje **dry-run**. `--apply` wykonuje **najpierw dry-run**, a dopiero po jego powodzeniu zapis. Operacja jest niezmienna: wymaga identycznego starego widoku Markdown, jednoznacznego dashboardu, niekolidujących ścieżek obu podwidoków i bezpiecznych plików mediów.

Installer tworzy prywatny backup **całej poprzedniej konfiguracji dashboardu**, plik z prawami `0600` w `/config/viomi-map-manager/markdown-dashboard-backups/`, zapisuje nową konfigurację **oficjalnym** `lovelace/config/save`, pobiera ją ponownie i porównuje. Jeżeli dashboard zmienił się pomiędzy odczytem a zapisem, odmawia. Jeżeli wystąpi problem przy zapisie i stan dokładnie pasuje do właśnie zmienionego, spróbuje automatycznie przywrócić poprzedni układ.

Rollback `--rollback viomi-maps-layout-....json` wymaga tego samego, wersjonowanego launchera. Przywraca tylko, gdy **cały aktualny dashboard** jest identyczny z zapamiętaną wersją po aktualizacji; nie nadpisuje późniejszych zmian.

**Nie uruchomiono tej nowej aktualizacji na rzeczywistym HA przez ChatGPT.** Nie jest to obejście wcześniejszej blokady wykonania dowolnego skryptu przez ChatGPT. To zwykła operatorowa aktualizacja wybranego dashboardu za pomocą wspieranego API HA, która nie dotyka plików JS ani robota.

## Testy

Testy syntetyczne `test_upgrade_viomi_maps_dashboard.py` obejmują: faktyczne media-source obydwu map, przełączanie podwidoków, użycie wyłącznie `navigate`/ `none`, zachowanie oryginalnej karty i starego Markdown, brak zapisów podczas dry-run, zatwierdzone wykonanie, idempotencję, pełny rollback, konflikt zajętej ścieżki, brak pliku PNG i zmianę dashboardu przez drugiego użytkownika. Osobny test `test_run_map_gallery_wrapper.py` sprawdza przypięcie SHA-256 kodu źródłowego.

## Bezpieczeństwo i dalsze prace

Ta aktualizacja **nie potwierdza fizycznego piętra**, nie zmienia `active_floor`, nie odblokowuje pokojów/stref i nie uruchamia czyszczenia. Mapy zapisane na parterze i piętrze zawsze są obrazami **archiwalnymi**. Aktywna mapa i aktualna lokalizacja wymagają własnej, niezależnej weryfikacji. Integracja rzeczywistego śladu i nawigacji pozostaje osobnym problemem technicznym, opisanym w dokumentacji projektu.

## Komenda instalacji ze sprawdzeniem SHA-256 launchera

Do wykonania **osobiście w Advanced SSH & Web Terminal**. Wrapper jest przypięty do commitu `231a4a223275b6f8b916072563f35b11df307864` i ma SHA-256 `068ac258cf38757fdff058dc50ae2ed911d7ad17cc9135aee7b83349179745ca`.

```bash
REF=231a4a223275b6f8b916072563f35b11df307864
SCRIPT=/tmp/run-viomi-map-gallery-v2.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-viomi-map-gallery-v2.sh" -o "$SCRIPT" &&
printf '%s  %s\n' '068ac258cf38757fdff058dc50ae2ed911d7ad17cc9135aee7b83349179745ca' "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT" --apply
```

Dwa przypięte moduły Pythona mają sumy SHA-256 `e2db140ccf9456fd4a8de62eef700b4f98482c2356d8b8c78cc1eaaca0c1437b` i `2aa2027c8c1b09e4141cafc77acaa2b014033163c98a89c4efd55aa75c051601`; wrapper je weryfikuje. Nie uruchamia żadnego pliku, jeśli suma się nie zgadza. Przy `--apply` wykonuje automatycznie `dry_run` i dopiero potem właściwy zapis, o ile preflight zakończy się sukcesem.

Rollback:

```bash
bash /tmp/run-viomi-map-gallery-v2.sh --rollback NAZWA_BACKUPU.json
```

Zachowaj wypisany `backup_filename`. Nazwa jest generowana podczas rzeczywistej instalacji, więc nie należy jej zgadywać.

## Wynik testów

Workflow GitHub Actions na aktualnej gałęzi po dodaniu upgrade i testów: **8/8 kontrole PASS** (w tym Python offline, kontrola danych dashboardu i składnia skryptu shell). To testy syntetyczne. Pełne podwidoki są oparte na oficjalnym typie `subview`, a obrazy na oficjalnych adresach Media Source. **Wdrożenie w domowym HA jeszcze nie zostało wykonane.**

## Poprawka izolowanego Pythona po pierwszej próbie (08.12.2026)

- Pierwsze uruchomienie przez użytkownika zatrzymało się po poprawnych kontrolach SHA-256 dwóch modułów, już na importowaniu `install_standard_markdown_dashboard`: `ModuleNotFoundError`. Opcja `python3 -I` celowo usuwa katalog skryptu z `sys.path`, a poprzedni kod używał zwykłego `import`. **Ani dry-run, ani apply nie zostały uruchomione i nie zmieniono dashboardu.**
- Poprawiony `upgrade_viomi_maps_dashboard.py` nadal uruchamia się z `-I`, lecz pobiera **jedynie sąsiedni, znany plik helpera**, sprawdza jego regularność, brak symlinka, pojedynczy hardlink, zakres rozmiaru i **ściśle przypięty SHA-256**. Następnie ładuje go przez `importlib.util.spec_from_file_location`, bez dodawania niezaufanej ścieżki do `sys.path`.
- Testy CI obejmują teraz rzeczywiste `python3 -I upgrade_viomi_maps_dashboard.py --help` (powinno przejść, wcześniej kończyło się `ModuleNotFoundError`) oraz test celowego uszkodzenia sąsiedniego helpera (ma zostać **odrzucony** po błędzie SHA-256).
- `run-viomi-map-gallery-v2.sh` ma zaktualizowany, przypięty commit i sumy obu modułów. **Nie uruchamiać starej pobranej kopii launchera**; ponownie pobrać go spod powyższego, nowego pełnego commitu i sprawdzić nową sumę `068ac258...`.
