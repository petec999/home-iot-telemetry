# Home IoT Telemetry

Projekty lokalnej automatyki, telemetrii i diagnostyki domu. Zacznij od katalogu właściwego projektu, a przy wdrożeniu od **[wersjonowanych checkpointów](checkpoints/README.md)**.

| Projekt | Dokumentacja |
|---|---|
| Home Assistant – wspólny pulpit, infrastruktura, diagnostyka | [home_assistant](home_assistant/) |
| Viomi – mapy, pokoje, strefy, kopie kondygnacji | [home_assistant/viomi](home_assistant/viomi/) |
| PV – Solis, Growatt, Grott, Tauron, prognozy | [home_assistant/pv](home_assistant/pv/) |
| HaierPi – diagnostyka CO/CWU i Adaptive w HA | [home_assistant/haierpi](home_assistant/haierpi/) |
| Airwell / Midea – klimatyzacja w HA | [home_assistant/climate](home_assistant/climate/) |
| Haier – urządzenie | [haier](haier/) · [hpi](https://github.com/petec999/hpi) |
| Midea – integracja | [midea-cloud-control](https://github.com/petec999/midea-cloud-control) |
| Liczniki | [zamel](zamel/) |
| Analizy i infrastruktura pomocnicza | [analysis](analysis/) · [docker](docker/) |

## Zasady rozwoju i wdrażania
- `main` to rozwój, nie automatycznie stabilna wersja.
- Każdy checkpoint zawiera identyfikator źródłowego commitu, manifest plików, instrukcję instalacji i rzeczywisty stan testów.
- Używaj pełnego SHA przy instalacji. Wcześniejsze ścieżki i przypięte zależności pozostają dostępne; nie przenosimy plików w sposób łamiący działające instalatory.
- Nie commituj kluczy, tokenów, map domu, prywatnych konfiguracji HA ani historii pomiarów.
- Nowe funkcje trafiają do właściwego katalogu. Zmiany wprowadzamy małymi, opisanymi commitami, z testami oraz instrukcją cofnięcia.

[Dokumentacja sprzed uporządkowania](https://github.com/petec999/home-iot-telemetry/blob/81765729e4ecc54753537671570fd2e2f7f40e5e/README.md).
