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
