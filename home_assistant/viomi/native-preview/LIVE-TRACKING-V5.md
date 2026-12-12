# Viomi V8 — V5: nie przywracaj starego śladu po nowym cyklu

## Status

**Kod opracowany i przetestowany, NIE zainstalowany w HA.** Działająca, potwierdzona przez właściciela V4 pozostaje nienaruszona:
- plik `/config/www/viomi/viomi-room-map.js`, SHA-256 `d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198`;
- osobny, prywatny backup dawnej V2: `/config/viomi-map-manager/live-tracking-v4-backup-1796720318-e71315158344/`;
- robot `docked`, 100% baterii i `review=1` po ostatniej kontroli, bez ponownych poleceń ruchu.

## Dlaczego V5

W działającej V4 odtwarzanie historii `history/history_during_period` z rejestratora Home Assistant jest asynchroniczne. Istniejący handler sprawdza po `await`, czy `ui.generation` jest wciąż takie samo. **Jednak V4 zwiększa ten licznik tylko przy odłączeniu całej karty, nie przy rozpoczęciu następnego sprzątania, zmianie kalibracji lub kliknięciu „Wyczyść lokalny ślad”.** Stara odpowiedź może zatem wrócić po wyczyszczeniu punktów i dorysować nieaktualny przebieg na nowej mapie.

Zidentyfikowane scenariusze:
- Stary odczyt X/Y jest w trakcie, gdy robot rozpoczyna nową sesję. Nowa seria powinna zaczynać się od pustej trasy, ale poprzedni odczyt może ją uzupełnić.
- Użytkownik usuwa lokalny ślad. Opóźniona odpowiedź rejestratora przywraca pozornie skasowane punkty.
- Podczas skanowania zmieni się kalibracja źródła obrazu. Historia ze starego układu współrzędnych nie może wrócić do nowego.

## Co poprawia `patch_live_tracking_v5.py`

V5 dziedziczy wszystkie warunki V4, bez modyfikowania oryginalnego podglądu mapy, map pięter i blokad Floor Control. Dodaje niewielką funkcję `cancelHistory(ui)`:

```javascript
function cancelHistory(ui) {
  ++ui.generation;
  ui.points = [];
  ui.lastSample = 0;
}
```

Stosuje ją **dokładnie w trzech** miejscach: na początku nowego sprzątania, przy zmianie kalibracji mapy i przy ręcznym czyszczeniu lokalnego śladu. Handler rejestratora ma już porównanie `ui.generation` po `await`, więc opóźniona odpowiedź zostanie odrzucona zamiast rysować dawną linię.

Patch `patch_live_tracking_v5.py` akceptuje tylko w pełni zweryfikowany, znany SHA-256 **już zainstalowanej V4**; nie nadpisuje nieznanej zmiany. Prawidłowo rozpoznana V5 jest idempotentna. Nie zawiera komend robota, zapisów map, aktualizacji MQTT, zmian Floor Control ani restartów.

## Weryfikacja

- `test_live_tracking_v5.py` testuje dokładne przejście V4 → V5, kontrolę SHA-256, brak obcych nadpisań, trzy zdarzenia invalidacji i zachowanie wszystkich zabezpieczeń V4.
- `test_live_tracking_v5.cjs` **wykonuje rzeczywisty wygenerowany JavaScript** w izolowanym środowisku Node. Symuluje dwie jednoczesne odpowiedzi asynchronicznego rejestratora: stara próba przychodzi już po rozpoczęciu nowego cyklu. Sprawdza, że do widocznych punktów trafiają **wyłącznie dane nowego cyklu**. Osobno symuluje spóźnione odpowiedzi po manualnym `reset` i zmianie kalibracji.
- `node --check` wygenerowanego pliku i testy Pythona/Node działają w GitHub Actions. Commit `d401c668b969fee9fd2e7c269ee7a509b2cf61a6` ma **8/8 kontroli PASS**.

## Co dalej

**Nie wdrażać automatycznie ani nie omijać wcześniejszej blokady zdalnego uruchomienia custom JS.** V4 jest zainstalowana i sprawdzona statycznie, a V5 jest kandydatem na *kolejny, wspólny checkpoint* po ocenie wyglądu mapy i śladu w przeglądarce przy normalnym sprzątaniu. Do przyszłego operatorowego wdrożenia V5 wymagane będą: ponowna kontrola produkcyjnego SHA V4, backup oryginalnego JS/URL Lovelace, osobny przypięty instalator, readback i test wizualny.

Nie publikowano prywatnych współrzędnych ani plików map w publicznym GitHub.
