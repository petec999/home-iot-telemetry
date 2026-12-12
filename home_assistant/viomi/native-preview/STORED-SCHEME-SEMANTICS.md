# Viomi V8 3.5.3_0017 — pełne sekcje schematu w sześciu zapisanych archiwach

## Co rozstrzygamy

Wcześniejszy raport z sześciu zapisanych ZIP-ów (`viomi-private-checkpoint-timeline-v2`) pokazał, że **pięć** archiwów ma zgodność schematowej siatki i katalogu z zachowanym **parterem**, a **jedno** (07.12, ok. 10:08 CET) ze zweryfikowanym **piętrem**. W ostatnim checkpointcie różniły się `finished` i `unfinished` (21 921 komórek), mimo zgodnej referencyjnej siatki w `scheme`.

To nie dowodzi, czy zmieniły się również **pełne** statyczne sekcje `CSchemeData v1`, które obejmują obszary, ściany, drzwi, listy pozycji oraz ustawienia gridu. Wcześniejsza osobna analiza pełnego schematu bieżącego parteru 07.12 pokazała zmianę samego `two_poses`, ale nie dotyczyła wszystkich sześciu archiwów, w tym piętra.

## Nowa, wyłącznie offline diagnostyka

[`audit_stored_scheme_semantics.py`](audit_stored_scheme_semantics.py) porównuje istniejące prywatne ZIP-y z właściwą referencją parteru lub piętra:

1. Używa wyłącznie poprzednio przechowanych w `/config/viomi-map-manager/evidence/` plików `candidate-*-native.zip` i dwóch zachowanych kopii `parter.zip`/`pietro.zip`. Nie łączy się z robotem, nie odpytuje HA ani nie zapisuje map.
2. Przyjmuje tylko archiwa, w których kontrola dwóch zgodnych odczytów, liczby i SHA-256 każdego elementu manifestu oraz katalogów plików jest pozytywna. Obie kopie pięter muszą być niezależne i mieć zgodny `scheme` oraz `finished`.
3. Najpierw kwalifikuje etykietę archiwalną `parter` lub `pietro` z dotychczasowego V2: zgodność katalogu map, nazwy scheme, jego osadzonej siatki i metryki; dwie pasujące referencje powodują odmowę.
4. Używa **dokładnie wcześniej zweryfikowanego parsera** `native_mrpt.scheme_file` z niezmiennego commitu [`fad7bd5…`](https://github.com/petec999/viomi-v8-local-map-manager/blob/fad7bd5b955c67a0ed71da4d328d645c40ba8704/tools/native_mrpt.py) i SHA-256 `ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4`. Funkcja porównania `parse_full_sections` wymaga pełnego odczytu obu struktur **do końca danych** i niezależnej zgodności SHA komórek z prefiksem MRPT.
5. Raportuje tylko **booleany** zgodności sekcji `scheme_fields_4_8`, `pose_list`, `areas`, `walls`, `doors`, `extra_pose_list`, ustawień niebędących komórkami gridu oraz **liczbę obiektów** w listach. `two_poses` jest raportowane jako identyczne/zmienione i wymaga dwóch obiektów po obu stronach, ale samo dopuszczenie takiej zmiany nie potwierdza jej semantyki uruchomieniowej.
6. Przy pełnej zgodności statycznej zwraca `full_static_archival_candidate`. Przy niezgodności flagi sekcji precyzyjnie pokazują różnicę. Przy nierozpoznanej gramatyce zwraca `unsupported_full_grammar`, **nie „uszkodzona mapa”**. Bez rozpoznanej archiwalnej referencji wynik to `no_archival_reference`, bez zgadywania piętra.

**Żadne pełne wartości** pól, współrzędne, nazwy pokoi, ID map, sumy SHA prywatnych map czy obrazki nie są wypisywane. Zgodność całego schematu statycznego nadal **nie dowodzi zgodności bieżącego checkpointu `finished`/ `unfinished`, ani fizycznego piętra**. Wszystkie uprawnienia `navigation_authorized`, `restore_authorized` i `room_cleaning_authorized` zawsze pozostają `false`. Nie zmieniano `Floor Control`, nie usuwano `unfinished_*`, nie restartowano usług.

## Testy

- `test_audit_stored_scheme_semantics.py`: sześć syntetycznych ZIP-ów, rozpoznanie obu archiwalnych pięter, zmiana tylko `two_poses`, zmiana sekcji `areas`, niespójny parser, prywatne komunikaty wyjątków, błędna referencja i niekompletna para `unfinished`. Sprawdza brak wypływu sztucznych nazw i współrzędnych.
- `test_run_stored_scheme_semantics.py`: źródła SHA-256, parser z odrębnego repo, składnia bash, brak poleceń robota, SSH i modyfikacji HA.
- GitHub Actions na commicie `a1682a552bb79013f2885cc33524ef1d69f51cc4`: **8/8 PASS**, w tym dotychczasowy self-test przypiętego natywnego parsera.

Testy są syntetyczne. **Nie są jeszcze wynikiem z sześciu prywatnych archiwów**.

## Jednorazowe lokalne uruchomienie w Advanced SSH & Web Terminal

Launcher [`run-stored-scheme-semantics.sh`](run-stored-scheme-semantics.sh) jest przypięty do commitu `a1682a552bb79013f2885cc33524ef1d69f51cc4`, jego własne SHA-256 wynosi `0749da47b20ae8eef4cd012df496bd6a0f7a61259390ac29cbb6c12abcab9954`. Pobiera siedem źródeł Python z commitu `757cec2d70ba01c44c8dcc00f4ea30d4619f27ad` i parser `native_mrpt.py` z `fad7bd5…`; **wszystkie osiem SHA-256** sprawdza przed wykonaniem. Wykonuje `python3 -I -B` z izolowanego, tymczasowego katalogu.

```bash
REF=a1682a552bb79013f2885cc33524ef1d69f51cc4
SCRIPT=/tmp/run-stored-scheme-semantics.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-stored-scheme-semantics.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "0749da47b20ae8eef4cd012df496bd6a0f7a61259390ac29cbb6c12abcab9954" "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT"
```

Oczekiwane wyjście to pojedynczy JSON z `format=viomi-private-scheme-semantics-timeline-v1`, `capture_count=6`, liczbami pełnych statycznych zgodności parteru/piętra i flagami poszczególnych sekcji. Możliwe jest `unsupported_full_grammar` dla niektórych archiwów; nie wyciągać z tego wniosku o uszkodzeniu firmware.

**Stan realizacji:** kod, rygorystyczny launcher i testy gotowe. **Nie uruchomiono tej nowej analizy na prywatnych archiwach HA.** Wcześniejsze zablokowanie zdalnego uruchomienia custom Python przez platformę nie było ponawiane ani obchodzone; lokalne uruchomienie należy do właściciela.
