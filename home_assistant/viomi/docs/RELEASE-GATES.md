# Procedura kwalifikacji wydania Viomi V8

Nie traktujemy daty commitu, działającego instalatora ani udanego samotestu jako dowodu stabilnego wydania. Poziomy: **development → candidate → stable**. Każdy etap zachowuje poprzednie źródła i rozdziela wyniki syntetyczne, odczyt na urządzeniu, test kontrolowany oraz test eksploatacyjny.

## 1. Powtarzalność (P0)

- Pełny SHA źródeł i manifest blobów; powtarzalne staging/verify.
- Kompilacja Pythona, testy offline parserów, składnia JavaScript i testy integracji; ustalone zależności oraz wersje Python/HA.
- Jedna spójna instalacja lokalnego komponentu, karty JS i mostka. Sprawdzić zgodność i kolejność migracji oraz idempotencję; nie zastępować najnowszych plików starym instalatorem.
- Brak danych domu, plików map, haseł, tokenów i kluczy w nowych commitach. Przed szerszą dystrybucją usunąć założenia specyficzne dla konkretnego HA/robota; dokumentować licencje i pochodzenie kodu.
- Przed oznaczeniem candidate potwierdzić kompletność zależności i odtworzenie w czystym środowisku testowym.

## 2. Integracja lokalna i karta (P1)

| Test | Kryterium akceptacji |
| --- | --- |
| Stan / błędy | Stan ładowania, pełny akumulator, powrót, ostrzeżenia i usterki nie są mylone; brak połączenia oznaczony jako dane historyczne |
| Historia | Brak duplikatów po restarcie i poprawne rozróżnienie bieżącego i ostatniego cyklu |
| Pozycja | Aktywne odpytywanie 15 s; brak fałszywej pozycji po utracie łączności; zgodna kalibracja |
| UI / pokoje | Dotyk zgodny z maską, dodatkowe pokoje nie naruszają istniejących; brak sterowania niepotwierdzoną mapą |
| Migracja | Kopia plików i konfiguracji, test ponownej instalacji, odtworzenie poprzedniego JS/komponentu i zasobu Lovelace |

Status na 06.12.2026: wybrane funkcje potwierdzono indywidualnie, nie pełen zestaw migracji w jednym wydaniu.

## 3. Natywne mapy (P0 — osobna bramka bezpieczeństwa)

- Natywne archiwum parteru: potwierdzone; replay tych samych plików po restarcie: PASS. To nie jest test różnych kondygnacji ani dowód relokalizacji.
- Piętro: wymagana osobna, kompletna kopia o innym ID i geometrii. Nie zastępować nierozpoznanej mapy.
- Zgodność bieżącej geometrii i obrazu chmurowego: **NIEPOTWIERDZONA**. Dostępność encji i heartbeat nie wystarczają; nie zezwalać na sterowanie z niezgodnego obrazu.
- Następnie odtworzenie dwóch różnych map z osobna, kontrola trwałości po restarcie, pozycji, pokoi i ograniczeń; test nadzorowany na płaskiej powierzchni z dala od schodów.
- Wirtualne ściany: round trip duplikatów linii i prostokątów potwierdzony na urządzeniu; egzekwowanie nowych ograniczeń w ruchu i odzyskanie po zaniku zasilania nadal do walidacji.
- Przerwana operacja: zachować dziennik, prywatne archiwum i poprzedni stan. Nie uruchamiać robota ani ręcznie restartować procesów zapisu map bez ustalenia etapu transakcji.

Nie kwalifikować natywnego multi-floor jako stable, dopóki powyższe testy nie przejdą. Można w przyszłości osobno kwalifikować część telemetryczną; funkcje eksperymentalne pozostają wyłączone w wydaniu stabilnym, dopóki ich bramki nie są spełnione.

## 4. Kopie i rollback

Przed jakąkolwiek migracją wykonaj pełną kopię HA (z konfiguracją, integracją, zasobami Lovelace i prywatnymi plikami map) oraz osobny backup natywnego stanu robota. Zapisz identyfikator wydania i ścieżkę kopii. Sprawdź, czy archiwum jest czytelne i istnieje niezależna kopia poza HA. Potwierdź brak sprzątania, brak pending.json i brak aktywnej transakcji ścian. Cofaj wyłącznie konkretną migrację za pomocą jej kopii i procedury, nie instaluj na ślepo starszej wersji. Restart Core i ewentualne zmiany w robocie to oddzielne świadome decyzje operatora.

## 5. Kryterium publikacji

- Wersjonowane checkpointy są punktami odniesienia źródeł, nie zamiennikami backupu HA.
- Dla stable: protokół testów z datą, wersjami, wynikami, ograniczeniami i sprawdzonym rollbackiem. Każda niezakończona funkcja jest oznaczona lub wyłączona.
- Rozwój Viomi w gałęzi viomi/stabilization, bez przypadkowych zmian Haier/PV. Łączenie z main dopiero po przeglądzie. Każdy nowy checkpoint to nowy katalog i niezmienny pełny commit. Nie przesuwać starych referencji checkpoint.
