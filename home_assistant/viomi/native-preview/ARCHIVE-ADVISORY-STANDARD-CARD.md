# Viomi — odczytowa karta Home Assistant bez własnego JS

## Dlaczego ta wersja

Próba wykonania poprzednio zatwierdzonego planu instalacji własnego panelu JavaScript (`install_archival_advisory_ui.py`) została zablokowana przez zabezpieczenia narzędzia **przed wykonaniem**. Weryfikacja potwierdziła, że HA i oryginalna karta pozostały niezmienione; drugi, warunkowo zatwierdzony plan SSH→MQTT **nie został wywołany**. Nie próbujemy obchodzić blokady przez alternatywną komendę terminalową.

Zamiast wstrzykiwać kod do istniejącej karty, można wykorzystać **oficjalną kartę Markdown Home Assistant**, która obsługuje szablony Jinja w `content`:
https://www.home-assistant.io/dashboards/markdown/

## Gotowa konfiguracja

Plik [`archival-floor-standard-markdown-card.yaml`](archival-floor-standard-markdown-card.yaml) zawiera pełną konfigurację **odczytowej** karty. Nie korzysta z custom JS, nie wymaga uruchamiania skryptu w SSH i nie zmienia `floor-bridge.py`.

Jak dodać w interfejsie HA przez właściciela:

1. Otwórz dashboard z Viomi i wybierz **Edytuj dashboard**.
2. **Dodaj kartę** → **Markdown** → edytor kodu YAML, jeśli dostępny.
3. Wklej cały kod z `archival-floor-standard-markdown-card.yaml` (bez instrukcji tej strony) i zapisz.

**Nie należy** zastępować istniejącej karty Viomi. Nowa karta ma być osobnym, tylko informacyjnym elementem obok niej. Jeżeli dashboard jest zarządzany automatycznie, nie przejmuj go bez potrzeby: zastosuj osobny, edytowalny dashboard.

## Warunki wyświetlenia

Karta pokaże **„Archiwalny kandydat: parter”** (lub „piętro”) tylko gdy:
- `sensor.viomi_archiwalny_kandydat_mapy` ma stan `obserwacja` oraz odpowiednie, zgodne atrybuty diagnostyczne.
- Raport ma `observed_at_epoch`, którego wiek wynosi mniej niż 180 sekund.
- Jest jednoznaczne dopasowanie jednego z **dwóch** archiwów, bez ukrytej kolizji drugiego archiwum.
- Wszystkie flagi pozwalające na sterowanie są jawnie **false**, komend/zapisów było **zero**, a aktualny checkpoint nadal jest oznaczony jako **niekwalifikowany do nawigacji**.
- `vacuum.viomi_v8_local` zgłasza `docked`; Floor Control ma `review=1`, puste aktywne piętro, `busy=0,pending=0`.

W przeciwnym przypadku zawsze widoczne jest **„Mapa niezatwierdzona”**. Nawet przy kandydacie na parter karta nie ustawia aktywnego piętra, nie ma `tap_action`, nie steruje robotem, nie wprowadza zmian w mapach i nie daje przycisków sprzątania.

## Obecny stan

- Sensor MQTT Discovery `sensor.viomi_archiwalny_kandydat_mapy` **już istnieje** w HA, ale początkowo ma stan `unavailable`. To prawidłowe, ponieważ nie ma nowego opublikowanego raportu.
- Wcześniejszy potwierdzony raport z parteru jest historyczny i nie miał wiarygodnego pola `observed_at_epoch`; nie wolno go publikować jako aktualnego.
- Szablon z tego pliku został **realnie uruchomiony w istniejącym Home Assistant przez odczytowy `render_template`** i prawidłowo wyświetlił „Mapa niezatwierdzona” przy niedostępnym sensorze.
- **Nie dodano jeszcze karty do dashboardu**; połączenie HA udostępnia odczyt szablonów, ale nie wystawia odrębnej obsługiwanej operacji tworzenia kart dashboardu.
- Po przyszłym, osobno zatwierdzonym świeżym odczycie SSH i publikacji z `publish_archival_floor.py` wynik ma ważność 180 sekund. **Nie ma automatycznego pollingu ani nie przydzielono dodatkowych uprawnień**.

## Co z pierwotnym instalatorem?

Zostaje w PR jako testowany wariant rozwojowy, ale **nie jest wdrożony**. Wszelkie przyszłe próby wykonania powinny odbywać się wyłącznie w ramach wspieranych mechanizmów i przy aktualnej zgodzie właściciela. Nie przenosimy zablokowanego wykonania pod inną nazwę ani przez inną powłokę w celu ominięcia zabezpieczeń.

## Testy prawdziwego silnika szablonów HA

Szablon został uruchomiony na połączonym Home Assistant przez **odczytowe** `render_template`, bez edycji dashboardu, żadnej komendy robota ani publikacji MQTT. Sprawdzono rzeczywisty przypadek `sensor=unavailable` oraz następujące **sztuczne dane wejściowe wstrzyknięte wyłącznie do ewaluatora**:

| Dane testowe | Wynik |
|---|---|
| Jednoznaczny, świeży archiwalny parter, review=1 i docked | `Archiwalny kandydat: parter` + ostrzeżenie o 9 965 różnicach SLAM |
| Obserwacja starsza niż 180 sekund | `Mapa niezatwierdzona` |
| Sprzeczny drugi kandydat piętra | `Mapa niezatwierdzona` |
| Floor Control już potwierdził aktywny parter | `Mapa niezatwierdzona` |
| Robot nie jest `docked` | `Mapa niezatwierdzona` |
| Rzeczywisty, nieuzupełniony sensor MQTT | `Mapa niezatwierdzona` |

Wszystkie powyższe sprawdzenia zakończyły się pozytywnie. **Nie wysyłano sztucznych danych do brokera MQTT**. Wbudowany edytor dashboardu nie jest wystawiony jako dopuszczona usługa `homeassistant` w obecnym połączeniu, więc dodanie karty do wybranego dashboardu wymaga działania właściciela w interfejsie HA. Warto odróżniać tę czynność od zablokowanego wykonania dowolnego instalatora JavaScript.
