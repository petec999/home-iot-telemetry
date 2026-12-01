# Stały tunel do Home Assistant

`install-tunnel.py` uruchamia oficjalny obraz OpenAI jako lokalny dodatek
Home Assistant Supervisor. Po udanym uruchomieniu włącza autostart dodatku.
Proces działa niezależnie od okna Advanced SSH & Web Terminal.

## Zatrzymany tunel i brak zapisanej konfiguracji

Jeśli zwykły instalator zgłasza brak działającego tunelu i zapisanej
konfiguracji, uruchom tryb konfiguracji w **Advanced SSH & Web Terminal
Home Assistant**:

```bash
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/main/home_assistant/install-tunnel.py" -o /tmp/install-tunnel.py && python3 /tmp/install-tunnel.py --configure
```

Skrypt wykorzystuje dostępne ustawienia i pyta lokalnie o brakujące wartości.
Domyślny adres MCP to `http://homeassistant.local:8123/api/mcp`; zachowuje
wcześniej zapisany adres, jeśli taki istnieje. Klucz jest wprowadzany przez
ukryte pole terminala, bez przekazywania go w argumentach polecenia. Brak
możliwości ukrytego wprowadzania przerywa operację.

Potrzebne dane:

- **ID istniejącego tunelu** ze [strony Tunnels w OpenAI Platform](https://platform.openai.com/settings/organization/tunnels).
  Musi odpowiadać tunelowi wybranemu w dotychczasowym połączeniu ChatGPT.
- **Klucz klienta tunelu** ze [strony API keys](https://platform.openai.com/settings/organization/api-keys),
  z uprawnieniami `Restricted → Tunnels Read + Use`.
  Jeżeli nie zachowała się pełna wartość wcześniejszego klucza, trzeba utworzyć
  nowy klucz dla tej samej organizacji i dotychczasowego tunelu.

Sam obiekt tunelu pozostaje po zatrzymaniu lokalnego procesu. Ta procedura
nie wymaga tworzenia kolejnego tunelu ani kolejnego połączenia w ChatGPT.
Klucz wpisany interaktywnie do zakończonego skryptu mógł istnieć tylko w jego
pamięci; historia poleceń nie zapisuje odpowiedzi na takie pytanie. Instalator
nie przeszukuje historii poleceń ani innych magazynów sekretów.

ID i klucz są przechowywane jako opcje dodatku Supervisor, a adres MCP i flaga
lokalnego HTTP w jego konfiguracji. Klucz nie jest publikowany w repozytorium
ani drukowany w raporcie. Tryb `--configure` odmawia działania, jeśli nadal
działa ręcznie uruchomiony runtime; wtedy użyj migracji opisanej niżej.

## Migracja nadal działającego tunelu

Jeżeli wcześniejszy `tunnel-client-runtime run` nadal działa w jednym oknie
tego samego dodatku terminalowego, w drugim oknie uruchom:

```bash
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/main/home_assistant/install-tunnel.py" -o /tmp/install-tunnel.py && python3 /tmp/install-tunnel.py
```

Skrypt odczytuje wyłącznie wymagane zmienne z jednoznacznie wybranego procesu.
Po uruchomieniu dodatku i potwierdzeniu autostartu kończy pierwotny proces.
Nie należy wcześniej zatrzymywać jedynej sesji zawierającej te ustawienia.

## Co potwierdza zakończenie instalacji

Komunikat:

```text
Dodatek tunelu uruchomiony. Autostart włączony. Możesz zamknąć terminal.
```

potwierdza gotowość lokalnego procesu oraz stan `started` i `boot=auto`
odczytane z Supervisora. **Nie potwierdza jeszcze poprawnego klucza ani
udanej komunikacji z ChatGPT.** Oficjalny klient rozdziela `/readyz` od
stanu pollingu control-plane. Po instalacji trzeba sprawdzić rzeczywisty
odczyt HA przez istniejące połączenie; jeśli nie działa, sprawdzić dziennik
dodatku bez publikowania sekretów.

Samo pobranie skryptu, pojawienie się dodatku lub przerwanie instalatora
przez `Ctrl+C` nie oznacza zakończenia instalacji. Ponowne uruchomienie może
wykorzystać ustawienia, które Supervisor zdążył już zapisać. Konflikt z innym
ID, niezgodną konfiguracją albo aktywnym procesem przerywa instalację.

## Weryfikacja offline

```bash
python3 -m unittest discover -s tests -p test_tunnel_install.py -v
```

Testy używają syntetycznych ustawień oraz podstawionego API Supervisora.
Nie instalują obrazu ani nie łączą się z kontem użytkownika.

## Dokumentacja źródłowa

- [OpenAI: konfiguracja i pochodzenie ID/klucza](https://github.com/openai/tunnel-client/blob/master/docs/end-user-guide.md)
- [OpenAI: uprawnienia klienta tunelu](https://github.com/openai/tunnel-client/blob/master/docs/permissions.md)
- [OpenAI: znaczenie health, readiness i pollingu](https://github.com/openai/tunnel-client/blob/v0.0.21/docs/health.md)
