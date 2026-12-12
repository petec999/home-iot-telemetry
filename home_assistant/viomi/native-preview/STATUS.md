# Viomi V8 — status i kwalifikacja, 12.12.2026

Zakres: jedna referencyjna instalacja stock Viomi V8 / 3.5.3_0017. Nie jest to deklaracja zgodności wszystkich urządzeń, wydanie HACS ani nowa wersja przenośnego komponentu.

## Potwierdzone na rzeczywistym urządzeniu lub HA

- **Natywne mapy:** dwa różne archiwa kondygnacji, prywatna galeria z nazwami, lokalne podglądy. Kontrolowany transfer na piętro i powrót na parter zakończony porównaniem plików po rozruchu. Kopia źródłowa zachowana. Pełne sprzątanie piętra zakończone bez raportowanego błędu 11 grudnia. Nie jest to próba wszystkich pokojów ani automatycznego rozpoznawania kondygnacji.
- **Checkpoint SLAM:** po sprzątaniu piętra odczyt finished-only, bez unfinished. Statyczny schemat i katalog pasowały do archiwum, ale siatka finished różniła się o 3,25% komórek. Ścisły walidator słusznie odmówił kwalifikacji. Nie ma podstaw do uznania tej różnicy za utratę mapy ani do użycia zmienionej siatki w nawigacji.
- **Obraz i ślad:** karta śledzenia V4 jest zainstalowana; V5 pozostaje przygotowanym wariantem. Parser obrazu chmurowego V3 i bramka tożsamości zostały wdrożone. Rzeczywiste logi potwierdziły pełny odczyt sekcji po korekcie nieznanej pozycji ładowarki i robota. Po transferze stary obraz może reprezentować inną kondygnację, dlatego bramka go ukrywa. Nie utożsamiać poprawnego parsowania z aktualnością mapy.
- **Głos:** polski odsłuch potwierdzony przez właściciela. Prawdziwy odczyt curVoice potwierdził lokalne PL → EN i EN → PL. V3 używa dotychczasowej współdzielonej blokady komunikacji; dodatkowe próby wyłącznie w trakcie świadomej operacji właściciela, poza nią zwykłe 300 s. W jednym teście potwierdzenie EN → PL nastąpiło po 8,9 s, wobec 247 s do próbki w poprzednim teście V2. Nie jest to gwarantowany czas instalacji.
- **HA:** 11 opcji selektora potwierdzonych odczytem encji po pełnej kontroli konfiguracji i przeładowaniu skryptów/szablonów bez restartu. Działający selektor na dashboardzie ma blokadę podczas przełączania i informację o stanie. Źródłem aktualnego języka jest rzeczywisty odczyt, nie wartość żądana. Nie zmieniano języka podczas audytów.

## Kwalifikacja archiwów głosu

Dziewięć pobranych pakietów ma dokładnie 81 nazw nagrań zgodnych z polskim wzorcem. Portugalski i turecki mają po 80 nagrań; ich istniejące pliki są spójne z manifestami, ale brakuje jednego pliku względem PL. Łącznie 889/889 obecnych MP3 przeszło kontrolę wewnętrznych MD5. Żadna aktualna suma całego ZIP nie odpowiadała staremu katalogowi. Nie jest to dowód autentyczności producenta ani odsłuchu wszystkich języków na V8.

| Kod | Status |
| --- | --- |
| pl, en | Przełączanie potwierdzone przez rzeczywisty odczyt; PL również odsłuchany |
| zh | Fabryczny, widoczny w selektorze; test przełączenia otwarty |
| de, es, it, fr, ru, ko, th, zh_hk | Archiwa zakwalifikowane, opcje dostępne; testy sprzętowe otwarte |
| pt, tr | Niekompletne względem wzorca; wyłączone z selektora |

Dane techniczne archiwów: [VOICE-CATALOG.md](voice-language/VOICE-CATALOG.md). [Czujnik V3](voice-language/sensor.py) i [testy syntetyczne](voice-language/test_voice_language.py) są źródłami referencyjnymi. [Publiczny szablon selektora](voice-language/voice-language-select.yaml) zachowuje pierwotne trzy opcje; dokładna rozszerzona konfiguracja z lokalnymi adresami pakietów pozostaje na HA. Nie jest to kompletny przenośny instalator jedenastu języków.

## Otwarte zadania

1. **Interfejs głosu:** umieszczenie istniejącego natywnego selektora wewnątrz sekcji głośności karty mapy, po przycisku Test głosu. [Kod kandydata](voice-language/volume-panel-voice-control.js) ma 7 zaliczonych syntetycznych przypadków statusu; montaż, test w przeglądarce i zgodność z dokładną bieżącą kartą nie są potwierdzone. Nie usuwać działającej karty do czasu weryfikacji.
2. **Pakiety:** świadome testy nowych języków przez właściciela, rozpoznanie brakującego nagrania PT/TR; nie włączać niekompletnych pakietów automatycznie.
3. **Mapy:** niezależna kwalifikacja zgodności aktywnego obrazu, fizycznej kondygnacji, pozycji i kalibracji. Kontrolowane transakcje nie odblokowują nawigacji. Rozbieżny checkpoint pozostaje materiałem diagnostycznym.
4. **Przenośność:** portowanie sprawdzonych funkcji do [publicznego projektu](https://github.com/petec999/viomi-v8-local-map-manager), z testami regresji i niezależnym odtworzeniem. Natywny zapis nazw, podział/scalanie pokojów oraz przenośny kontroler transferu pozostają poza potwierdzonym zakresem.

## Organizacja

- [README projektu](../README.md): wejście do modułów.
- [PROJECT-STATE.md](PROJECT-STATE.md): zachowany chronologiczny dziennik; wcześniejsze obserwacje nie zastępują późniejszej kwalifikacji.
- [PR #2](https://github.com/petec999/home-iot-telemetry/pull/2): rozwój referencyjny; pozostaje draft.
- [Publiczna macierz zgodności](https://github.com/petec999/viomi-v8-local-map-manager/blob/main/docs/FEATURE-PARITY.md): portowanie i bramki wydania, nie instrukcja podmiany istniejącego HA.

Nie publikujemy rzeczywistych map, nazw prywatnych pomieszczeń, identyfikatorów urządzeń, pełnej konfiguracji HA, podpisanych URL pakietów ani danych uwierzytelniających. Zmiany dokumentacji nie zmieniają urządzenia.
