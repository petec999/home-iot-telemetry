# Odczyt kandydatów na pokoje z map natywnych Viomi

`native_room_diagnostics.py` to **osobny, tylko diagnostyczny** moduł istniejącej domowej instalacji Viomi V8 3.5.3_0017. Nie wymaga chmury Xiaomi ani uruchamiania sprzątania. Weryfikuje zapisane `parter.zip` i `pietro.zip` za pomocą tego samego czytnika i walidatora Floor Control, a następnie używa narzędzi `native_room_masks` z [przypiętego wydania publicznego](https://github.com/petec999/viomi-v8-local-map-manager/tree/fad7bd5b955c67a0ed71da4d328d645c40ba8704).

## Uruchomienie

W terminalu dodatku Advanced SSH & Web Terminal (nie przez Core) po zakończeniu bieżących operacji na mapach:

```sh
REF=ff521d9623f9a0e609910d3be5a6020ed36dc2a9
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/viomi/native-preview/native_room_diagnostics.py" -o /tmp/native_room_diagnostics.py
python3 /tmp/native_room_diagnostics.py --self-test
python3 /tmp/native_room_diagnostics.py --floor both
python3 /tmp/native_room_diagnostics.py --apply --floor both
```

Bez `--apply` moduł nie zapisuje PNG. Z `--apply` zapisuje obrazy o nazwach identyfikowanych przez kondygnację, ID mapy i SHA-256 siatki w `/media/viomi-native-rooms/`, czyli **Media HA**, nigdy w publicznym `/config/www`. Stan końcowy `PASS` oznacza wyłącznie przejście ścisłych kontroli diagnostycznych; `SKIP` oznacza brak podstaw do przyjęcia maski. Nie nadpisuje istniejących plików z inną zawartością. Nie usuwa kopii map, nie steruje robotem, nie restartuje usług i nie modyfikuje panelu HA. Zamiast pobierać przypięte źródła, można podać `--toolkit-dir` z lokalnym checkoutem tego samego wydania publicznego.

## Interpretacja i ograniczenia

Kolorowe wnętrza to **kandydaci**, otrzymani z granic obszarów, punktów referencyjnych i progu swobody siatki MRPT. Nie są udowodnionymi natywnymi maskami sprzątania. Szare obszary pozostają nieprzypisane; brak etykiety nie oznacza zakazu wjazdu. Analiza odrzuca m.in. niezgodność zapisanej mapy, niespójny identyfikator, niespójne skróty, wspólne komponenty pomieszczeń i niestabilne maski. W wynikach pozostają wartości `candidate_interiors_only=true`, `room_masks_verified=false`, `navigation_actions_allowed=false`, `snapshot_only=true`.

Oznacza to, że **obrazów nie wolno używać do automatycznego wyznaczania celu jazdy, programowania wirtualnych ścian ani przełączania pięter**. Najpierw porównujemy wizualnie rzeczywisty parter i piętro oraz sprawdzamy powierzchnie nieprzypisane; później osobno kwalifikujemy geometrię nawigacyjną. Bieżąca karta Viomi zachowuje blokadę pokoi i stref, dopóki brak wiarygodnej kalibracji oraz zgodnej mapy. Nie publikować wygenerowanych PNG, surowych archiwów ani współrzędnych pomieszczeń w GitHub.

## Kontrola wersji

Przed integracją w GUI potrzebne są: wynik `PASS/SKIP` dla **obu rzeczywistych archiwów** w HA, ocena fizycznych pomieszczeń, niezależne sprawdzenie granic, następnie odrębny test poprawności odwzorowania współrzędnych i działanie blokad przy zmianie mapy. Ten skrypt nie jest instalatorem działającej karty; nie zmienia `native-preview` v2 ani map zapisanych w Viomi.
