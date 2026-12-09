# Viomi w lewym menu Home Assistant — plan bezpiecznej organizacji

## Status (9 grudnia 2026)

**Przygotowany offline — niewdrożony.** Zatwierdzony przez użytkownika jednorazowy odczyt
Lovelace `inspect_lovelace_viomi.py` (plan
`4b5ef4edc60546dc945bd111a6756ff5`,
`EXECUTE:00cfffcdf6efbc1b`) został zatrzymany przez kontrolę bezpieczeństwa
narzędzia **przed wykonaniem**. Nie pozyskano aktualnej listy zasobów ani pulpitów
z HA. Nie ponawiano uruchomienia inną drogą ani nie modyfikowano instalacji.

Nie wiemy więc, czy istnieje osobna pozycja Viomi w sidebarze ani jaki jest
rzeczywiście zarejestrowany adres zasobu `viomi-visual-editor.js`.
Nie wolno traktować historycznych widoków z projektu jako live inventory.

## Cel użytkowy

Jedna pozycja **Viomi** w lewym menu z trzema zakładkami:

| Zakładka | Zachowanie | Zabezpieczenia |
| --- | --- | --- |
| **Mapy** | Dwa prywatne PNG parter/piętro, opcjonalny link do istniejącego archiwum | Obrazy archiwalne; żadnych komend robota |
| **Edytor pomieszczeń** | Jedna istniejąca karta `custom:viomi-visual-editor` | Wizualne adnotacje lokalne; nie edytuje SLAM |
| **Sprzątanie** | Informacyjny obraz bieżący, opcjonalny link do już działającego panelu „Odkurzacz” | Oryginalny panel sterowania nie jest kopiowany ani modyfikowany |

Wszystkie obecne widoki, konfiguracje kart i zasoby pozostają **nietknięte**.
Dla braku jednoznacznego, potwierdzonego odnośnika oryginalnego panelu nie
zgadywać adresu. Oryginalny `viomi-room-map.js` V4 i Floor Control
nie podlegają temu planowi.

## Dwie możliwe sytuacje

**A. Istnieje już osobny pulpit Viomi w sidebarze.** Nie tworzyć kolejnego
wpisu! Najpierw zobaczyć jego rzeczywiste widoki i rozważyć *wyłącznie*
dodanie brakującej zakładki Edytor, nie zmieniając pozostałych.
Plan nowych pulpitów `plan_viomi_sidebar.py` celowo odmawia tu pracy.

**B. Pulpitu Viomi w sidebarze nie ma.** Można utworzyć jeden nowy
pulpit storage o nazwie `Viomi`, `url_path=viomi-v8`,
`icon=mdi:robot-vacuum`, `show_in_sidebar=true`.
Jego trzy widoki są tworzone niezależnie od starych.
Linki nawigacyjne dodaje się tylko po sprawdzeniu faktycznych
`dashboard/view`. Nie przenosić i nie usuwać starego pulpitu.

## Warunki konieczne przed *jakimkolwiek* wdrożeniem

1. **Bieżący odczyt read-only** z `lovelace/dashboards/list`,
   `get_panels`, `lovelace/resources`, `lovelace/config`:
   wyłącznie nazwy, ścieżki i wskaźnik położenia widoku, bez prywatnej
   geometrii czy zawartości kart.
2. **Jednoznaczność pulpitu:** nie ma już sidebarowego „Viomi”,
   `viomi-v8` nie jest zajęte i istniejące odnośniki są zweryfikowane.
3. **Zasób edytora:** jeden moduł
   `/local/viomi/viomi-visual-editor.js?v=visual-editor-748ad81ef20c3b7`
   i zgodny lokalny SHA-256 `748ad81ef20c3b79b0f8a3850178050086d48b3950ccc4304d36fb1d1044509a`.
   Sam plik w `/config/www` nie dowodzi poprawnego cache URL w Lovelace.
4. **Mapy:** istniejące prywatne archiwalne pliki PNG; obecna
   tożsamość kondygnacji nadal niezweryfikowana, wymagane działanie
   tylko informacyjne.
5. **Osobna zgoda na zapis** i wyłącznie wspierane operacje
   Lovelace Dashboard UI/API, z kopią kontrolną oraz readback po zapisie.
   Jeżeli narzędzie odmawia wykonania, **nie stosować alternatywnego obejścia**.

## Co już jest gotowe

- `plan_viomi_sidebar.py` to **czysta funkcja planująca**, bez sieci,
  tokenów ani możliwości zapisu. Na wejściu wymaga potwierdzonej i
  ograniczonej listy zasobów/pulpitów oraz wybranych istniejących ścieżek;
  w razie braków lub niejednoznaczności odmawia.
- `test_plan_viomi_sidebar.py` sprawdza poprawne trzy zakładki,
  brak dotykania istniejących widoków i kart, ochronę przed duplikatami,
  błędny/stary zasób, brak zgadywania URL i brak akcji sterowania.
- Gotowa starsza diagnostyka `inspect_lovelace_viomi.py` jest
  tylko do odczytu, lecz jej wykonanie zostało zatrzymane przez
  kontrolę bezpieczeństwa. Nie przedstawiać jej jako wykonanego audytu.

**To nie jest instrukcja automatycznego utworzenia pulpitu z użyciem
uprawnień mostka.** Przedstawia dokładne warunki bezpiecznego planu,
bez zmiany działającej konfiguracji.
