# Nieprzypisane obszary na natywnych mapach Viomi (diagnostyka)

## Dlaczego

Na referencyjnych zrzutach z 07.12.2026 widoczne są trzy kolorowe kandydaty wnętrz na parterze i pięć na piętrze, jednak pozostają rozległe **białe** powierzchnie (parter: u góry i po lewej; piętro: duży obszar po lewej). W widoku MRPT jasność odpowiada wartościom swobody przejazdu, podczas gdy szarość bliska neutralnej 127 nie dowodzi rozpoznanej podłogi. Oba obrazy są prywatne i nie są publikowane.

Skrypt `unassigned_regions.py` rozpoznaje **spójne cztero-sąsiedzkie fragmenty wolnych komórek**, których bazowy `native_room_masks` nie przypisał do żadnego kandydata na pokój. Wyklucza rekordy graniczne `CAreaGeneration`, zachowuje próg >16 (log-odds MRPT) i pokazuje grupy o powierzchni co najmniej 0,50 m². Wynik to nowy PNG: istniejące kandydaty pozostają w jednolitych kolorach, a nieprzypisane fragmenty są **szrafowane fioletem/magentą**. Szarość, czarne ściany i pozostałe punkty są zachowane bez zmiany.

**U1, U2… oznaczają spójne fragmenty, NIE nowe pokoje.** Jeden fragment może zawierać kilka pomieszczeń połączonych przejściem. Jeśli układ drzwi jest nieznany albo próg swobody nie daje odrębnych komponentów, nie wolno dopowiadać podziału, domykać konturów ani łączyć z najbliższym kolorowym pokojem. Nie kalibruje to pozycji, nie ma przycisków kierowania robotem i nie zmienia mapy nawigacyjnej.

## Uruchomienie na referencyjnym HA

W terminalu Advanced SSH & Web Terminal, na zatrzymanym na stacji robocie i bez trwającej transakcji map:

```sh
# Wstaw SHA zatwierdzonego zestawu plików z gałęzi PR #2
REF="WKLEJ_PELNE_SHA_Z_PR2"
BASE_URL="https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview"
curl -fsSL "$BASE_URL/native_room_diagnostics.py" -o /tmp/native_room_diagnostics.py
curl -fsSL "$BASE_URL/unassigned_regions.py" -o /tmp/unassigned_regions.py
python3 /tmp/unassigned_regions.py --floor both
python3 /tmp/unassigned_regions.py --floor both --apply
```

Pierwszy przebieg bez `--apply` jest weryfikacją bez tworzenia obrazów. Drugi zapisuje **tylko nowe diagnostyczne pliki** `parter-...-unassigned-diagnostic.png` oraz `pietro-...-unassigned-diagnostic.png` pod `/media/viomi-native-rooms/`. Nie nadpisuje istniejących obrazów o innych bajtach, nie zmienia konfiguracji HA, nie dotyka plików odkurzacza i nie wywołuje jego API. Lokalne mapy przechodzą czytnik Floor Control i sprawdzanie ID oraz SHA-256 siatki.

W konsoli widać liczby dużych fragmentów i oszacowanie powierzchni przy rozdzielczości zapisanej w MRPT; to **nie jest dokładny metraż pomieszczeń**. Raport JSON podaje identyfikatory U, rozmiary, przybliżony bbox oraz odsetek silnie swobodnych komórek, wszystkie z jednoznacznym `navigation_actions_allowed=false`. Raportów ani obrazów nie należy publikować w repozytorium.

## Granice weryfikacji

Offline testy obejmują dwa oddzielone obszary, scalenie po otwarciu przejścia, odrzucanie ścian i komórek nieznanych, niepokrywanie istniejących masek pokoi, SHA i deterministyczność formatu PNG oraz limit danych. Trzeba jeszcze porównać wynik **na obu rzeczywistych archiwach** z fotografiami/planami pięter i dopiero potem zdecydować, czy da się określić fizyczne granice brakujących pokoi. Żadne z tych badań nie uprawnia do sprzątania obszarami ani ustawiania wirtualnych ścian.
