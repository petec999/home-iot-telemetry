# Viomi — odczytowy podgląd ruchu V4: operatorowa aktualizacja karty

## Zweryfikowane przed instalacją

08.12.2026 w Home Assistant przez odczytowy Maintenance Bridge:

- `/config/www/viomi/viomi-room-map.js`: **SHA-256 `065e22f614c58e63e3b423ee24d4b0896934e1c587506d9230b0a4a15a799c08`**, regularny plik 145 959 bajtów, prawa `0644`. To dokładnie oczekiwane V2.
- `vacuum.viomi_v8_local=docked`, ładowanie włączone, 100% baterii; Floor Control `review=1`, `active_floor=""`, `busy=pending=0`.
- Wsparcie niezależnego narzędzia HA nie obejmuje dowolnego wywołania `lovelace/resources/update` przez bezpieczne API. Poprzednie wywołania zdalnego instalatora custom JS przez Bridge v4 zostały zablokowane przez zabezpieczenia OpenAI. Nie ponawiać ich przez alternate shell, zmianę nazw poleceń, uprawnień czy automatyzacje.

## Jedna komenda — wyłącznie w Advanced SSH & Web Terminal użytkownika

Wersjonowany launcher: `run-live-tracking-v4.sh`. Commit launchera `17a14beb0cf9a0a4443057ad71e74472f47f4a1b`, kontrolna suma **SHA-256 `8257d4cdc89541a546ea0541cae9d2bef9caf1f117c155a0b015f9a9eb6dab98`**.

```bash
REF=17a14beb0cf9a0a4443057ad71e74472f47f4a1b
SCRIPT=/tmp/run-live-tracking-v4.sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/run-live-tracking-v4.sh" -o "$SCRIPT" &&
printf '%s  %s\n' "8257d4cdc89541a546ea0541cae9d2bef9caf1f117c155a0b015f9a9eb6dab98" "$SCRIPT" | sha256sum -c - &&
bash "$SCRIPT" --apply
```

Launcher pobiera wyłącznie **6 dokładnie przypiętych plików Python** z konkretnego commitu `e70d39652e22e0470b39c981d71726e23e59b5e8` i weryfikuje sumy SHA-256 każdej zawartości. Następnie wykonuje:

1. `python3 -I ... --self-test` — offline, bez połączenia z HA.
2. `python3 -I ...` — **dry-run**: porównuje istniejącą kartę z dokładnym V2, wyznacza przeglądaną poprawkę V4 i kontroluje **jeden, oczekiwany** zasób Lovelace (poprawny URL i typ module). Jeżeli istniejąca wersja lub zasób różni się, skrypt nie zapisze niczego.
3. `python3 -I ... --apply` — tylko po sukcesie poprzednich etapów. Tworzy lokalny **prywatny backup `0700`** z kopią oryginalnego JS oraz metadanymi `0600`; atomowo zmienia jeden JS i jego URL `lovelace/resources/update`, sprawdza poprawny wynik. Zmiany w przypadku błędu próbuje cofnąć tylko gdy wciąż są identyczne z własnymi.

W przypadku powodzenia program wypisze `result=installed` oraz `backup_name=live-tracking-v4-backup-...`. Nie należy zgadywać nazwy backupu ani powtarzać instalacji przy niepowodzeniu preflightu.

## Rollback

Zachowaj `backup_name` otrzymany przy **rzeczywistym** wdrożeniu. Odwrócenie wymaga tego samego, wersjonowanego launchera (który pobiera i weryfikuje źródła na nowo):

```bash
bash /tmp/run-live-tracking-v4.sh --rollback NAZWA_BACKUPU
```

Rollback wymaga zgodności całego aktualnego JS i ID/URL Lovelace z dokładnym V4 zapisanym w backupie. Nie nadpisuje późniejszych zmian użytkownika. Przy braku backupu lub konflikcie — odmowa zamiast uszkodzenia karty.

## Co się zmieni, a co zostanie

Tylko **oryginalny niestandardowy frontend `ViomiRoomMap`** w widoku „Odkurzacz”: punkt podczas ruchu jest widoczny jedynie przy świeżych, zgodnych X/Y i rasterze; znika po zadokowaniu; ślad nie łączy różnych sesji, skoków i niejednoczesnych próbek; nie przejmuje poprzedniej pozycji jadącego robota jako stacji ładowania.

Wszystkie: zapisane mapy `parter.zip`/`pietro.zip`, prywatne PNG nazwanych pomieszczeń, Floor Control `review=1`, natywny dashboard „Viomi — mapy” V3 i sterowanie odkurzaczem pozostają **nienaruszone**. Nie restartuje HA. Kod nie wykonuje `vacuum.start`, `vacuum.return_to_base`, poleceń mapowania lub sprzątania pokoi. Dopiero kolejna realna sesja potwierdzi wygląd pomarańczowego punktu i niebieskiej linii.

Właściciel ma zgłosić wynik terminala, a asystent wykona **odczytową** kontrolę SHA zainstalowanego JS, katalogu backupu i stanu robota. Samo utworzenie kodu/testy GitHub nie dowodzą instalacji.

**Status w momencie przygotowania:** skrypt i testy są w GitHub. Nie wykonano instalacji V4 na prawdziwym HA, bo aktualna ścieżka zdalnego wywołania custom JS z ChatGPT pozostaje zablokowana.
