# Viomi V8 — checkpoint 2026.12.06-1

**Klasyfikacja: rozwojowy checkpoint źródeł, nie wydanie stable.** Bazą jest commit `005148c0391548bbed06a635c6a09da4c71c5146` z 5 grudnia 2026. Poprzedni punkt odniesienia: [checkpoint/viomi-2026.12.05-0](https://github.com/petec999/home-iot-telemetry/tree/checkpoint/viomi-2026.12.05-0/home_assistant/viomi).

## Zawartość

[manifest.json](manifest.json) identyfikuje 25 głównych plików i 6 konkretnych przypiętych zależności (31 pozycji). Każda pozycja ma pełny commit, ścieżkę, Git blob SHA i kategorię. To wybrany zestaw, nie pełne domknięcie zależności; część starych narzędzi ma własne dynamiczne lub zaszyte zależności. Nie zawiera danych instalacji, archiwów map, tokenów ani kluczy.

[verify.py](verify.py) pozwala pobrać i sprawdzić pliki w osobnym katalogu. Zapisuje je według źródłowego SHA, nie nadpisuje istniejących plików, kontroluje Git blob SHA i kompiluje Python bez wykonywania kodu. Nie ma trybu apply, nie komunikuje się z HA ani robotem. Weryfikuj manifest i skrypt z tego samego zaufanego commitu checkpointu, nie z ruchomego main.

## Sprawdzenie (Linux / HA Terminal, Python 3)

Pobierz **oba pliki z jednego przypiętego commitu checkpointu** do osobnego katalogu; uruchom z tego katalogu:

```sh
python3 verify.py --self-test
python3 verify.py --stage ./sources
python3 verify.py --verify ./sources
python3 verify.py --offline-tests ./sources
```

Pierwszy test jest całkowicie lokalny; stage pobiera źródła z GitHuba. Verify sprawdza istniejące pliki bez sieci. Offline-tests uruchamia wyłącznie dwa jawnie dozwolone samotesty parserów, na danych syntetycznych. Nie uruchamia automatycznie pozostałych skryptów, nawet z flagą --self-test. Nie używaj opcji stage w katalogu działającej integracji. Brak pliku, błąd składni lub niezgodny hash przerywa operację; nie pomijaj błędu.

## Co zweryfikowano 06.12.2026

- Manifest: 31 unikalnych przypięć; odczytano identyfikatory blob z GitHuba.
- Nowy verify.py: lokalnie wykonano --self-test i kompilację; opublikowany blob odpowiada sprawdzonemu plikowi.
- Testy obejmują poprawne staging, ponowne użycie istniejących plików, uszkodzony plik, niedozwolone ścieżki i symlink.
- Pełne pobranie/kompilacja 31 źródeł oraz uruchomienie samotestów obu parserów pozostają do wykonania w środowisku z dostępem do GitHuba. Nie zaliczamy ich jako PASS.
- Nie wykonywano instalacji ani testu sprzętowego tego checkpointu. Wcześniejsze dowody sprzętowe są w [raporcie badań](../../V8-map-restore-research.md).

## Wdrożenie i odtworzenie

To checkpoint źródeł, nie instalator od zera ani backup HA. Nie uruchamiaj po kolei wszystkich historycznych instalatorów. Część pełnych instalatorów zastępuje pliki, które późniejsze migracje rozszerzają. Dla każdej migracji trzeba potwierdzić dokładny stan zainstalowanej wersji i kopię zapasową. Użyj [procedury kwalifikacji wydania](../../docs/RELEASE-GATES.md).

Następny checkpoint otrzyma nowy katalog i nie zmieni tych plików.
