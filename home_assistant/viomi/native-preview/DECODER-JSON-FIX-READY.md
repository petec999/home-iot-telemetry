# Viomi V8 — naprawa porównania manifestu JSON, przygotowana do lokalnego wdrożenia

## Zakres problemu

W aktualnej karcie HA nadal pojawia się `Stored structural analysis differs from current decoder`. Kontrolny odczyt Home Assistant **8 grudnia 2026 o 10:25 CET** potwierdził, że błąd jest aktualnie zwracany przez działający Floor Control w polu `m`, a nie jest jedynie pozostałością tekstu w przeglądarce.

Przyczyną w rozpoznanej wersji kolektora jest porównanie histogramu zawierającego **liczbowe klucze** z danymi zapisanymi do JSON, gdzie klucze obiektów stają się napisami. Wymaga to normalizacji ponownie przeliczonej struktury przez `json.loads(json.dumps(...))`. Testy syntetyczne potwierdzają, że nadal odróżnia ona **rzeczywiście zmienione** histogramy i nie omija walidacji sum kontrolnych/plików źródłowych.

## Sprawdzone rzeczywiste warunki instalacji

Kontrole odczytowe przez Home Assistant Maintenance Bridge, **bez zapisywania do HA ani robota**:

- Kolektor `/config/viomi-map-manager/viomi-native-ssh-capture.py`: SHA-256 `7719d3aff7976abda5eb4a8be1a8768ea425c621a65b51fce9ae174c9235b4f9`. **Zgodny** z wymaganym źródłem.
- Mostek `/config/viomi-map-manager/floor-bridge.py`: SHA-256 `f117f6010436aa13b136f3c9c3e305122afb37f812706f6476c00255ed15b12c`. **Zgodny** z instalatorem.
- `floor-bridge-control.py`: SHA-256 `b418101a46c4786f4a06161a5dc8b0d0e68d269bf8bbe0e3217b6bdf80b5d15e`; bez zmian.
- Brak `/config/viomi-map-manager/floor-control/pending.json` (stat: plik nie istnieje).
- Robot `docked`, ładowanie włączone, 98% baterii; Floor Control `a=""`, `r=1`, `b=p=0`. Komunikat mismatch nadal obecny.
- Cztery moduły źródłowe operatorowego installera, pobierane z dwóch **niezmiennych commitów** GitHub, mają rzeczywiście sprawdzone SHA-256 zgodne z każdym wpisem instalatora. Ścisłe kontrole CI: [commit c2a0fd7](https://github.com/petec999/home-iot-telemetry/commit/c2a0fd77923405596fb9c1f6aea677e8f9360938), **8/8 PASS**. Dodano regresję `test_decoder_json_fix_operator_launcher.py`.

## Wersjonowane polecenie lokalnego właściciela HA

Wcześniejsza próba zdalnego wykonania skryptów modyfikujących prywatny HA została zatrzymana przez niezależne zabezpieczenia platformy OpenAI. **Nie ponawiamy jej ani nie obchodzimy innymi narzędziami, uprawnieniami czy automatyzacjami**. Wspierana ścieżka pozostaje po stronie użytkownika przez Advanced SSH & Web Terminal.

Launcher `manual-install-decoder-json-fix.sh` pobrany z niezmiennego commitu `c2a0fd77923405596fb9c1f6aea677e8f9360938` ma zewnętrzne SHA-256:

`84eed7bafc49553e02df91ce8002151f5d44eb4e732b6deb12c71e5ef5240288`

```bash
REF=c2a0fd77923405596fb9c1f6aea677e8f9360938
SCRIPT=/tmp/manual-install-decoder-json-fix.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/manual-install-decoder-json-fix.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "84eed7bafc49553e02df91ce8002151f5d44eb4e732b6deb12c71e5ef5240288" "$SCRIPT" | sha256sum -c - &&
sh "$SCRIPT"
```

Skrypt samodzielnie sprawdza jeszcze **cztery** przypięte moduły Pythona i wymagane `SUPERVISOR_TOKEN`. Sekwencja działa `set -eu`, czyli błąd weryfikacji zatrzymuje dalsze kroki:

1. **Dwa kontrolowane odczyty SSH / porównanie map** (bez zapisów na robocie) przed zmianą kodu.
2. **Dry-run budowania** deterministycznej poprawki i kontrola oczekiwanych SHA-256 wynikowych bajtów.
3. **Atomowe zastąpienie tylko lokalnego kolektora** po kopii `0700` i SHA starego kodu; zatrzymanie/wznowienie **wyłącznie workera Floor Control**, bez restartu HA Core i bez poleceń ruchu/zmiany map. Weryfikacja nowego raportu. W razie wykrytego błędu instalator podejmuje próbę przywrócenia starej wersji i ponownego uruchomienia workera.
4. **Ponowne porównanie** (dwa kontrolowane odczyty SSH) po aktualizacji.

## Oczekiwane ograniczenia po naprawie

Ten krok może usunąć fałszywy **mismatch zapisanej analizy JSON**, ale **nie rozwiązuje samodzielnie** rozbieżności `scheme_matches_finished_grid=false` i współistnienia `unfinished_*`. Poprzedni raport pokazywał inne bajty ukończonej siatki mapy (9 965 / 640 000), mimo zgodności części statycznych schematu z parterem. Dodatkowo użytkownik musi fizycznie potwierdzić kondygnację, zanim w ogóle można oceniać dalsze uprawnienia do nawigacji.

Nie zmieniać `input_text.viomi_floor_status.a`, nie usuwać `unfinished_*`, nie przywracać starego parteru, nie odblokowywać pokojów/stref i nie zakładać, że `review=1` sam zniknie.

**Status:** skrypt i testy są gotowe oraz zweryfikowane odczytowo. Nie został jeszcze uruchomiony na produkcyjnym HA, więc nie deklarować, że błąd już zniknął. Po jawnej lokalnej operacji konieczny będzie odczyt SHA kolektora (oczekiwane `92a581235a7013faa52b82ff5feb959ec560c9e226f9c830a09c1e533240c7a8`) i raportu Floor Control.
