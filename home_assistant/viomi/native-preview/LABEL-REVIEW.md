# Oznaczenia kandydatów na pokój: K oraz U

**K<ID>** to kandydat wyznaczony ze istniejącego wpisu katalogu obszarów robota; liczba pochodzi z natywnego ID, ale nie jest niezależnie zweryfikowaną komendą sprzątania. **U1, U2…** to kolejne (od największego) spójne fragmenty wolnej przestrzeni, których algorytm nie przypisał do K. Osobne piętra mają własne U1; kolejność może się zmienić razem z siatką, więc identyfikator należy wiązać z konkretnym ID mapy i SHA-256 siatki.

Nowy `label_room_review.py` umieszcza mały znacznik K/U w rzeczywistej komórce danego obszaru, najbliższej jego środkowi masy. W szczególności nie umieszcza środka etykiety po prostu w środku prostokątnego obrysu, gdzie dla wklęsłych kształtów może nie być pokoju. Jest to **tylko wizualizacja**, a nie kalibracja współrzędnych nawigacyjnych.

## Prywatny podgląd w Home Assistant

Uruchomić w terminalu Advanced SSH & Web Terminal z **tego samego przypiętego commitu PR #2**, gdy Floor Control nie prowadzi transakcji:

```bash
REF="WKLEJ_PELNE_SHA_Z_PR2"
BASE="https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview"
curl -fsSL "$BASE/native_room_diagnostics.py" -o /tmp/native_room_diagnostics.py
curl -fsSL "$BASE/unassigned_regions.py" -o /tmp/unassigned_regions.py
curl -fsSL "$BASE/label_room_review.py" -o /tmp/label_room_review.py
python3 /tmp/label_room_review.py --floor both
python3 /tmp/label_room_review.py --floor both --apply
```

Pierwszy przebieg bez `--apply` nic nie zapisuje. Drugi tworzy nowe obrazy o końcówce `-review-labels.png` w prywatnym katalogu `/media/viomi-native-rooms/`. Skrypt korzysta z istniejących zapisanych ZIP, sprawdza ich map-ID i hash, nie łączy się z robotem i nie uruchamia sprzątania. W HA **nie zmienia** dotychczasowej karty ani aktywnej mapy. Obrazy i prywatne współrzędne nie są publikowane w GitHub.

## Ręczne nazywanie i dalsze kroki

Przed przypisaniem polskich nazw pomieszczeń trzeba rozpoznać fizyczne obszary K/U na obu piętrach. Wyznaczone przez nas U nie zawsze są osobnymi pokojami — otwarte przejście może łączyć dwa rzeczywiste pomieszczenia. Nie zamieniaj ich automatycznie w pokój sprzątania, wirtualną ścianę ani strefę docelową. Późniejsze nazwy powinny być osobno przechowywaną metadanych w HA, kluczowaną kondygnacją + natywnym ID i hashem, bez zapisu do plików nawigacyjnych robota.
