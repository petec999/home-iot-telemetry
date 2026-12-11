# Viomi native room edits: room-management RPC evidence (09.12.2026)

**Goal:** real changes in the robot's EXISTING saved map, for any newly
loaded map whose identity and firmware are supported. This is NOT a
Home Assistant zone-cleaning workaround or a PNG overlay.

## Significant new evidence: use the firmware's own room-edit API if supported

Sources read as research; none has been called on the owner's V8:

1. The historic recorded **Viomi V7** local/cloud MiIO request for a
   native split is method arrange_room, with an object containing lang,
   mapID, pointArr, roomID, type=1. The pointArr holds two endpoints
   encoded as x_y strings, and another captured arrange_room type=0
   joins room IDs. rename_room is a separate array-form method.
   Evidence: https://github.com/Hypfer/Valetudo/issues/570
   (comment by rumpeltux, 2020-08-17).
2. Current public Valetudo ViomiMapSegmentEditCapability.js implements
   splitSegment and joinSegments using sendCommand("arrange_room", ...).
   It uses camel-case mapId and roomId, pointArr [[1,pA,pB]], type=1
   for split and type=0 for join. A separate ViomiMapSegmentRenameCapability
   sends rename_room with array [mapID,1,segmentID,name].
   The code intentionally requests a new map poll after each write.
   Source, examined blob SHA1 a6f9693d89c760a6d46329c5caaf0766d6223047:
   https://github.com/Hypfer/Valetudo/blob/master/backend/lib/robots/viomi/capabilities/ViomiMapSegmentEditCapability.js
   ViomiValetudoRobot source blob SHA1
   326e95887cde8afe6f9eddae7432f33ba09491a2.
3. Valetudo's ThreeIRobotixMapParser uses a specific image-to-vendor
   coordinate conversion, not the PNG raw pixel coordinates.
   Code blob SHA1 78da33d692b0873e4d6a68eaa1f00f73f8b8959e:
   https://github.com/Hypfer/Valetudo/blob/master/backend/lib/robots/3irobotix/ThreeIRobotixMapParser.js
4. Public Xiaomi MiOT descriptions of later Viomi models list native
   split-room / merge-room and metre-scale endpoints. This supports
   the general concept but is NOT proof that those SIIDs/AIIDs apply to V8.
   Example: https://home.miot-spec.com/spec/viomi.vacuum.v48
5. The public Viomi V8 MIoT spec declares only basic vacuum and battery
   services, no map-edit MIoT action:
   https://home.miot-spec.com/spec/viomi.vacuum.v8
   The Python-miio Viomi API documents its area editor as MISSING,
   while allowing get_maps/get_rooms and generic raw_command:
   https://python-miio.readthedocs.io/en/latest/api/miio.integrations.viomi.vacuum.viomivacuum.html
6. Historical first-hand 2020 V8 owner report describes actually using
   the Mi Home UI room-split feature (with wall-to-wall and room-size
   constraints), not a captured V8 JSON wire request:
   https://miuipolska.pl/forum/topic/46920-styj02ym-nowy-robot-mija-2019/page/17

## Additional V8-specific corroboration (still no live split command)

A historical openHAB thread explicitly discussing viomi.vacuum.v8 lists
both arrange_room and rename_room among model-related MiIO method names:
https://community.openhab.org/t/xiaomi-robot-vacuum-binding/31317?page=84
**It is a command list, not a confirmed response from stock V8 firmware
3.5.3_0017.** The same thread warns that unsupported property calls
can silently omit responses.

An older German FHEM thread includes a genuine V8 3.5.3_0017 transcript
for set_mode_withroom (room cleaning), not arrange_room (room editing):
https://forum.fhem.de/index.php?topic=118170.0
It corroborates the *presence of native room IDs* on that firmware,
but must not be misinterpreted as a successful split command.

The documented V7 payload casing and current Valetudo payload casing
differ; the owner V8's exact request schema must be established by
offline stock firmware inspection or original Mi Home plugin traces,
NOT by sending guessed writes to the robot.

An additional read-only firmware signature scanner was implemented:
probe_stock_room_rpc.py (with synthetic tests in GitHub CI).
It reads only previously recovered stock SquashFS images from the
offline firmware directory and checks exact string occurrences in
RobotApp/everest-server using unsquashfs -ls/-cat. Results, if run,
would be *name-presence evidence only*; they cannot prove parameters,
reachable handlers, map edits, or safe persistence. No read has yet
been executed on the owner's stored stock ELF in this stage.

A private HA bridge job has been **prepared** at plan
dcc08d59ed4f442f97c82107e1de4ed2,
approval EXECUTE:c5d9cfc4fd82b742;
running it requires separate explicit owner authorization.
No robot, HA configuration, or saved map files are touched.

## 09.12.2026 — rzeczywisty ARM xref audyt: parser odmówił, brak wyniku

Po oddzielnej zgodzie właściciela wykonano poprzedni plan
a909b4e5db184fb3bdf994d4a7283028 (EXECUTE:8f760063193f6f42)
przez read-only HA maintenance bridge, bez połączenia z robotem.

- Obraz oficjalnego firmware został odnaleziony: 1.
- RobotApp: unsupported_elf_shape.
- everest-server: unsupported_elf_shape.
- elf_programs_inspected=0, native_rpc_dispatch_verified=false.
- robot_accessed=false, robot_commands=0,
  firmware_executed=false, files_modified=false,
  ha_configuration_modified=false.
- Narzędzie zwróciło **returncode 0 mimo nieprzeanalizowania żadnego
  programu**. Jest to bug kryterium sukcesu, nie dowód rozpoznanego handlera.

**Wniosek:** z tego przebiegu nie wynika, że arrange_room jest lub nie
jest rzeczywiście wywoływane. Przed kolejnymi wnioskami konieczny
jest bezpieczny odczyt ogólnych pól nagłówków ELF i naprawa dekodera.

Poprawiono trace_stock_room_dispatch.py: raportuje teraz publiczne
parametry nagłówków (klasa ELF, architektura, liczba sekcji), odróżnia
ELF bez tabeli sekcji (stripped) od nieobsługiwanego formatu, koduje
bezpieczne przyczyny odmowy zamiast publikować arbitralny wyjątek
i kończy się kodem 2, jeśli nie przeanalizował żadnego programu.
Nowe testy: nagłówki ELF32 ARM, nie-ARM, brak sekcji i zero-sukcesu.
GitHub Actions zakończone PASS.

**Nowy plan tylko do odczytu przygotowany — nie wykonany:**
execution ee3a0ef3ba5a4bd28f4a9d1a9b05f558,
approval EXECUTE:664dd96af0300943.
Ten sam zapisany stock firmware; bez zmian /config, map i robota.
Wymaga osobnego zatwierdzenia przez właściciela.

## 09.12.2026 — poprawiony audyt rzeczywistego ARM: 2/2 ELF, 0 xref

Zatwierdzony przez właściciela plan
ee3a0ef3ba5a4bd28f4a9d1a9b05f558
(EXECUTE:664dd96af0300943) **WYKONANY**.
Return code 0, obrazy firmware 1, elf_programs_inspected=2.

- Zarówno RobotApp, jak i everest-server: poprawnie rozpoznany ELF32
  little-endian ARM, 2 segmenty ładowalne każdy.
- RobotApp: po jednym dokładnym, zakończonym NUL wystąpieniu nazw
  arrange_room, rename_room, mapID, roomID, pointArr, roomArr.
  Warianty mapId/roomId: 0. everest-server: brak tych nazw.
- Dla wszystkich analizowanych nazw liczba bezpośrednich 32-bitowych
  wskaźników do łańcuchów: 0; a więc także odczytów A32 PC-relative LDR
  przez te wskaźniki: 0. Bezpośrednich wywołań BL przypisanych w ten
  sposób: 0.
- Brak dostępnych symboli funkcji (defined_function_symbols=0).
  Nie da się nazwać parsera polecenia z tej analizy.
- native_rpc_dispatch_verified=false,
  v8_parameter_contract_verified=false,
  firmware_map_write_authorized=false.
- firmware_executed=false, files_modified=false,
  ha_configuration_modified=false, robot_accessed=false,
  robot_commands=0.

**Wniosek:** nowy parser działa na obu rzeczywistych binariach, ale
zastosowany w tym przebiegu schemat wyszukiwania odwołań nie znalazł
powiązań napisów z kodem. NIE wolno z tego wnioskować, że polecenia są
obsługiwane, nieobsługiwane lub bezpieczne. Sam brak symboli jest
zgodny z obrazem bez eksportowanych symboli i nie dowodzi niczego
o istnieniu funkcji.

Hipotezy techniczne do weryfikacji offline (NIE potwierdzone):
adresowanie relatywne względem PC/GOT, instrukcje Thumb, MOVW/MOVT,
relokacje ELF lub wywołania pośrednie. Należy dodać walidację programu
w narzędziu rozpoznającym także te formy i sprawdzać rzeczywisty parser
parametrów mapID/roomID oraz punktów, bez wysyłania RPC.

Dla późniejszego testu na robocie wciąż obowiązują: kwalifikacja
dokładnego kontraktu V8, kalibracja współrzędnych, spójność natywnego
map ID, pełny backup/rollback oraz osobna zgoda właściciela.

## ARM-level offline trace: next native V8 gate

The owner's explicit read-only firmware signature scan returned PASS
(return code 0) on one authentic stock 3.5.3_0017 image,
with ELF RobotApp and everest-server examined. Exact C-string tokens
found in RobotApp include arrange_room, rename_room, map_plan, pointArr,
roomArr, mapID and roomID. The camel-case mapId/roomId variants were not
observed. Neither room-edit method name was found in everest-server.

This establishes **firmware literal evidence only**, NOT a verified
dispatch path or method invocation contract.

New offline Python module trace_stock_room_dispatch.py (with independent
synthetic ELF32 ARM regression tests) correlates four distinct forms
of evidence: NUL-terminated method literal in a mapped ELF segment,
file-mapped 32-bit pointer to its load address, A32 PC-relative LDR of
that pointer, and optionally defined function symbols/direct BL targets
near the instruction. This is more informative than a plain string scan,
but it still cannot prove correct payload parsing, semantically successful
native room edits, coordinate reference frame, or persistence. It refuses
non-ELF32 ARM, malformed sections, and oversized inputs. It does NOT decode
Thumb, PIC relocations, indirect calls or vendor state machines, and
cannot execute or upload firmware.

The new scanner passed isolated synthetic ELF CI at
https://github.com/petec999/home-iot-telemetry/actions/runs/48266955707 .
No private ARM binary, map, token, or credentials were committed.

**Prepared for a separate, owner-approved, read-only run on the already
stored stock image in HA:** plan a909b4e5db184fb3bdf994d4a7283028;
approval EXECUTE:8f760063193f6f42.
The original plan was EXECUTED (unsupported_elf_shape on both binaries).
A repaired plan was then EXECUTED, producing the 2/2 ELF / 0 xrefs result
described above. Its source was SHA-pinned to a reviewed
GitHub commit, invokes only Python static analysis and unsquashfs -ls/-cat,
never sends miIO/MIoT or shell commands to the vacuum, and never modifies
HA configuration or saved maps.

Success condition for the next gate: locate whether the arrange_room
string has a reachable-looking reference in RobotApp's existing MiIO
command dispatch and identify a candidate parser function. A positive
match is necessary evidence, not proof of safe write execution.
Even if the parser is identified, firmware request key casing, map ID,
coordinate transform, room size/boundary checks and transactional
readback must be independently qualified before live split permission.

## 09.12.2026 — authentic stock V8 PIC + call graph + parser keys

Three successive **READ-ONLY** runs on the one already stored official
3.5.3_0017 image succeeded, with explicit room-edit authorization always FALSE.
Neither HA configuration nor robot maps/files were changed; firmware was NOT
executed and no command was sent to the vacuum.

### 1. ARM PIC method-to-code xrefs, confirmed on actual ELF

The earlier absolute-pointer scanner returned zero because this RobotApp
constructs string addresses with A32 MOVW/MOVT. The new
arm_relative_room_xrefs.py recognized one MOVW/MOVT xref per known token:

| Token | Factory RobotApp code site |
| --- | --- |
| arrange_room | 0x3853b0 |
| rename_room | 0x3853f0 |
| mapID | 0x38a928 |
| roomID | 0x38a958 |
| type | 0x38a940 (seen in parser range; see phase 3) |
| lang | 0x38a970 (seen in parser range; see phase 3) |
| pointArr | 0x38adc8 |
| roomArr | 0x38b20c |

The remaining A32 ADR/LDR+PC and heuristic Thumb candidate forms returned
zero on these exact tokens. All results came from actual stock code and
previously verified C-strings, **not** from private map archives.

### 2. Dispatcher BL calls, calibrated by known map_plan control

arm_room_call_windows.py independently decoded nearby A32 BL targets
for each confirmed MOVW/MOVT string load. The map_plan dispatch case
matches earlier stock 0017 static reverse engineering:

| Command | String site | String comparator BL | Candidate parser BL | Target |
| --- | --- | --- | --- | --- |
| map_plan (control) | 0x3852b0 | 0x3852bc | 0x3852e0 | 0x389cf4 |
| arrange_room | 0x3853b0 | 0x3853bc | 0x3853e0 | 0x38a8e0 |
| rename_room | 0x3853f0 | 0x3853fc | 0x385420 | 0x38b810 |

All three compare against the **same** ELF-internal routine, and all three
show the same relative call offsets. This provides **strong static
dispatcher-to-parser evidence**, though we have not traced a real command
through runtime state or checked firmware save/reload behavior.

### 3. Exact JSON keys within the candidate arrange_room parser

arm_room_parser_contract.py cross-checks the three parser entrypoints
and the known map_plan case. It searches the bounded interval from
0x38a8e0 (candidate arrange_room parser entry) to 0x38b810
(candidate next parser entry). This is an upper bound, not a fully
reconstructed C++ function extent.

Inside this interval, each of these **exact** key names has one
MOVW/MOVT-to-C-string code reference:

| Key | Offset from candidate parser entry |
| --- | --- |
| mapID | +0x48 |
| type | +0x60 |
| roomID | +0x78 |
| lang | +0x90 |
| pointArr | +0x4e8 |
| roomArr | +0x92c |

This confirms the **parser's field-name casing** in stock V8, aligned
with the historic Viomi V7 capture. A further read-only ARM audit
showed that **all six keys** are followed by A32 BL instructions to
the **same ELF function 0x245690**, with call offsets respectively
+0x54, +0x6c, +0x84, +0x9c, +0x4f4 and +0x938 from the
arrange_room parser entry. This independently corroborates a common
JSON field-lookup path rather than merely unused constant strings.
The common routine's precise C++ identity is still only a hypothesis.

It does NOT, by itself, prove JSON value types, field optionality,
the legal enumeration of type, which mapID is expected
(native catalogue vs cloud frame), allowed point ranges,
internal message type, or resulting persistence.

### Consequent, safe code change

native_split_rpc_preview.py now defaults to a dedicated
V8-0017 *static-key* profile using mapID, roomID, type, lang and
pointArr. Older V7/Valetudo variants remain optional research profiles.
The preview has NO send/execute capability and explicitly continues
to report:
native_edit_supported=false,
vendor_map_id_correspondence_confirmed=false,
true_room_split_geometry_confirmed=false,
firmware_map_write_authorized=false.

Test suites validate synthetic ELF method-to-call links, bounded JSON-key
correlation, stale map rejection and both casing variants in CI. The
private room-mask split (K11/Kuchnia) remains a diagnostic plan only.

### Next qualification gates before any device write

- Independently trace type-based split vs join branches and complete
  JSON value types, bounds, native message dispatch and error results.
- Establish identity equivalence between the selected native customer
  map and the mapID expected by RobotApp. Do not equate the cloud map
  object ID or static preview SHA with a navigation map ID.
- Calibrate the actual Viomi pointArr reference frame against the
  archived native grid and real room boundary, not the rendered PNG.
- Verify backout, native persistence, all other maps and virtual walls,
  before a **separately approved** supervised live command. No automatic
  retries of non-idempotent room modifications.

## 09.12.2026 — wartości JSON, gałęzie i granica źródła danych

Zapisany wcześniej autoryzowany, **wyłącznie odczytowy** przebieg
stock RobotApp przez HA (plan b114720c1beb4011aa8858163dc3e885)
zakończył się returncode 0, dwa ELF przeanalizowane, zero poleceń do
robota i zero zmian plików. W wyniku arm_room_value_flow.py:

- Pola mapID, type, roomID i lang mają blisko położone odwołania do
  wspólnego accessor 0x245690. Ich dalsze przetwarzanie zachodzi
  we wspólnym bloku; nie można uczciwie przypisać wszystkich
  późniejszych warunków tylko do lang.
- Dla pointArr oraz roomArr w kodzie parsera są odrębne ścieżki
  zawierające ten sam początkowy ciąg wywołań:
  0x2455c8, 0x1f4364, 0x1ecbfc, 0x1eccac.
  Potem kolejne operacje/gałęzie nie muszą być jednakowe.
- W ścieżce pointArr widać porównania/skoki pętli tablic, np.
  gałąź LE; w roomArr widoczne są oddzielne warunki LE/GE.
  Bez pełnego śledzenia rejestrów i przetwarzania wyniku nie jest
  to dowód semantyki JSON, liczby elementów ani tworzenia pokoju.
- Wynik nie dowodzi, czy stock V8 rozumie type=0 jako połączenie,
  type=1 jako podział, ani czy mapID jest zgodny z natywną
  customer_map_list_path.plan.

Nowy arm_room_parser_phases.py rozdziela właściwy wspólny blok
walidacji pól skalarnych od pętli pointArr i roomArr; nie przypisuje
kodu wspólnego błędnie do pojedynczego pola lang. Został podłączony
do prywatnego, read-only analizatora firmware, a sztuczne ARM ELF
i testy przepływu przeszły GH Actions. **Ten nowy wariant fazowy NIE
został jeszcze uruchomiony na realnym ELF**: kolejny odczyt został
zablokowany przez politykę mostka. Nie podejmowano prób obejścia
blokady. Zatem wszystkie dodatkowe wnioski o fazach pozostają
syntetyczne, a stare, autentyczne sekwencje czterech wywołań
pozostają jedyną kwalifikowaną obserwacją runtime-independent.

## 09.12.2026 — map-agnostic line registration, no vendor-frame guess

Dla przyszłych, nowo wczytanych map opracowano dwa nowe, **inertne**
moduły z testami offline:

- native_frame_registration.py dopasowuje renderowaną mapę do
  referencyjnej siatki MRPT na podstawie >=4 zgodnych punktów
  (jednorodna skala, obrót/odbicie, punkt kontrolny spoza pary
  kalibracyjnej), zawsze związanych z pełnym SHA bazowej mapy.
  Odrzuca zniekształcenia, niejednoznaczne i niekolinearne próby,
  nieaktualną mapę i punkty spoza siatki. Pary punktów są na
  razie wejściem dostarczonym przez zaufany kod; ich faktyczne
  pochodzenie z rzeczywistego obrazu wymaga dodatkowego sprawdzenia.
- native_room_intent.py łączy tę rejestrację z już sprawdzonym
  CCleanRoom↔CAreaGeneration. Oba końce narysowanej linii muszą
  jednoznacznie pasować do dwóch różnych natywnych punktów granicznych
  **tego samego wybranego pokoju**, przy zgodnej tożsamości mapy.
  Dopiero wtedy powstaje prywatny, niewysyłający kandydat
  arrange_room. Brak podziału natywnych obszarów / firmware write.

Testy na sztucznym, ale rzeczywistym formacie MRPT przechodzą także
przy zmianie map SHA, niewłaściwym pokoju, granicy i błędzie ramki
końcowej. Pliki źródłowe w PR są tylko publicznym kodem testowym,
żadnych prywatnych współrzędnych domu lub binariów urządzenia.

**Wciąż niezweryfikowane**: pochodzenie sparowanych punktów obrazu,
układ współrzędnych vendor pointArr, semantyka wartości type,
powiązanie mapID z aktywnym customer map, reakcja robota na polecenie
i trwałość nowego pokoju. Dla każdej nowej mapy potrzebne będzie
ponowne rozpoznanie map identity i źródeł punktów.
Brak uzasadnienia do wysyłania RPC lub modyfikowania zapisanych map.

## 09.12.2026 — public Viomi RPC reference-frame audit and bounded ARM routes

The public Valetudo implementation at pinned commit
[`08162e53081682d56c9e1b053a2df6e579851f9e`](https://github.com/Hypfer/Valetudo/tree/08162e53081682d56c9e1b053a2df6e579851f9e)
provides **reference evidence only**, NOT a qualified stock V8 request:

- `ViomiValetudoRobot.js` assigns join = 0 and split = 1 for its
  `ViomiMapSegmentEditCapability`.
- `ViomiMapSegmentEditCapability.js` sends `arrange_room` with
  `mapId` / `roomId` (lowercase `d`), a `pointArr` cut and
  map ID from `ephemeralState.vendorMapId`.
- `ThreeIRobotixMapParser.js` derives that vendorMapId from the
  parsed 3iRobotix uploaded-map `uniqueMapId`; cut coordinates
  are transformed using **that image's** pixel size and dimensions,
  rather than arbitrary HA PNG pixels or a native MRPT grid index.
- Conversely, our read-only original stock 3.5.3_0017 RobotApp
  parser evidence indicates the exact key strings `mapID` /
  `roomID` (uppercase `ID`). These are **different interfaces
  until independently correlated**. A native customer-map ID cannot
  be substituted for Valetudo's vendorMapId without same-source proof.

Reviewed fixed source locations:
[`ViomiValetudoRobot.js`](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/viomi/ViomiValetudoRobot.js),
[`ViomiMapSegmentEditCapability.js`](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/viomi/capabilities/ViomiMapSegmentEditCapability.js),
[`ThreeIRobotixMapParser.js`](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/3irobotix/ThreeIRobotixMapParser.js).

The new **read-only** `arm_room_parser_phases.py` report can now
identify *direct* conditional/unconditional A32 B instructions whose
targets cross from the shared scalar phase into `pointArr` or
`roomArr`, or between the two array spans. A directly adjacent
unconditional immediate comparison is attached only as candidate
local branch evidence. Each route explicitly reports
`type_value_proven_as_branch_operand=false` and
`branch_reachability_verified=false`. Truncated branch/compare
arrays make completeness false; no route is accepted as semantic proof.

`probe_stock_room_pic.py` exposes a bounded, privacy-safe summary.
Synthetic ARM ELF tests and the normal CI cover the implementation.
**The new phase-route inspector has not been run on the stored
authentic RobotApp ELF in this iteration.** The previous safe HA
bridge attempt for the earlier phase tracer was rejected; no bypass
or robot RPC is attempted here.

Remaining gates: original ELF phase-route run under an approved
read-only execution path, authentic `type` register/stack dataflow,
native vs 3i vendor-map identity, and same-map coordinate registration.
Until then, `firmware_map_write_authorized=false`.

## 09.12.2026 — strict A32 type-return provenance (code and CI only)

`arm_room_type_trace.py` now performs a deliberately narrow **single-path
ARM32 static dataflow scan** after the independently qualified `type`
JSON-key accessor. It marks `r0` as a hypothetical ABI return source and
tracks it only through *recognized* unconditional MOV/MOVW/MOVT, direct BL,
simple SP-relative STR/LDR and immediate CMP followed by conditional B.
It accounts for caller-saved register clobbering at BL and stops on
unknown instructions, indirect calls and any B control-flow fork.

The tool returns candidate compare operands, the exact reason/offset
when tracing stops, and explicit false flags for numeric type identity,
control-flow reachability, actual split/join semantics and device writes.
A syntactically traceable comparison is **not proof** that the value is
the parsed integer `type`: the common JSON lookup might return a handle;
stack aliasing, callee memory effects and untraced paths remain unknown.

`probe_stock_room_pic.py` includes the new read-only evidence block.
Dedicated synthetic ELF tests exercise r0-to-r4, saved stack slots,
clobbers, early branches, unsupported opcodes, and malformed native keys.
The GitHub workflow includes this new suite and a read-only probe
integration test; no original firmware, private maps, credentials or room
geometry were committed.

**Execution distinction:** the source and synthetic tests are suitable
for CI, but the new tracer has NOT been executed on the authentic,
privately stored stock RobotApp ELF in this work session. The earlier
HA bridge policy refusal remains in force. No execution workaround is
attempted, and no robot action or native-map change is authorized.

## 09.12.2026 — separate 3iRobotix/Valetudo frame reference, no V8 wire permission

Added two strictly offline synthetic modules:
`threeirobotix_frame_reference.py` and
`test_threeirobotix_frame_reference.py`. The conversion copies the
**reference math**, not the firmware contract, from the pinned public
Valetudo `ThreeIRobotixMapParser.js` at commit
[`08162e5`](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/3irobotix/ThreeIRobotixMapParser.js).
For its own uploaded 3i map (not MRPT or an HA screenshot), if `W,H`
are image dimensions, `P` is Valetudo's map pixel size, and `X,Y` its
map coordinates, this public reference calculates:

```text
reference_x = X / 100 - (W / 2) * P / 100
reference_y = (H * P - Y) / 100 - (W / 2) * P / 100
```

The **horizontal half-width** appears in both expressions, even for
non-square maps. This is how the reviewed upstream function is written;
it is not independently established as a stock V8 conversion rule.

The new offline module accepts a SHA-bound 3i image frame including
the *observed* uploaded-map vendor ID and bounded image points.
It includes reverse conversion and negative tests for stale image
SHA, mismatched dimensions, impossible scale, nonfinite/out-of-bounds
points, fake proof flags and too-short lines. It outputs *only private
reference geometry*, never `arrange_room` or a serializable RPC payload.
Public summaries omit source IDs, actual map coordinates and map IDs.

### Four independent coordinate identities

| Space | Actual source | Known conversion / restriction |
| --- | --- | --- |
| HA canvas / image pixels | Card render, crop/zoom | UI only; cannot be used directly for `pointArr` |
| Native MRPT grid cells | `carto_slam.data` / `scheme_data.info` | Read-only native occupancy grid; tied to native scheme SHA |
| Native MRPT metric POSE | `CCleanRoom` / `CAreaGeneration` | Can define candidate native boundary; **not proven 3i wire frame** |
| 3iRobotix uploaded-map coordinates | 3i map header + Valetudo `vendorMapId` | Public reference formula above, NOT established stock V8 RPC |

The existing `native_split_rpc_preview.py` still constructs an
**inert shape sample** from native MRPT metric points; its public report
now explicitly records that those coordinates and the native customer
map ID have **not** been proven equivalent to a vendor `pointArr`
frame or 3i uploaded-map ID. Synthetic tests reject spoofed metadata.

Required next evidence: one source-verified 3i image snapshot from the
reference robot, consistent landmarks separately identified in both
the 3i and immutable native MRPT maps, evidence for the 3i
`uniqueMapId`↔native map relationship, and V8 parser semantics.
There is no reason to guess a frame based on similarly shaped maps.
**No robot RPC or native map file was altered or authorized.**

## 09.12.2026 — double-source 3i ↔ MRPT geometric fit candidate

Added `native_3i_cross_frame.py` and
`test_native_3i_cross_frame.py`, both **strictly offline**.

The module keeps the 3i uploaded-map image SHA and the native MRPT map
SHA **separate**. A set of >=4 pairwise distinct, non-collinear landmark
pairs must each reference both expected source identities. It fits
`3i image units → native MRPT grid cells` with uniform scale and
translation, optional rotation/reflection, and independent residual
checks. A tested inverse permits a *private, reference-only* line
expressed in the 3i uploaded-image coordinate system; that line then
passes through the pinned Valetudo reference transform above.

Test cases cover rectangular images, normal and vertically mirrored
geometry, wrong snapshot hashes, repeated or inconsistent landmarks,
out-of-bounds endpoints, and forged authority flags.

**Very important:** the geometric fit tests only numerical agreement
of input pairs. It CANNOT authenticate that the supplied landmarks
were collected independently from a real uploaded 3i snapshot and
a byte-verified native MRPT checkpoint. All such provenance flags
remain FALSE. It does NOT prove that the 3i vendor ID is the same
as the native customer ID, nor does it prove the stock V8 `pointArr`
contract or write/reload persistence. No robot command or firmware
map changes are possible through the new module. Neither a plausible
transform nor a visible room boundary can authorize `arrange_room`.

The remaining practical evidence gate is to obtain a *read-only,
same-session, source-verified* 3i map image/header and independent
landmarks for the exact native map checkpoint, while keeping native
Floor Control locked until map identity is independently verified.

## 09.12.2026 — isolated 3i image block header reader (inert)

`threeirobotix_frame_reference.frame_from_image_block()` adds a
**read-only bytes-in / metadata-out** reader for an already isolated
3i uploaded-map *image block* (NOT the entire zlib-compressed upload).

The public Valetudo `PARSE_IMAGE_BLOCK_HEADER()` code supplies the
40-byte binary layout: a map ID field at offset 4, `valid` at 8,
unsigned width/height at 12/16, floating min/max bounds at 20–32,
and floating resolution at 36. Pixel bytes follow at offset 40.
The new reader requires an expected SHA-256 of the entire private
image block, byte-exact `40 + width×height` length, bounded sizes,
finite bounds, positive resolution, and positive image-block map ID.
It reproduces the public JS positive `Math.round(resolution*100)`
when computing the Valetudo image pixel-size reference.

The `valid` field has no proven meaning for stock V8 room edits.
The image block's map ID is NOT automatically the upload's
`uniqueMapId`, Valetudo `vendorMapId`, or the native customer-map ID.
The returned metadata still requires independent capture and
identity/landmark provenance qualification. Tests use synthetic image
blocks only and reject stale/changed bytes, malformed headers, wrong
dimensions and invalid resolution. **No private image bytes are
persisted or displayed by the module.**

This improves readiness for a future *authorized read-only*
3i-map capture; it does not claim that such a real capture has
occurred, nor does it permit firmware writes or `arrange_room`.

## 09.12.2026 — bounded inspection of an entire compressed 3i upload prefix

New `threeirobotix_upload_probe.py` / `test_threeirobotix_upload_probe.py`
support inspecting a **previously captured** raw 3iRobotix zlib upload in
memory, without any HA/robot interface or disk I/O. The parser is built
against the pinned public Valetudo `ThreeIRobotixMapParser.js`
(`PREPROCESS`, `PARSE_FLAGS`, `BUILD_BLOCK_INDEX`, and the image
block header). It accepts only the 3i status/image *prefix*:

- It requires the caller's SHA-256 of the entire compressed source,
  at most 16 MiB compressed and at most 32 MiB inflated, a complete
  zlib stream, no appended compressed bytes, and no decompression overflow.
  It retains a separate private SHA-256 of the inflated bytes for
  reproducible source-to-block auditing.
- It requires 16-bit flags containing status bit 1 and image bit 2,
  a positive upload `uniqueMapId` at offset 4 and its **first**
  repeated little-endian occurrence at a bounded candidate
  image-block boundary. The 48-byte status size belongs to Valetudo's
  temporary-map fallback, **not an established fixed size for normal
  nonzero-ID maps**. The candidate status span is inferred, constrained
  to 16–4096 bytes, never assumed or treated as complete-map proof.
- It verifies the image block's 40-byte header, byte-exact pixel count,
  its own independent SHA-256, width/height/resolution limits, and
  image header `mapId`. ID equality between the two 3i fields is
  *observational only*. No native customer-map equivalence follows.
- It supports recognizing additional flags only if the next block
  starts at the computed image boundary with a repeated upload ID.
  Extra blocks remain uninterpreted; the tool intentionally **cannot
  claim it decoded the full uploaded map**.

Tests reject malformed flags, changed source bytes, incorrect block
starts, truncated payloads, zlib trailing garbage, oversize expansion,
fabricated evidence flags and stale checksums. Public summary generation
revalidates manifest flag/size relations and all three private SHA formats;
it does not simply trust deserialized data or turn any diagnostic into
room-edit permission. The public summary
omits raw bytes, map IDs, geometry and SHA values. It cannot emit
an `arrange_room` command, edit an image or change the device.

**Evidence boundary:** no authentic raw 3i uploaded-map zlib stream
has yet been obtained for this research iteration. A cloud-rendered
Home Assistant `image.*` entity is not interchangeable with that raw
3i binary stream, and a stock RobotApp ELF is a different artifact.
Synthetic parser tests do not establish device runtime support.
Current native floor identity uncertainty and all room-edit/navigation
guards remain in force.

## 09.12.2026 — strict 3i upload block inventory and segment IDs

Two more **offline-only** source analyzers have been added to the
reference branch, each with synthetic positive/negative tests.

1. `threeirobotix_upload_inventory.py` reproduces the *candidate*
   3i block index ordering from the public Valetudo 16-bit flags
   and repeated `uniqueMapId` delimiter search. A collision of the
   four-byte map ID inside an image, path, or unknown block is rejected
   instead of mistaken for a new block. The number of delimiters must
   equal the declared bit count, and the known image span must agree
   exactly. For a PATH block, the count at offset +8 must agree with
   the published `12 + 9 * point_count` block length. Remaining
   blocks are **not fully decoded**, and even exact delimiter counts
   cannot qualify the stock V8 room grammar.
2. `threeirobotix_segment_evidence.py` parses the public
   `PARSE_SEGMENT_NAMES_BLOCK` record layout when one distinct
   block is present: one-byte map-name length, four unknown bytes,
   32-bit segment count (at most 255), and, for each record,
   one-byte segment ID/name byte length, private name bytes, one
   unknown byte and eight unknown label-coordinate bytes.
   Private names are skipped rather than decoded or retained. Only
   candidate segment IDs are kept in private memory; the public
   report gives a **count only**. Truncated records, duplicate
   IDs, wrong hashes, and unexpected trailing bytes fail closed.

The resulting room IDs are NOT automatically equivalent to the
native MRPT `CCleanRoom` identifiers. The upload's unique ID is
NOT automatically the native customer map ID; the uploaded segment
names/coordinates are not authoritative for a current active map
or for `arrange_room`. Synthetic tests are a grammar check, not
evidence of a real 3i capture or a physical room edit. No map
files, firmware, HA configuration, or robot commands were changed.

Reference upstream:
[`ThreeIRobotixMapParser.js`](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/3irobotix/ThreeIRobotixMapParser.js).

## 09.12.2026 — independent native-vs-3i segment-ID correlation (offline)

Added `native_3i_segment_correspondence.py` and an isolated synthetic
regression suite. This is a source-bound, **purely diagnostic** join of two
existing read-only parsers, not a room mapping for the physical robot.

- The native side selects an immutable map SHA from
  `native_map_catalogue.decoded_catalogue`, decodes its byte-exact
  `CCustomerMapList` and `CSchemeData` and corroborates the exact
  `CCleanRoom`↔`CAreaGeneration` relationship, including original
  native boundary/grid evidence. The target map must be
  `qualified_read_only`.
- The 3i side requires the previously captured, independently SHA-bound
  inflated uploaded-map stream, its checked candidate block index,
  and a complete unique `SEGMENT_NAMES` record table. It retains
  private candidate 3i segment IDs without decoding household names.
- The resulting private comparison reports sorted numerical-ID
  intersection, native-only IDs, uploaded-only IDs, and map-ID **numeric
  equality as an observation only**. All IDs, hashes, names, actual
  geometry and label coordinates are omitted from public reports.
- Full coincidence of every ID, or even equality of the *numbers*
  `native_map_id == uploaded_uniqueMapId`, **does not establish**:
  a common physical map, independent source provenance, live floor,
  the 3i↔MRPT coordinate transform, corresponding physical rooms,
  or a working stock V8 room-edit RPC. Every such qualification remains
  explicitly `false`; this comparison has no commands/write paths.

The synthetic tests intentionally include perfect numeric matches
for *different* native/upload map IDs, partial overlap, zero overlap,
equal numeric map IDs with missing provenance, outdated snapshots,
wrong scheme, altered 3i upload bytes, malformed hashes, duplicate
IDs, and forged proof flags.

The practical next evidence gate is still a genuine, unmodified 3i
uploaded-map capture with independent provenance for the **same**
native MRPT checkpoint. Source-ID correspondence can then be
investigated by separately verified map geometry/landmarks, rather
than by a coincidental room number.

## 09.12.2026 — read-only 3i pixel raster versus segment-name evidence

Added `threeirobotix_segment_raster.py` and synthetic regression tests.
The module verifies the previously indexed image bytes and SHA against
the same uploaded-map source that supplied the independent
`SEGMENT_NAMES` record. It uses the **public Valetudo** reference pixel
interpretation from the pinned 3iRobotix source only:

- `0` = not floor, `1` = unsegmented floor, `255` = wall.
- Other pixel values are possible segment labels; `>=60` is
  interpreted as a displayed active label with `id = value - 50`,
  consistent with the currently reviewed Valetudo implementation.
- Image rows are inverted to the public Valetudo image coordinate
  orientation for **private** bounding-box candidates. Neither the
  source nor the bounding boxes establish an MRPT transform.

The private diagnostic tracks candidate room-label pixel counts,
active-marker counts and bounded image-pixel extents, then compares
their numeric IDs with the separately verified 3i name-table IDs.
It distinguishes labels with no name record and name records with
no corresponding raster pixels. A bounded pixel scan prevents an
oversized source from consuming unbounded resources.

The privacy-safe public report contains only *aggregate segment counts*,
pixel-accounting success and the presence of the source-specific active
marker. It does NOT include raw pixels, map IDs, private room names,
image dimensions, per-room pixel counts, exact bounding boxes, or
source hashes.

**Critical qualification boundary:** this validates the numerical
reference raster and name-table consistency of one uploaded source,
not a proven stock V8 raster grammar, physical floor, native MRPT
room identity, or a valid `arrange_room` request. No hardware writes,
robot commands, or real 3i captures were performed in these tests.

## 09.12.2026 — connected components and inert display-space cut simulation

Added `threeirobotix_segment_topology.py` and
`threeirobotix_cut_geometry.py`, with synthetic regression suites in the
Viomi offline CI. Both operate only on the same independently
SHA-verified inflated 3i uploaded-map image and its checked
`SEGMENT_NAMES` table. They retain source-image geometry in private
memory and do not produce a vendor RPC.

- A bounded, four-neighbor connected-components pass detects 3i
  candidate segments that appear in disconnected islands. The
  classifier follows the reviewed public Valetudo 3i rule, including
  combining active and inactive pixels that map to one segment ID.
  It never silently joins pixels across a row boundary.
- The cut simulator accepts **two integer coordinates in that exact
  original 3i image frame**, rather than arbitrary HA screenshot pixels.
  It requires an originally connected named segment and an entire
  Bresenham cut starting and ending **outside** its candidate mask.
  After removing the source pixels crossed by the line, the mask must
  have exactly two sufficiently large components under BOTH 4-neighbor
  and 8-neighbor connectivity with matching component sizes.
- Tests cover straight valid cuts, source-specific active flags,
  diagonal/row adjacency, slivers, noncrossing cuts, interior
  endpoints, stale map bytes, disconnected source regions, and
  fabricated permission/geometry metadata. Excessive component
  counts are rejected to bound resource use.
- Public summaries omit map IDs, SHA values, room names, exact image
  dimensions, pixel counts of specific rooms, line coordinates,
  bounding boxes and per-component geometry.

**A successful result means only that a proposed line would divide a
candidate 3i display mask under these artificial pixel rules.** It
does NOT validate a stock Viomi V8 `arrange_room` request, map ID,
firmware boundary semantics, 3i↔MRPT coordinate alignment, new native
room creation, physical wall restrictions, or persistent room edits.
`firmware_map_write_authorized` stays FALSE. The authentic raw 3i
uploaded map has not been captured in this work session.

## 09.12.2026 — end-to-end OFFLINE MRPT/3i research gate

The new `native_3i_readiness.py` (with
`test_native_3i_readiness.py`) wires together the independent,
immutable-source, **read-only** checks for:

1. Native stock `CCleanRoom`/`CAreaGeneration` correspondence on one
   byte-verified native MRPT scheme, with a matching saved customer-map
   identity.
2. A separately SHA-pinned raw 3i uploaded-map binary, its structural
   block inventory and candidate named-segment table.
3. Only the *numeric* room-ID overlap between the native and 3i
   sources, without assuming matching numbers denote the same room.
4. The verified source-image candidate raster topology.
5. An optional private, source-image-only cut simulation requiring
   two coherent regions under both 4- and 8-neighbor connectivity.

The public readiness summary retains no household map IDs, room IDs,
names, source hashes, line coordinates, raw pixels or geometry. All
identity/authorization gates remain explicitly **FALSE**, even when
synthetic tests pass: authentic 3i capture provenance, equality of a
3i uploaded `uniqueMapId` and native customer map ID, same physical
active floor, native↔3i landmark registration, original stock V8
`type`/`pointArr` semantics, and device persistence/rollback.

The source and unit tests have no robot controls, filesystem writes,
network calls or HA mutation. A valid *offline simulation* cannot be
promoted to `arrange_room` or to a native map writer, even by setting
metadata flags manually. GitHub CI checks stale IDs, changed payloads,
invalid/incomplete cut inputs, and forged write authority.

### Live reference-unit state separately observed, 09.12.2026

A non-mutating HA entity read found the local Viomi vacuum docked with
battery at 100%, but `sensor.viomi_v8_local_current_map_id` was
`unknown`, the Floor Control state had `review=1`,
`busy=0`, `pending=0`, and no confirmed floor. Its message reported
an incomplete map. **This is current-state diagnostic evidence, not
evidence of a raw 3i uploaded-map capture**. No robot commands or
floor selection were issued as part of this check.

### Next evidence, not permission to bypass safeguards

The first truly new hardware-data gate requires an authentic,
read-only, same-source 3i uploaded-map capture from a permitted owner
workflow. Only after independent source provenance, map identity and
landmark registration are established would it make sense to qualify
the exact stock V8 RPC request and persistence behavior.
Existing Floor Control and navigation locks must remain active.

## Critical distinctions; do not infer missing contracts

- The captured Viomi V7 and current Valetudo RPC objects differ in key
  capitalization (mapID/roomID vs mapId/roomId). V8's **actual accepted
  case and parameters are NOT independently verified** here.
- Native customer-map ID, source scheme ID, cloud map image ID and
  Valetudo's ephemeral vendorMapId may differ. Never substitute one
  without an independently matched same-map reference.
- User-saved PNG-cut endpoints at (about 231,148)-(231,183) are image
  pixels and CANNOT be placed directly into vendor pointArr. Do not
  calibrate from a preview legend/crop without proving scale, offsets
  and y direction using multiple verified native anchors.
- The GUI's "K11" is a candidate diagnostic mask label, NOT proven
  to be the native room ID to pass in the command. From authentic
  archives we have independently established eight room↔area matches,
  but not yet associated the saved PNG cut with one native room's
  command frame.
- The firmware may reject a split whose line does not cross the
  entire physical room boundary or results in a region too small.
  Never interpret a return value alone as successful map persistence.
- Binary files CSchemeData and CCustomerMapList are already proven
  *byte-exact no-op* on both saved floors; that remains valuable for
  strict readback/backup and offline changed-map diff, regardless of
  whether native RPC edits are supported on this firmware.

## Concrete safer implementation path

1. **Non-mutating capability evidence:** inspect existing V8 firmware
   and/or exact Mi Home plugin offline for room-edit method name,
   dispatch, exact map ID and line coordinate contract. Do not send
   guessed mutating commands just to discover whether they exist.
2. **Read-only map crosscheck:** correlate native room ID, active map ID,
   the Mi Home/Valetudo vendor map frame and saved native occupancy
   frame. Anchor points, room polygons and source map SHA must agree.
3. **Offline serializer:** build a strictly bounded, versioned
   *proposed* split intent (map identity, native room ID, 2 metric
   endpoints, requested name, expected original snapshot), with a
   preview of V7 and current Valetudo wire shapes. Mark it
   RPC_PROFILE_UNCONFIRMED and device_write_authorized=false.
   NEVER install an arbitrary raw-command UI.
4. **Read-back verifier:** compare independently captured before/after
   native room IDs, areas, doors, customer plans and source map grids;
   confirm one new native room, correct geometry, unchanged other maps,
   unchanged restrictions, and consistent persisted archive after
   a controlled map reload.
5. **Explicit supervised hardware test only after profile qualification:**
   separate user approval, docked robot, complete native archive backup,
   verified rollback and physical supervision. No automatic retries of
   non-idempotent room modifications. No other map, floor selection or
   robot motion commands.

**Current status:** native RPC on V8 = UNQUALIFIED; native binary write to
device = UNQUALIFIED; all tools introduced for this milestone are
inert/read-only. Source URLs are public; no household map details
or hardware credentials have been committed.

## 09.12.2026 — explicit raw raster to native-grid projection

The independent source-space cut simulator uses raw row-major integer
cells (column, row), whereas the cross-frame calibration accepts
continuous Valetudo map units. These are **not interchangeable**.
The pinned [public parser, lines 242–247](https://github.com/Hypfer/Valetudo/blob/08162e53081682d56c9e1b053a2df6e579851f9e/backend/lib/robots/3irobotix/ThreeIRobotixMapParser.js#L242-L247)
inverts the row index as height - row - 1. The new
`raw_cell_center()` explicitly converts to
((column + 0.5) * pixelSize, (height - row - 0.5) * pixelSize).
The half-cell convention is our private diagnostic convention, not a
verified stock RPC or browser canvas transform.

`qualify_raw_geometry()` requires four or more double-SHA-bound raw
cell/native-cell witnesses. `project_source_cut()` checks the image
frame and image SHA against the original upload index, reruns the
cut simulation on the original inflated bytes, requires the complete
same simulation, and projects the two raw cell centers into the
registered native grid. Restored calibration coefficients are also
refit from the retained original witness pairs to reject drift.
Private coordinates and hashes are never sent to the public summary.

Synthetic non-square raster, mirrored Y, asymmetric witness,
stale-byte, different-image, and altered-fit cases are covered by
`test_native_3i_cross_frame.py` in the existing offline CI.
This provides one consistent coordinate path for offline review.
No authentic reference-unit 3i upload or independently measured native
landmark pairs have been obtained. No native room boundary or actual
stock V8 pointArr contract is established by this result, and all
hardware, persistence and navigation authority remains false.

## 9 December — targeted rename research and readback guard

The new `arm_room_rename_contract.py` independently correlates four
dispatcher cases, uses the next set_newmap candidate entry as a bounded
upper limit for rename_room, and inventories direct calls, shared
arrange_room call targets and nearby small register constants. Classic
ARM PLT entries are correlated with actual R_ARM_JUMP_SLOT relocations
where available, not guessed from a function address. These observations
are not proof of array element meanings, exact function boundaries or
reachable runtime behavior. The static audit remains to be run against
the pinned original firmware.

`native_rename_guard.py` verifies supplied before/after native archive
bytes for a name-only change. It requires the original map identity,
byte-exact catalogue decoding, qualified map structures and the same
native room/area binding before and after. Only the target room name,
its active catalogue mirror, and optional exact matching name copies
in cleaning-plan room records may change. Different plan-specific names,
all other rooms, geometry, IDs, non-catalogue files and restrictions
must remain unchanged. This is a conservative readback policy, NOT
proof of the firmware's plan-name propagation semantics, persistence,
or permission to write. Synthetic fixtures cover active and inactive
maps, stale identity and unrelated mutations.

## 9 December — original stock V8 rename parser audit completed

The individually approved, SHA-verified offline audit of the saved
official 3.5.3_0017 firmware completed with returncode 0. No firmware
execution or robot access occurred.

The independently matched dispatcher candidates bound rename_room at
0x38b810 and the next set_newmap entry at 0x38bc94 (1156-byte
candidate interval, not a proven exact function extent). Forty call
sites were found without truncation. No whitelisted named room-edit
key references occurred in this interval. At offsets +0x24 and +0x3c
there are direct BL calls to 0x245690, the previously observed
arrange_room common key-accessor candidate. At +0x50 and +0x64,
direct calls to 0x245628 have nearby unconditional MOV r1,#0 and
MOV r1,#1 respectively. This helper is called five times in the
interval. At +0x90 a call to 0x1f4364 has a nearby r1=2, which
must not be conflated with an array-index call to 0x245628.
No usable jump-slot import relocation evidence was available.

These findings are consistent with a positional array parser but
do not establish the argument container, complete array length,
index-to-field mapping, numeric/string value types, or reachable
runtime behavior. The interval may contain adjacent compiler code.
The next targeted static task is to inspect the shared 0x245628
helper and trace its returned values into the rename-specific
calls, particularly 0x38d180, without inferring semantics from
addresses alone. The stock V8 RPC, map ID equivalence, name
propagation and persistence remain unqualified. The separate
native rename readback guard and all device write interlocks remain
unchanged. No private room data, map files or HA configuration
were changed or exported.

## 9 December — original rename parser argument flow, targeted ARM audit

The individually approved, SHA-verified offline job completed with
returncode 0. All thirteen required direct call sites were independently
rechecked, and ten fixed factory-code windows were read. The returned
instruction words were disassembled as A32 with LLVM 17; no vendor code
was executed. No firmware or private native map data was changed.

The indexed helper at 0x245628 has a complete return path ending at
0x24568c. It loads the child pointer at input object offset +8, follows
the next pointer at node offset +0 while decrementing the signed index
argument r1, stops when index <= 0 or the node is null, and returns the
node in r0. This is strong direct evidence of zero-based positional
access (cJSON-like representation), not simply a nearby MOV constant.

The rename candidate beginning at 0x38b810 contains its normal return
at 0x38bae0; a different function prologue begins at 0x38bae4. Thus the
earlier 1156-byte interval up to set_newmap also contains adjacent code.
Do not attribute its last seven direct calls to rename_room.

Static argument flow within the first function:

- At 0x38b834 and 0x38b84c, the two named-accessor calls use fixed
  string addresses 0x431738 and 0x431b18. Their literal text was not
  read by this instruction-only audit. The second returned object is
  the common input to every indexed-accessor call in this function.
- Index 0 is read at 0x38b860 and retained at fp-0x20. Its node field
  +0x14 is subsequently passed to 0x337354 (call 0x38b8c8), whose
  observed body stores the value at message object offset +4.
- Index 1 is read at 0x38b874 and retained at fp-0x24. Its field +0x14
  is compared with a counter initially zero at 0x38b8f0; BLE exits
  the loop. The pair cursor starts at 2 (0x38b880).
- Each iteration reads indices cursor and cursor+1 through 0x245628
  at 0x38b900 and 0x38b91c. The first node's field +0x14 is passed
  to 0x3378fc at 0x38b94c, which stores it into offset +4 of a record.
  The second node's field +0x10 is passed to 0x38d180 at 0x38b960,
  whose body obtains/allocates a 24-byte object and passes that value
  to 0x1e0330 through its field +0xc. These are consistent with
  cJSON-style integer and string-pointer fields and record setters,
  not proof of accepted encodings or type validation.
- The loop increments cursor by two and pair counter by one, then
  branches back to the comparison. A separately stored literal 1
  at 0x337420 writes message offset +8; it is not the input count.
- After the loop, the parser constructs an internal envelope with
  constant 0x1107 at 0x38ba1c, and passes the local envelope to
  0x1f3de8 and 0x1f3da0 at 0x38ba60 and 0x38ba90. The consumer and
  persistence path are not yet established.

This substantially corroborates a flat positional candidate
[mapID, count, roomID, name, ...], with one numeric/text pair per
count, rather than a fixed four-element-only grammar. The first
numeric value's semantic identity as the native customer map ID,
the record ID namespace, exact named outer keys, encoding limits,
missing/wrong-typed element handling, message consumer, saved-map
write and reload behavior remain unverified. In particular, observed
indexed reads do not demonstrate safe malformed-input handling.
No live trial, command retries, or hardware write permission follows.
The existing readback guard stays in place. Next: read only the
two exact whitelisted outer-key literals, correlate the message
0x1107 consumer with independently established handler code and
check storage behavior before considering a separately approved
supervised test.

## 9 December — original rename envelope and message dispatch candidates

The individually approved, SHA-verified offline job completed with
returncode 0. Both exact outer JSON key literals were independently
matched: 0x431738 is "id" and 0x431b18 is "params". In conjunction with
the preceding indexed-accessor and pair-counter analysis, this supports
a provisional MiIO rename request with params [mapID, count, roomID,
name, ...]. It does not establish the numeric map/room identity namespace
or accepted text encoding. No request was sent.

The bounded executable-segment scan found four A32 MOVW loads of
0x1107, three with nearby register comparisons. The instruction windows
show two direct equality branch candidates:
- 0x21b820 MOVW r2,#0x1107; 0x21b824 CMP r3,r2;
  0x21b828 BEQ 0x21b90c.
- 0x225984 MOVW r2,#0x1107; 0x225988 CMP r3,r2;
  0x22598c BEQ 0x225e58. A second load at 0x225990 and comparison
  at 0x225994 lead to a BHI at 0x225998, consistent with a dispatch
  decision tree, not a third equality handler.
- The known producer at 0x38ba1c loads and stores the message constant.

These are candidate dispatch branch targets, not independently
established function entries or confirmed runtime consumers. The
reported MOVW/PC-literal patterns were not truncated, but are not an
exhaustive search for all possible instruction encodings or switch tables.
The two envelope helper windows call 0x1f9240 and 0x1f9364, with r2
set to 0 at the call in 0x1f3de8 and 2 in 0x1f3da0. Their semantics
are not proven.

The exact NUL-delimited catalogue/scheme filename search found zero
matches for the four tested spellings. This is not evidence that the
firmware never persists maps: formatted paths, embedded suffixes,
other binaries and indirect file operations were not covered.

Next inspect the two dispatch branch targets, their surrounding
control-flow and direct callees, and the shared envelope helper.
Keep caller/consumer identity and persistence hypotheses distinct.
All firmware/map-write and navigation gates remain false. No robot
commands, firmware execution, native map or HA configuration changes.

## 9 December — original rename dispatch target windows

The individually approved, SHA-verified offline job completed with
returncode 0. Both equality branches were reverified.

- Entry into branch A at 0x21b90c loads two stack-local arguments,
  calls 0x21d780 at 0x21b914, and branches unconditionally to the
  shared exit at 0x21b95c. The sequentially adjacent calls at
  0x21b924 and 0x21b934 (to 0x21d9e8 and 0x21dd80) belong to
  other branch blocks, not to the observed direct rename path.
  At the beginning of 0x21d780 the bounded window observes calls
  to 0x30b868, 0x3dc060, 0x21eba8 and 0x1f4364. Their complete
  semantics and the resulting actions remain unknown.
- Branch B at 0x225e58 loads MOVW r3,#0x1ce and branches to
  0x225f78. The target beyond this branch was not included in the
  bounded read. It is not evidence that a room was written.
- The envelope object helper at 0x1f9240 shows conditional
  initialization-like calls; the selector at 0x1f9364 checks
  results of shared helper lookups, with paths to 0x1f9804 and
  0x1f9314. No end-to-end envelope consumer was verified.

The ten storage/class substring probes returned zero matches in
non-executable PT_LOAD segments. IMPORTANT LIMITATION: this scan
excluded executable PT_LOAD segments, which can contain read-only
data (including native C++ type names and path strings). It also
examined RobotApp alone. The negative result therefore cannot rule
out the literals in RobotApp or another factory binary. A subsequent
storage scan must cover all mapped file-backed segments, including
RX, and both RobotApp and everest-server, with separately bounded
cross-reference reporting. No need to search live household data.

Next prioritize the actual branch A callee and the shared branch B
target; distinguish adjacent code from reached paths and identify
the process/component responsible for the saved native catalogue.
No device access, firmware execution, native map or HA configuration
changes occurred. All device-write and navigation gates remain false.

## 9 December — corrected storage search and bounded consumer follow-up

Added reusable offline `arm_room_rename_consumer.py` with synthetic
RX/non-executable string fixtures. Unlike the preceding negative
storage probe, it searches every file-backed PT_LOAD segment, including
RX. It reports fixed known fragments, RX hit counts, bounded enclosing
printable-string counts, and capped A32 MOVW/MOVT address-construction
candidates without exposing the full strings. No reachability or
storage-path completeness is claimed. The next approved runner will
apply the same search to both stock binaries. RobotApp-specific
analysis independently rechecks both dispatch targets, records the
bounded 0x21d780..0x21d9e8 span and four additional fixed helper/branch
windows. These are not verified complete functions or an executed
control-flow trace. Real factory data analysis is still pending.

## 9 December — corrected two-component storage search completed

The individually approved, SHA-verified offline job completed with
returncode 0. Both RobotApp and everest-server were inspected across
all file-backed PT_LOAD segments, including RX. The original source
image was reverified at completion. No firmware execution, native
map writes, robot commands or HA configuration changes occurred.

RobotApp contained one occurrence each of carto_slam.data and
resume_data.info, with candidate MOVW/MOVT sites at 0x2102a0 and
0x210308. It contained none of the six tested native class-name
fragments, customer_map_list_path or scheme_data.info.

In contrast, everest-server contained:

| Fixed fragment | Raw hits | Candidate A32 MOVW/MOVT sites |
|---|---:|---|
| CCustomerMapList | 53 | 0x2b6d28, 0x2b6e94 |
| CCustomerPlan | 47 | 0x2b6048, 0x2b61b4 |
| CCleanRoom | 38 | 0x2b6380, 0x2b64ec |
| CRoomCleanPlan | 43 | 0x2b66b8, 0x2b6824 |
| CSchemeData | 39 | 0x2e979c, 0x2e97d8, 0x2e982c, 0x606910, 0x606a30, 0x606a88 |
| CAreaGeneration | >=64 (cap reached) | none in bounded enclosing-string scan |
| customer_map_list_path | 1 | 0x24cf40 |
| scheme_data.info | 3 | 0x24eba0, 0x255b54 |
| carto_slam.data | 2 | 0x22795c, 0x227dc4, 0x32c598, 0x4e28e8, 0x4e43f8, 0x4e4508 |
| resume_data.info | 1 | 0x227a48, 0x334718, 0x335c80 |

All listed fragment hits occurred in RX. These are string hits and
candidate address constructions, not established function calls or
proven file-write operations. The contrast is strong evidence for
prioritizing everest-server in native catalogue/serialization
research instead of continuing to search RobotApp alone.

The RobotApp 0x21d780..0x21d9e8 bounded handler span includes nested
iteration, per-record helper calls and cleanup paths, and an ARM return
candidate at 0x21d9e4. Its calls include 0x250748, 0x25056c and
0x2221d0; these are not independently identified as map mutations.
The second branch's shared block at 0x225f78 is MOV r0,r3 followed by
stack restoration and return at 0x225f80, consistent with returning
the mapped constant 0x1ce rather than performing a map write there.
Adjacent functions beyond that return are excluded from this conclusion.
The envelope helper at 0x1f9804 ends at return 0x1f9848 and clears a
field at +0x18 after optional cleanup; its later neighboring function
must not be treated as part of the same entry.

Next prioritize everest-server: independently qualify the known
catalogue and scheme string reference sites, inspect relevant
defined-symbol and RTTI evidence (fixed class names only), and
correlate its command/message dispatch with the verified RobotApp
request. The component containing the relevant literals is now
located; actual write call flow, map/room identity, accepted request
semantics and persistence are still unverified. All write/navigation
interlocks remain false.

## 9 December — everest-server storage references and selector correlation

The individually approved, SHA-verified offline job completed with
returncode 0. No firmware execution, native map or HA configuration
changes, or robot commands occurred.

All three previously discovered path-string reference sites were
reverified and their bounded instruction windows inspected:
- Catalogue at 0x24cf40: nearby direct calls to 0x24b564,
  0x207190, 0x20593c and 0x205bb8. A similar call sequence follows
  in the same window. These may assemble strings or paths; none is
  independently qualified as a file write.
- Scheme at 0x24eba0: direct calls include 0x206e60, 0x256884
  and 0x2b9edc, with loop/branch candidates.
- Scheme at 0x255b54: calls include 0x207190 and 0x20593c,
  also observed near the catalogue reference, followed by
  0x6a854c, 0x20716c and 0x2b5f28. The latter path merits
  further bounded inspection. Shared callees alone do not prove
  serialization or save semantics.

The ELF decoder exposed zero defined symbols/functions in
everest-server; no reliable symbolic function names can be assigned
from that evidence. The bounded selector scan found two A32 loads
of 0x1ce and one adjacent equality-branch candidate, at 0x2af0f4
leading to 0x2af718. The target's first 96 bytes include a call
to 0x206e9c at 0x2af730, object/record-related memory accesses
and a backward conditional branch at 0x2af774 to 0x2af750.
No 0x1107 load was observed by the implemented MOV/MOVW pattern.
The 0x1ce result corroborates the earlier RobotApp constant
mapping and identifies a concrete next receiver candidate, but
does not establish the intervening IPC transport or a reached
rename handler.

Next concentrate on the 0x2af718 case: establish its bounded
control-flow and downstream calls, then correlate its decoded
record fields against the already understood native room/catalogue
structures. Separately qualify the actual catalogue persistence
routine. Avoid treating the shared string helpers or selector
constant alone as a proven save path. No device write or navigation
permission follows from this audit.

## 9 December — bounded branch exploration for the everest selector

Added `arm_everest_case_trace.py` and synthetic branch tests to
avoid inferring execution from sequential adjacent code. The module
reverifies the observed 0x1ce equality case and the three storage
reference candidates. It explores direct A32 branch successors in a
fixed range, considers both predicated outcomes, reports call-return
continuations only as hypotheses, and stops on indirect PC writes,
interworking or unsupported instruction classes. Instruction/edge
budgets and unresolved frontiers are explicit. This is not a complete
ARM disassembler or CFG and never executes firmware.

It also reports capped reverse direct-BL candidates for the selected
storage-related nearby prologues and the case's direct callees.
A nearby push-LR instruction is not an established function entry,
and reverse callsite word matches do not establish reachability.
Real-data audit pending; persistence and map-write gates unchanged.

## 9 December — bounded Everest 0x1ce case exploration completed

The individually approved, SHA-verified offline job returned 0.
The structural A32 exploration visited 37 instruction addresses,
with no remaining worklist or bounded-range exits. It observed one
direct BL, at 0x2af730 to 0x206e9c, a backward conditional branch
at 0x2af774 to 0x2af750, and the shared exit path through 0x2af164
and 0x2af1fc to the return at 0x2af204. This is a bounded structural
trace, not a proof of runtime execution or a complete interprocedural
CFG. The instruction sequence appears to construct an object and
copy fields from a record before returning it. No direct storage
function call was identified in the traced case.

The 0x206e9c window contains repeated classic ARM PLT-like instruction
triplets and the reverse scan finds 1194 direct BL word matches to
that entry (reported sites capped at 24). It is therefore a poor
specific room-save anchor; its exact imported function has not been
resolved. Do not equate the case's returned object with an executed
rename or a persisted catalogue.

Reverse direct-BL candidates associated with storage references:
- Nearby catalogue prologue candidate 0x24cd34: zero.
- Nearby scheme prologue candidate 0x24ea98: zero.
- Nearby scheme prologue candidate 0x255880: two, at 0x255e6c and
  0x2dbdc4.
- 0x2b5f28: two, at 0x24e0b4 and 0x255bb8.
- 0x24b564: nineteen, including all three storage-reference
  neighborhoods. Shared use suggests a more general helper.

A nearby prologue is not necessarily the actual function entry;
zero direct BL matches do not rule out indirect dispatch, different
entrypoints, or tail calls. All candidate BL counts are instruction
word matches, not a runtime call graph.

Next prioritize 0x255880, 0x2b5f28 and their low-fan-in callers,
and identify native class registration/serialization references
from the known CCustomerMapList and CCleanRoom strings. Investigate
object-type/handler registration or indirect dispatch separately
from the 0x1ce object construction case. Do not repeat broad scans
of already confirmed parser keys. Actual name mutation, accepted
map/room ID namespaces, storage path and reload persistence remain
unverified. No firmware execution, native map or HA configuration
changes, robot access or commands occurred. All write/navigation
interlocks remain false.

## 9 December — sectionless ELF dynamic import resolution

The previous Everest trace identified a classic PLT-like stub at
0x206e9c but could not use section-based symbols. The new offline
`arm_everest_dynamic_imports.py` reads PT_DYNAMIC and file-backed
DT_JMPREL, DT_SYMTAB, DT_STRTAB entries directly, with bounded
REL/RELA and R_ARM_JUMP_SLOT validation. A classic A32 PLT
instruction sequence must resolve to an actual imported relocation
slot before assigning the imported name. Unknown stubs stay unknown.

The analyzer annotates the three qualified storage-reference
neighborhoods and twelve bounded windows around low-fan-in
storage callsites and class-reference candidates. Synthetic
sectionless ELF fixtures cover REL/RELA, duplicate slots, absent
terminators and unmapped data. Actual import names, storage
semantics, complete call flow, and rename persistence remain
unverified until the pinned stock ELF is inspected. No robot
access, firmware execution, map modifications, or write authority.

## 9 December — actual sectionless Everest dynamic import audit completed

The individually approved, SHA-verified offline job returned 0.
The PT_DYNAMIC parser recovered 727 R_ARM_JUMP_SLOT relocations
and 727 named undefined imports without using section headers.
This is import identity evidence, not proof of executed calls.

The previously unresolved PLT entry 0x206e9c is
std::__cxx11::basic_string::_M_create (string storage allocation),
not a specific room-save routine. Catalogue-path preparation at
0x24cf40 calls basic_string::append(const char*), the move
constructor, swap, and operator delete. Scheme path 0x24eba0
calls basic_string::find. These are string operations, not writes
of a native serialized object. The scheme-related path at
0x255b54 includes basic_string::_M_replace, append, move
construction and cleanup, then calls the import system at
0x255bb0 (PLT 0x20716c), after local callee 0x6a854c and before
local callee 0x2b5f28. The actual command argument is unknown;
do not infer deletion, copy, rename, save or restore from the
import name alone, and do not execute or reproduce it.

The CCleanRoom and CCustomerMapList class-reference windows
at 0x2b6380 and 0x2b6d28 call
mrpt::utils::TRuntimeClassId::derivedFrom(const char*) and
MRPT atomic reference-count operations. Their paired references
at 0x2b64ec and 0x2b6e94 include mrpt::format, ostream helpers,
logic_error construction and __cxa_throw. They are consistent
with runtime type checks and exception paths rather than
identified native serialization entrypoints. Defined-symbol
evidence remains absent. The 0x255e6c call to 0x255880 is followed
by __cxa_end_catch; prioritize the other callsite at 0x2dbdc4
without assuming either runtime path is executed. The prefix of
0x2b5f28 resembles initialization of an object (calls 0x2b5bd8,
stores fields and returns), not a proven writer.

Next, prioritize relocation-backed file/stream/MRPT serialization
imports rather than generic helpers: locate actual direct callsites
in the relevant native object code, qualify candidate function
boundaries and distinguish read versus write paths. For the
system call, inspect only bounded static argument provenance and
known file-operation categories; suppress arbitrary strings and
never run the command. Correlate any future storage evidence
with the selected native customer catalogue and preserve the
existing readback guard. No robot command, firmware execution,
native map write, or HA configuration change occurred. Write
and navigation interlocks remain false. Actual rename behavior,
ID namespace equivalence and persistence are unverified.

## 9 December — relocation-backed native storage callsite inventory

Added `arm_everest_storage_calls.py` to avoid further treating
generic string helpers as save routines. It classifies only named
relocation-backed PLT imports for file I/O, filesystem operations,
MRPT object/stream serialization and C++ file streams. It does not
assume an open mode or execute any library function.

The optional PT_ARM_EXIDX reader validates file-backed EHABI entries
and signed PREL31 addressing. These intervals are independent
address evidence, NOT exact function boundaries: compilers/linkers
can coalesce adjacent entries. Missing or unqualified index data
keeps valid import counts but suppresses interval correlations.
The direct A32 BL scan correlates eight already observed anchors
with I/O candidates in the same interval or at most two direct
interval edges away, with explicit worklist/sample caps. These
are structural word matches, not a proven runtime call graph.

The audit also captures only the bounded scheme-related system()
argument setup and preceding helper window, without outputting an
unknown command string or executing it. Synthetic sectionless
fixtures test the import relocations, unwind boundaries, path
correlation, refusal of malformed indices and no-index fallback.
The real-data run is separately authorized. Persistence,
map/room ID identity and native write/navigation remain unqualified.

## 10 December — relocation-backed native storage audit completed

The individually approved, SHA-verified offline job returned 0.
All 727 named dynamic jump slots were correlated with classic A32
PLT entries. The valid PT_ARM_EXIDX contained 11648 entries,
including 1952 cantunwind entries and zero Thumb entry markers.
The scan found 32873 direct interval edges without hitting its
global edge limit. Unwind intervals can combine functions; these
numbers are not a complete or runtime-verified call graph.

The I/O inventory selected 55 imported names/PLT entries.
It counted 84 direct BL word matches for
mrpt::utils::CStream::WriteObject(const CSerializable*),
118 for the two ReadObject overloads, 84 for file-output-stream
imports (including constructors/destructors/close) and 32 for
file-input-stream imports. These are counts of static call words,
not observed file operations or numbers of unique functions.

The strongest specific storage correlation is the scheme-path
anchor 0x255b54, in unwind interval 0x255880..0x255d3c, with
direct callsite 0x255c74 to interval start 0x252e18. This interval
contains CFileOutputStream construction at 0x252e3c, open at
0x252e58 and close at 0x252e80. The import inventory independently
reports CStream::WriteObject at 0x252e78, between open and close.
This is strong static evidence of a native MRPT object file-output
routine. Its actual object class, pathname, open mode, success/error
paths and callers require qualification. It is not yet a verified
CCustomerMapList writer. The scheme caller anchor 0x2dbdc4 connects
to 0x255880 and then the same file-output interval.

The CCustomerMapList class-check interval 0x2b6ce0..0x2b7018 calls
CStream::ReadObject() at 0x2b6cf8; the CCleanRoom class-check interval
0x2b6338..0x2b6670 calls that same overload at 0x2b6350. This
independently corroborates the preceding runtime class-check evidence.
The catalogue-path anchor belongs to 0x24cd2c..0x24d0b8, correcting
the earlier nearby-prologue candidate 0x24cd34. No selected I/O
import route was reported within the bounded two-hop scan from
that interval. Absence of a reported route is not proof of no write:
coalesced intervals, virtual dispatch, indirect calls and depth
limits remain. The 0x1ce object-case interval also had no selected
I/O correlation. Scheme-related system() argument remains unknown;
no command was executed or exported.

Next prioritize the complete bounded routine at 0x252e18, its
direct callers, argument provenance and the source of the object
passed to WriteObject. Also qualify the analogous input routine
near 0x255d80..0x255dcc and examine callers of the corrected
catalogue-path interval. Distinguish scheme output from catalogue
output and ordinary serialization from a reachable rename commit.
No firmware execution, native map or HA configuration changes,
robot access or commands occurred. Persistence, native map/room
ID equivalence and write/navigation authority remain unverified.

## 10 December — complete writer inventory and native descriptor candidates

The individually approved, SHA-verified offline job returned 0.
The direct A32 scan accounted for all 84 WriteObject call-word
matches in 27 unwind intervals, of which ten also contain a
CFileOutputStream::open call. It found 118 ReadObject call-word
matches in 51 intervals, including six intervals with an input
stream open call. These are static structural correlations rather
than proven executed operations or exact function counts.

The complete bounded writer interval 0x252e18..0x252f2c
(276 bytes) contains open at 0x252e58, WriteObject at 0x252e78
and close at 0x252e80. The corresponding reader interval
0x255d3c..0x255e98 (348 bytes) contains input open at 0x255d98,
ReadObject at 0x255dbc and close at 0x255dc4.
A32 immediate decoding shows both routines forming the address
of an embedded object at base r4 + 0x2c0 (writer r1; reader
r6 then moved into r1). Both use the field at r4 + 0x78
as an argument to local helper 0x24b614 before opening a file.
This is strong static evidence of matched object read/write
routines, but neither the dynamic type of that embedded object
nor the exact path generated by the helper has been qualified.

The writer entry 0x252e18 has six direct BL candidates:
0x253fd4, 0x255380, 0x255720, 0x2557a4, 0x255c74 and
0x2dc158. The reader entry 0x255d3c has one at 0x255f38.
The corrected catalogue path interval start 0x24cd2c has
five direct callers: 0x24e07c, 0x255ea8, 0x270488, 0x2d9e00
and 0x2e95a8. All counts above are static matches, not proof
of runtime reachability.

For each of six exact native class names the scan found one
aligned absolute pointer to its name literal followed by two
executable-address words:

| Class | Name literal | Descriptor candidate | Code pointer 1 | Code pointer 2 |
|---|---|---|---|---|
| CCustomerMapList | 0x91e3ec | 0xa114e4 | 0x2b5c90 | 0x2b5110 |
| CCustomerPlan | 0x91e380 | 0xa114b4 | 0x2b5c30 | 0x2b5558 |
| CCleanRoom | 0x91e3c0 | 0xa114c0 | 0x2b5128 | 0x2b5564 |
| CRoomCleanPlan | 0x91e3cc | 0xa114cc | 0x2b5588 | 0x2b5570 |
| CSchemeData | 0x920edc | 0xa115dc | 0x6071d4 | 0x605f30 |
| CAreaGeneration | 0x962bf0 | 0xa1153c | 0x51a15c | 0x517bc0 |

The pattern is consistent with MRPT runtime class descriptor
layout, but the object types, field meanings, registration paths,
and actual callable roles of the code pointers are not verified.
Next establish those roles using fixed read-only descriptor and
vtable references, particularly the tightly grouped native object
serialization intervals 0x2b51b0, 0x2b5228 and 0x2b54d8. Resolve
the type of the embedded +0x2c0 object through construction and
runtime class references and qualify the path helper 0x24b614.
This is more specific than repeating the global I/O inventory.
Do not infer a reachable room-name commit from the generic writer.

The initial proposed inline runner exceeded the bridge size limit;
only the shortened, separately approved 7916-byte runner was
executed. Firmware input identity was verified before and after.
No firmware execution, native map or HA configuration writes,
robot access or commands occurred. Persistence and navigation
and write authority remain unverified/false.

## 10 December — embedded catalogue object type correlation

The individually approved, SHA-verified offline job returned 0.
All six candidate descriptor records were reverified against their
exact NUL-terminated class names and two original code pointers.
Six simple A32 descriptor-return functions were found:
CCustomerMapList 0x2b511c, CCustomerPlan 0x2b50e0,
CCleanRoom 0x2b50ec, CRoomCleanPlan 0x2b50f8,
CSchemeData 0x605f3c and CAreaGeneration 0x517bcc.
Each class's third descriptor word points to a simple function
returning the same constant 0xa108c0, consistent with a shared
base descriptor. Absolute references to the getters include data
and possible vtable entries; their surrounding pointer clusters
are not independently qualified vtable layouts.

The stronger evidence comes from independently disassembling the
previously captured factory, constructor and caller bytes:
- The CCustomerMapList descriptor's first code pointer, 0x2b5c90,
  allocates a 96-byte object, stores literal 0x91de58 into its first
  word, passes object+8 to helper 0x2b5bd8, then initializes the
  remaining catalogue fields through +0x5c.
- Local constructor-like routine 0x2b5f28 performs the same
  first-word store of 0x91de58 (literal pool 0x2b5f64), passes
  object+8 to the same helper 0x2b5bd8, and performs the same
  tail initialization before returning the original object.
- Parent initialization at 0x24e064.. includes ADD r3,r4,#0x2c0
  at 0x24e0a8, MOV r0,r3 at 0x24e0b0 and BL 0x2b5f28 at
  0x24e0b4. The parent base had been copied from entry r0 to r4.
- The independently verified writer 0x252e18 uses the same
  embedded offset, ADD r1,r4,#0x2c0 at 0x252e70, before
  CStream::WriteObject at 0x252e78. The reader 0x255d3c likewise
  passes the address of the embedded +0x2c0 object to ReadObject.
  The output-open call passes boolean argument zero; library
  open-mode semantics and actual pathname are not yet qualified.

Together these provide strong static evidence identifying the
embedded read/write object as CCustomerMapList. They are much
stronger than the earlier broad candidate-vptr scan. That scan
allowed multiple possible address-point offsets and mislumped
some neighboring class tables: 0x91de38 is instead the value
stored by helper 0x2b5bd8 in the embedded object at +8, and is
also used by the independent CCustomerPlan factory 0x2b5c30.
Do not treat every broad table-match row as a confirmed class
identity or a constructor. Dynamic runtime type and reachability
were not observed.

The +0x2c0 call inventory found 35 distinct possible targets;
32 were reported, with bounded local instruction lookahead.
Most are unrelated or insufficiently qualified. Particularly
useful are the previous catalogue writer caller 0x255380:
ADD r0,r4,#0x2c0 at 0x255374 and BL 0x2b7f80 at 0x255378,
followed by MOV r0,r4 and BL 0x252e18 at 0x255380.
Two other caller paths 0x2556d4 and 0x255758 similarly include
calls to 0x2b7f80 and 0x2b7bc0, respectively, and ultimately
invoke the same writer. Their argument dataflow, record semantics
and the identity of the external triggering event remain unknown.

Next prioritize the actual bounded implementations of 0x2b7f80
and 0x2b7bc0 and the parent entries 0x2556d4 and 0x255758;
qualify their direct callers and message selectors, and inspect
the path-building helper 0x24b614. Do not equate catalogue
serialization with confirmed rename semantics. The first proposed
inline script exceeded the bridge size limit; only the separately
approved 7979-byte version was executed. No firmware execution,
native map or HA configuration writes, robot access or commands
occurred. Runtime rename, reload persistence, map/room identity
and write/navigation authorization remain unverified/false.

## 10 December — bounded catalogue mutation and conditional writer paths

The individually approved, SHA-verified offline job returned 0.
The two catalogue helper calls and subsequent writer calls were
reverified in both short wrappers and the longer caller.

LLVM disassembly of the captured factory instruction words
(without loading or executing factory binaries) establishes:
- Wrapper 0x2556d4 passes the embedded catalogue at parent+0x2c0
  and its original second argument to 0x2b7f80. It tests r0
  against zero at 0x2556ec and returns on zero. The nonzero path
  constructs a temporary object, calls 0x2b79ec with parent+0x2c8,
  then calls 0x24f268 and the verified catalogue writer 0x252e18
  at 0x255720. The log-like call afterwards loads original
  second argument+8. The 0x255758 wrapper has the same overall
  structure, using 0x2b7bc0 and writing at 0x2557a4.
- The 0x2b7f80 helper begins with a vector-like range at catalogue
  offsets +0x50/+0x54. It reads second argument+8, compares
  that word with record+8 and iterates with 68-byte stride.
  Its further code includes field copies and object cleanup.
  A nonzero return gates the wrapper's writer.
- The 0x2b7bc0 helper begins with a different vector-like range
  at catalogue offsets +0x40/+0x44. It compares catalogue+0x28
  against record+4 with a 60-byte stride, and copies a matching
  record into a temporary object, including byte+8 and fields
  at +0xc/+0x18/+0x1c/+0x20/+0x2c/+0x30.
  The actual semantics of either record key are still unknown.
  Neither helper is yet identified as specifically rename_room.

The first wrapper has eight direct BL word matches (four in
similar-looking function neighborhoods plus 0x2dadac,
0x2dae84, 0x2df988, 0x2e17dc). The second has one at
0x2e0c58 inside 0x2e0a0c. The long caller 0x25436c has one
direct BL match at 0x2e39f0 inside 0x2e33f0. Reverse matches
from 0x2dacb8 and 0x2dae28 converge on 0x2e1e30 and 0x2e219c.
Several other upstream intervals have no direct BL matches;
indirect dispatch and merged unwind entries remain possible.
Single aligned pointer hits for these functions were also
observed, but are not qualified dispatch tables.

The path helper 0x24b614 calls strlen then 0x24b564 and appears
to construct/copy a string, not perform a write. The qualified
catalogue path construction interval 0x24cd2c includes the
ADD parent+0x78 followed by construction of a string and
append/move/swap calls near the known customer_map_list_path
reference. A focused static argument-flow check is still
needed to prove the exact stored field and final pathname.

Next inspect the fixed log-format references in the short
wrappers and helpers (only bounded, allowlisted semantic
keywords; do not dump arbitrary strings), and the unique
upstream neighborhoods 0x2e0a0c / 0x2e33f0 and converging
0x2e1e30 / 0x2e219c, for a specific external message selector
and matching object fields. This is a more direct route to
the rename trigger than further broad scans. Do not equate
a conditional catalogue commit with a confirmed room rename.
The verified factory image, maps and HA configuration were
unchanged; no robot access or commands, firmware execution,
or navigation/write authorization. Runtime persistence and
ID namespace equivalence remain unverified.

## 10 December — native room-name handlers and catalogue pathname qualified

The individually approved, SHA-verified offline job returned 0.
The fixed semantic-keyword scan of 16 Everest unwind intervals
provides independent diagnostic-string evidence for the roles of
the previously identified functions. The following descriptions
are normalized keyword sequences, not reconstructed full vendor
format strings or proven source-level function names.

- 0x2e0a0c..0x2e0e2c is the strongest room-name-specific handler
  candidate. Its five reported format references include clean /
  handle / map / map / plan / room / name, comparisons involving
  mapid and customer plan mapid, and same-mapid context. The
  previously verified direct call at 0x2e0c58 goes to 0x255758.
  That wrapper calls 0x2b7bc0 at 0x25576c; a nonzero result gates
  catalogue serialization at 0x2557a4 -> 0x252e18.
- The distinct long routine 0x25436c..0x2556d4 includes the
  particularly informative reference at 0x254c00 (update / map /
  room / name, four format placeholders, nearby log helper call
  at 0x254c2c). Other strings concern updating map room counts.
  The earlier verified caller at 0x2e39f0 is within 0x2e33f0,
  whose logs mention all room names, room list size and merge.
  Its tail calls 0x2b7f80 and 0x252e18. It must not be conflated
  with the narrower name handler.
- 0x2b7bc0 logs set customer plan, plan list number and not find;
  0x2b7f80 logs set current customer plan, current plan list
  number and current plan id. This corrects the earlier hypothesis
  that these generic helpers might themselves be rename-specific.
  0x255758 logs save plan map; 0x2556d4 logs save current plan
  map. The upstream 0x2dacb8 / 0x2dae28 evidence concerns change
  and delete cleaning plans, not proof of room rename.
- 0x252e18 logs save customer map list file; 0x255d3c logs load
  customer map list and a read failure. The known file suffix
  contains customer_map_list_path and ends in .plan. All five
  fixed instruction checks succeeded, including ADD r11,r4,#0x78
  at 0x24cf2c, MOV r0,r11 and ADD r1,sp,#0x50 at 0x24cf5c/60,
  and LDR r1,[r4,#0x78] at writer 0x252e40. The append, move
  construction and swap import calls at 0x24cf4c/58/64 also
  matched. Together with the constructor and MRPT stream evidence,
  this is strong static evidence of the customer catalogue
  pathname and writer relationship.

No 0x1ce/0x1107 selector loads were reported by this bounded
MOVW scan of the selected intervals. It therefore does not
complete the link from the RobotApp rename_room parser and IPC
message to the room-name-specific Everest handler. Next prioritize
0x2e0a0c alone: qualify its input field accesses, incoming
dispatch/function-pointer registration, map-id and room-id checks,
and the exact transformation before 0x255758. Compare those
findings to the existing native rename guard and the proven
RobotApp argument layout. No more broad storage import scans
are necessary for this specific question.

The initial inline runner exceeded 8192 bytes and was not
submitted; only the separately approved 7767-byte version was
executed. The exact firmware hash was verified before and after.
No firmware execution, native map or HA configuration writes,
robot access or commands occurred. Runtime RPC acceptance,
map/room namespace equivalence, rename readback and persistence
after reload remain unverified. All write/navigation interlocks
remain false.

## 10 December — protobuf room-name handler and reply selector

The individually approved, SHA-verified offline job returned 0.
The handler interval 0x2e0a0c..0x2e0e2c is 1056 bytes, with
37 reported direct BL word matches. LLVM A32 disassembly of
the captured first 512 bytes and relevant prefix of the second
block was cross-checked against the reported callsites. No
vendor binary was executed.

Concrete argument and control-flow evidence:
- Entry preserves r1 (parent context) in r5 and r2 (incoming
  envelope pointer) in r4. It constructs a temporary message
  at sp+0x34 via 0x2ce434. At 0x2e0a3c..48, loads envelope+8
  as length and envelope+0x18 as data pointer, then calls the
  relocation-bound google::protobuf::MessageLite::ParseFromArray.
  The subsequent test is of message fields, not an explicit
  check of the ParseFromArray return value in this window.
- At 0x2e0a80..a8, the code requires presence-bit 0 of
  message+0x14, nonzero message+4, zero message+8 and a nonzero
  parent field +0x30c. Otherwise it branches to cleanup/return
  (0x2e0bcc), returning 1 without reaching the writer.
- It iterates over parent+0x310/+0x314 with 68-byte stride,
  using parent+0x2c8 as an alternative source for the temporary
  copy. The call at 0x2e0ae8 is 0x258178. It compares message+4
  with the temporary plan's +8 field at 0x2e0b0c. The earlier
  map-id log keywords support interpreting this as a map/plan
  identifier comparison, but do not prove external ID namespace
  equivalence.
- The equality branch enters 0x2e0be0. At 0x2e0bf4..0x2e0c10
  it obtains the pointer at message+0xc, then loads two words
  from that object and passes a begin/end range to helper
  0x2d8b4c. At 0x2e0c1c it calls 0x2b8fc4 with the temporary
  plan and the resulting local object at sp+0x64. This is the
  strongest immediate candidate for the actual name transformation;
  whether it accepts one or multiple room-name records and how
  it resolves room IDs remains unqualified.
- At 0x2e0c48 a byte in the temporary plan is set to 1.
  At 0x2e0c50..58 the parent and temporary plan are passed to
  the previously qualified save wrapper 0x255758. That wrapper
  conditionally serializes the native catalogue. This is
  independent, specific static evidence of the room-name handler
  leading to a persistent-storage routine.
- The response path constructs a different message with
  0x2ceb5c, calls the relocation-bound SerializeToString
  at 0x2e0ca8, loads 0x1cd at 0x2e0cb4, stores it at
  sp+0x24 and later passes that envelope to 0x24c808 at
  0x2e0d04. Thus 0x1cd is a reply-envelope selector candidate.
  It is NOT evidence that the incoming selector is 0x1cd or
  0x1ce. Do not equate return 1 or this response construction
  with a successful durable rename.

No incoming direct branch, MOVW/MOVT or literal-load reference
to the handler or first twelve pointer locations was reported.
Eleven reported pointer clusters in RX contain the same adjacent
handler addresses (including 0x2e0e2c and 0x2e1e30), consistent
with repeated virtual-method tables. Another raw pointer hit in
a low-address region may be ELF metadata. These are not verified
dispatch table slots or a complete incoming-reference scan.

Next investigate only the qualified request constructor/message
at 0x2ce434, byte-range helper 0x2d8b4c, name transformation
0x2b8fc4 and the relevant virtual dispatch slot. Identify the
protobuf field numbers and name representation before treating
the RobotApp flat JSON parser as an end-to-end accepted
contract. The 0x1cd response selector suggests a more focused
cross-component correlation than repeating generic storage
scans. Compare against native_rename_guard.py; do not broaden
its permitted deltas based on static evidence alone.

All firmware and native map writes remain unauthorized.
No robot access, firmware execution, commands, HA configuration
changes or map changes occurred. Actual RPC acceptance, selected
map/room identity, delta readback and persistence after reload
remain unverified.

## 10 December — important correction: map-name message, not room-ID list

The individually approved, SHA-verified offline job returned 0.
The request and reply constructor vptrs were reverified, and
candidate C++ RTTI type names read via the associated typeinfo:
- 0x2ce434 -> 0x91f2a8 -> 26DevicecChangeMapNameParams
- 0x2ceb5c -> 0x91f2e4 -> 29DevicecChangeNameParamsResult

These exact terminated names were not found in RobotApp. That
does not rule out wire-compatible messages with different C++
names. Crucially, the request name indicates MAP NAME, not a
list of room IDs/names. Earlier normalized log keywords alone
were insufficient to distinguish these operations.

LLVM disassembly of the returned 116 bytes at 0x2c5f04,
correlated with the verified import identities, establishes the
following request serialization evidence:
- presence bit 0: object+4, field 1, WriteUInt32 at 0x2c5f6c;
- presence bit 1: object+8, field 2, WriteUInt32 at 0x2c5f4c;
- presence bit 2: object+0xc, field 3, tail branch at 0x2c5f3c
  to the relocation-qualified WireFormatLite::WriteString entry
  0x2064ac (observed independently in adjacent serializer code).
The earlier broad parser/vtable scans include neighboring
functions in coalesced unwind intervals. Their additional
imports must not be assigned to this serializer.

The 0x2d8b4c helper builds a C++ string from a byte range.
LLVM disassembly of the captured 440 bytes at 0x2b8fc4 shows
the second argument's byte pointer/length copied into a
temporary allocation, and then into a vector-like region at
first argument+0x10/+0x14/+0x18. At 0x2b9068 the size
difference is stored as a byte at first argument+0xc.
No iteration over a list of room IDs or lookup of a CCleanRoom
record is established by this routine. Together, this is strong
static evidence for updating a map/plan name. It is not proof
of the individual-room rename contract. The previously
established catalogue write path remains valid for this
handler; the 0x1cd reply-selector candidate also remains valid.

CORRECTION to preceding notes: do not label 0x2e0a0c or
0x2b8fc4 as confirmed individual-room rename functions.
Keep map-name and room-name operation evidence separate.
The more promising room-list path remains 0x2e33f0 -> 0x25436c,
which independently has room-list, room-name and merge
diagnostic references, but could itself be a geometry update
rather than the standalone rename RPC. Next identify the
actual producer message type behind RobotApp's rename_room
parser and 0x1107 handler, and independently compare matching
protobuf types in both factory components; inspect the request
constructors in 0x2e0e2c and 0x2e33f0 as separate candidates.
Do not promote the wrong handler to a supported feature.

No firmware execution, native map or HA configuration writes,
robot access or commands occurred. Runtime RPC acceptance,
room-ID namespace, room-name delta and reload persistence
remain unverified. All write/navigation interlocks remain false.

## 10 December — matching DeviceMapPlanParams producer and receiver

The individually approved, SHA-verified offline job returned 0.
The RobotApp rename parser at 0x38b810 and the candidate
0x1107 consumer at 0x21d780 were examined alongside the three
Everest protobuf receiver constructors.

The RobotApp parser calls 0x30b868 at 0x38b8ac. The constructor
prefix loads the vptr 0x425f20 at 0x30b884; the independently
decoded RTTI name is DeviceMapPlanParams. The same constructor
is called at 0x21d79c within the 0x1107 dispatch path. This
path also calls constructor 0x30d134 at 0x21d8a8; its vptr
0x425ee4 and RTTI name identify DeviceRoomInfo. These are
constructor/type references in the actual qualified parser and
dispatch windows, not merely occurrences of class-name strings.

Everest handler 0x2e0e2c..0x2e1e30 constructs a message
at 0x2e0e60 using 0x2cee64 (vptr 0x91f5b4), immediately
before ParseFromArray at 0x2e0e70. Its RTTI name is also
DeviceMapPlanParams. This independently matches the RobotApp
producer and identifies the strongest receiver candidate for
the rename_room operation. The class's serializer/parsing
method candidates can now be compared directly:
- RobotApp vptr 0x425f20, slots 8/9/10 at
  0x30bd1c / 0x30ca04 / 0x30c894.
- Everest vptr 0x91f5b4, slots 8/9/10 at
  0x2cc2bc / 0x2c7dc8 / 0x2c558c.
- RobotApp DeviceRoomInfo vptr 0x425ee4, slots 8/9/10 at
  0x30d4bc / 0x30de70 / 0x30dd60.

The previously distinguished map-name handler 0x2e0a0c
again constructs DevicecChangeMapNameParams, not the shared
DeviceMapPlanParams type. The other room/geometry handler
0x2e33f0 calls 0x2d2c8c before its ParseFromArray at
0x2e3424; the bounded RTTI recognition did not qualify that
constructor's type, so no type name is assigned to it.
The two exact room/map/plan-related names shared by the
bounded string scan were DeviceMapPlanParams and
DevicecMapPlanOptParams. That restricted name scan is not
a comprehensive RTTI inventory, and failure to list other
names does not establish their absence.

Next prioritize the actual DeviceMapPlanParams receiver
0x2e0e2c and its conditional operation handling, particularly
the previously seen log references to room ID and its direct
call to the verified current-plan save wrapper 0x2556d4.
Compare the two DeviceMapPlanParams wire serializers/parsers
and nested DeviceRoomInfo field numbers with the already
qualified flat JSON parser. Keep type identity, wire-schema
compatibility, incoming IPC dispatch, ID namespace and
persistence as distinct evidence gates. Shared C++ names alone
do not establish full wire compatibility or runtime delivery.

No firmware execution, native map or HA configuration writes,
robot access or commands occurred. Runtime RPC acceptance,
room-ID equivalence, room-name-only readback and persistence
after reload remain unverified. All write/navigation interlocks
remain false.

## 10 December — matching wire fields and native room-ID/name update

The individually approved, SHA-verified offline job returned 0.
Both factory ELFs were inspected. The dynamic relocation parsers
qualified 316 RobotApp and 727 Everest named jump slots.
Everest DeviceRoomInfo was independently recovered from RTTI
with vptr 0x91f26c. All three known vptr/type pairs were
reverified, and the complete 4100-byte receiver interval
0x2e0e2c..0x2e1e30 returned (130 direct BL/selected B edges).

LLVM A32 disassembly of the returned exact instruction words
establishes the following matched field-number sequences.
RobotApp's DeviceMapPlanParams serializer 0x30c894..0x30ca04
passes field numbers 1,2 to shared helper 0x3d9eec, 3,4
to 0x3da49c, repeated field 5 and optional field 6 to
0x3da77c. The analogous Everest serializer actually ends
at 0x2c5684 (subsequent words in the bounded window belong to
adjacent routines). The relocation-qualified Everest calls are:

| Field | Everest kind | Object field / callsite |
|---|---|---|
| 1 | UInt32 | +4 / 0x2c5678 |
| 2 | UInt32 | +8 / 0x2c5660 |
| 3 | string | +0xc / 0x2c5648 |
| 4 | string | +0x10 / 0x2c5634 |
| 5 | repeated message | pointer array +0x14, count +0x18 / 0x2c55e0 |
| 6 | optional message | +0x34 / 0x2c5620 tail call |

RobotApp DeviceRoomInfo serializer 0x30dd60..0x30de70
uses the same three helper families for fields 1/2/4, 3 and
5 respectively. Everest DeviceRoomInfo serializer actually
ends at 0x2c533c, before neighboring code in the bounded
window. Its five fields are UInt32 (+4), UInt32 (+8),
string (+0xc), UInt32 (+0x14), and optional message (+0x10).
The corresponding qualified calls/tail call occur at
0x2c52d4, 0x2c52f0, 0x2c530c, 0x2c5328 and 0x2c52c4.
RobotApp helper import identities were not resolved by the
classic PLT scan; the field numbers and helper grouping match,
but full byte-for-byte wire compatibility is not proven.

The receiver copies each incoming field-5 message through
0x2ce32c at 0x2e0f88 into a local DeviceRoomInfo at sp+0x1d8.
At 0x2e0fb0..0x2e0ffc it iterates a temporary native-room
vector in 32-byte increments, compares its byte at record+4
to incoming UInt32 at sp+0x1dc (message+4, field 1), and
branches on equality to 0x2e12f0 or 0x2e12f4. The equality
path reads message+0xc at sp+0x1e4 (field 3 string), constructs
a byte-range string via 0x2d8b4c at 0x2e1310, and calls
0x2b917c with the matched room pointer and new string at
0x2e131c. It then rejoins the incoming-record loop.
These instructions identify the individual native-room name
update candidate much more specifically than the earlier
whole-map-name handler. The final body of 0x2b917c remains
to be independently qualified. The native CCleanRoom
in-memory +4 byte ID correlates with the offline codec's
field_4, but external/cloud ID equivalence still requires
a qualified current map/room identity.

The plan wrapper call at 0x2e17dc -> 0x2556d4 passes the
parent and temporary plan at sp+0x25c. The receiver tests
field-2 presence at 0x2e17a8 and nonzero field-2 value
at 0x2e17b4 before a branch to 0x2e19a0. That branch
iterates 60-byte plan records and compares record+4 against
field 2 at 0x2e19dc / 0x2e1a14, constructs/updates plan
records, invokes 0x2b79ec, and rejoins the path toward
0x2e17bc and the writer. Thus the literal 1 supplied by
the RobotApp JSON parser must NOT simply be described as a
rename opcode: its downstream use looks plan-ID-related.
The receiver performs additional plan/vector bookkeeping,
including setting local response-state values. This is
a material warning for the strict name-only readback guard;
do not allow additional semantic changes merely because a
stock handler appears to perform them.

At 0x2e1838 the receiver constructs the previously qualified
DevicecChangeNameParamsResult, serializes it at 0x2e1870,
and stores the reply-envelope selector candidate 0x1cf at
0x2e188c/90. Together with the earlier RobotApp 0x1107
-> 0x1ce mapping and matching request types, this supports
a focused request/reply correlation. It does not independently
prove the incoming virtual-dispatch selector or successful
durable execution.

Next qualify the exact bounded 0x2b917c implementation,
the meaning of field 2 / current-plan bookkeeping, and the
incoming 0x1ce dispatch slot. Do not repeat the broad storage
scans. Preserve native_rename_guard.py unchanged until any
non-name changes have been understood. No robot access,
firmware execution, native-map or HA configuration writes
occurred. Runtime RPC acceptance, selected map/room identity,
readback delta and persistence after reload remain
unverified; write/navigation interlocks remain false.

## 10 December — exact room-name setter and remaining plan-side-effect gate

The individually approved, SHA-verified offline job returned 0.
The handler's call to 0x2b917c and the later catalogue save
wrapper were reverified, as was the RobotApp field-2 setter.

The complete 440-byte setter interval 0x2b917c..0x2b9334 was
returned. LLVM A32 disassembly of these captured instruction
words (assembled into a temporary local object for disassembly,
never executed) confirms:
- Reads the input C++ string pointer and length, copies the
  byte range using memcpy and memmove with allocation/cleanup
  as needed.
- The room object's vector-like name storage has begin/end/
  capacity pointers at +8/+0xc/+0x10. The common completion
  at 0x2b9214 updates the end pointer, and at 0x2b9220 writes
  the resulting length with STRB to room+6.
- The previously established matching-ID branch calls this
  setter with the selected native room and incoming field-3
  string. This is now direct static evidence of an individual
  room-name setter, not the previously misidentified map-name
  setter. Its one-byte length is consistent with the codec;
  keep the conservative local UTF-8 input validation and
  255-byte maximum. This does not establish vendor acceptance
  of all names, encodings or lengths.

The RobotApp parser passes literal 1 to 0x337420, whose
body stores the value at DeviceMapPlanParams+8 and marks
the corresponding presence bit. In the receiver, 0x2e17a8
tests presence bit 1, 0x2e17b0 loads field 2 and 0x2e17b8
takes the additional branch for a nonzero value. The
0x2e19a0 branch copies a plan-record vector, searches records
with 60-byte stride by their +4 word matching the field-2
value, and contains vector insertion and update operations.
It calls 0x2b79ec at 0x2e1a8c, then conditionally calls
0x2b75f8 at 0x2e1acc; 0x2e1b44 rejoins the route to
the current-plan save wrapper at 0x2e17dc. The exact
persisted consequences depend on existing plan records and
other conditions. It would be premature to call literal 1
a harmless rename-only opcode or claim it necessarily
changes the active plan. The existing strict name-only
readback verifier remains unchanged.

The prior virtual-table search reported 13 aligned handler
pointer word candidates, but zero typeinfo-qualified table
address points under its restrictive backward scan. This
does NOT disprove indirect dispatch. A better lead is
0x2a91dc..0x2a91ec: actual A32 disassembly shows construction
of a three-word entry at sp+0xc with selector 0x1ce,
a value from r6 at +4, and r4 at +8, followed by BL
0x2a9790. Neighboring calls construct analogous entries
for selectors 0x1cc, 0x1d0 and 0x1d2, with respective
second words 252, 260 and 264. This suggests a selector-to-
member dispatch registration but neither the r6 value nor
the receiving slot is yet independently qualified. The
next narrow static audit should resolve the originating
r6 assignment and the registration helper/lookup, not
repeat the global scans. Also prioritize an offline
preflight of current/default plan identity and the expected
name-only delta on the saved native archives, without
printing household names or identifiers.

No firmware was executed and no robot access, robot commands,
native-map or HA configuration writes occurred. Actual RPC
acceptance, selected map/room identity, the complete
side-effect-free delta and persistence after reload remain
unverified. All write/navigation interlocks remain false.

## 10 December — offline archive preflight for the fixed plan field

Added `native_rename_preflight.py`. It validates the existing capture
manifest and exact member digests in memory, profiles whether plan
ID 1 exists and is selected, and compares its room references, names,
records and wall counts with the native room list. It generates two
hypothetical name-only catalogue deltas per room (main room only,
and exact old-name mirrors), strictly checks them through the unchanged
readback verifier, and verifies that a changed current-plan selection
is rejected. The result exports aggregate counts only, never native
names, IDs, paths, geometry, archive bytes or hashes. No file extraction,
device APIs, live RPCs or write operations. These hypothetical deltas
are not a model of firmware execution or a proof of side-effect-free
rename. Existing map qualification is retained; if any map is
unqualified, no synthetic rename trial is attempted. Synthetic fixture
tests cover absent and existing plan 1, distinct plan-specific names,
manifest validation and unqualified-map refusal. Actual archived
catalogue evidence is pending a separately approved read-only run.

## 10 December — archived two-floor rename preflight completed

The individually approved, SHA-verified offline job returned 0.
Both saved native archives passed manifest/member digest checks
and were reverified byte-identical after the run. Each archive
contains one qualified native map and exactly one cleaning plan,
with plan ID 1 selected. All three rooms in the first archive
and all five rooms in the second have matching names in that
plan, in the same catalogue order, with no duplicate/unknown
room references or wall records. However, zero full cleaning-plan
room records are identical to the corresponding main room
records in either archive. Matching names and IDs must NOT
be treated as interchangeable full room objects. Non-name
plan-specific fields must remain untouched.

All 16 hypothetical in-memory name-only deltas passed the
unchanged strict readback guard (six and ten respectively),
including variants retaining plan-specific names and updating
exact old-name mirrors. All eight deliberately changed
current-plan-selection cases were rejected. No unexpected
acceptances or source changes occurred. These are hypothetical
guard tests, not executions/emulations of the vendor handler.
The existence and selection of plan 1 reduce one specific
uncertainty about the parser's fixed field 2; they do not prove
that the extra plan branch preserves other record fields.

Next compare the non-name field differences in the saved plan
room records using aggregate counts only, and correlate with
the actual plan update/copy routines before considering a
separately approved runtime experiment. Prioritize the
0x1ce registration entry and its verified receiver dispatch.
Keep geometry, map identity, plan fields and write/navigation
interlocks unchanged. No live map identity, actual RPC
acceptance, vendor side-effect-free delta, or reload persistence
has been verified. No robot commands or archive/HA writes
occurred.

## 10 December — selector registration and exact archive room-field differences

The individually approved, SHA-verified offline job returned 0.
Both archive manifests and all member digests were independently
rechecked, and archive file identity and SHA-256 were unchanged
after the run. Both saved maps still have a single selected
cleaning plan with ID 1. Comparing the complete decoded room
records by native ID and order shows exactly one differing field:
field_20 in all three rooms of the first archive and all five
rooms of the second. Field_5, name bytes and raw center bits
match. The private values themselves were not exported.
No meaning is assigned to field_20 from this comparison alone.
A whole-room copy would therefore be a material regression even
on these simple plans. The strict rename guard must keep
rejecting any alteration of this non-name field.

The complete bounded registration prefix 0x2a8a58..0x2a9214
and the helper prefix 0x2a9790..0x2a9910 were returned.
The registration function initializes r4 to 1 (0x2a8a64)
and r6 to 0x100 (MOV rotated immediate at 0x2a8aac).
The observed repeated entry construction uses the three-word
layout at sp+0xc. At 0x2a91dc..0x2a91ec it loads selector
0x1ce, stores r6 at sp+0x10 and r4 at sp+0x14 and calls
0x2a9790. Neighboring registered entries use offsets 252
for 0x1cc and 260 for 0x1d0. This is consistent with the
ARM C++ virtual member-pointer representation; the
complete registration lookup/invocation has not been traced.

Twelve independent aligned handler pointer clusters include
the same neighboring handlers 0x2e0a0c, 0x2e0e2c and
0x2e1e30. In each, a candidate address point exactly 256 bytes
before the middle handler pointer has a zero offset-to-top
word and a nonzero candidate typeinfo pointer. The alternative
252/260 offsets do not exhibit that same header shape.
Eleven candidates also begin with five executable-address
words. This independently corroborates the registered
0x100 slot offset and the identification of 0x1ce with
the DeviceMapPlanParams receiver; exact dynamic class identity,
member-pointer invocation and actual runtime delivery are
still not verified. Do not equate this static correspondence
with an observed successful RPC.

The plan helper prefix at 0x2b75f8 contains an ID comparison
and record/vector copy operations, not just string replacement.
Its complete effects on field_20 and other persisted plan
fields remain unqualified. The initial proposed inline script
exceeded the bridge limit; only the separately approved
8114-byte version was executed.

Next narrow the remaining practical question to preservation
of field_20 along the plan-ID-1 branch and the actual
0x2b75f8 call arguments. If a separate controlled runtime
experiment is later authorized, bind it to a fresh verified
active map and room ID, a reversible name, original backups,
an exact readback comparison (including field_20), and
persistence after reload. Do not run that experiment or alter
the existing guard under this static-audit approval.
No robot access, commands, firmware execution, archive/native
map or HA configuration writes occurred. Write/navigation
interlocks remain false.

## 10 December — existing instruction evidence exposes plan reconstruction risk

This follow-up used already captured, SHA-qualified instruction
words from the previous approved audits. They were assembled as
A32 instructions and disassembled locally with LLVM; no new
firmware read, loading of a vendor binary, or execution occurred.

The DeviceMapPlanParams receiver makes TWO passes over field 5.
The first copies the main-room vector (0x2e0f5c..0x2e0f64),
matches each incoming room ID and calls the qualified name setter,
then copies that vector back at 0x2e1020..0x2e1028.

The second pass starts at 0x2e1248: it copies the incoming
DeviceRoomInfo, constructs a fresh native room at sp+0x1d8
(0x2e1268 -> 0x2b596c), writes the incoming ID at
0x2e1124, calls the name setter at 0x2e1144, and writes the low
byte of the incoming message field 4 (local message+0x14) to
native room+0x14 at 0x2e1160..0x2e1168. The inline append
path copies this byte at 0x2e1200 along with other native fields
and advances a new vector by 32 bytes. The allocation path
calls 0x2576a0. At 0x2e1420..0x2e1448 the new vector is passed
to a helper targeting the temporary cleaning-plan room collection
and its size is recorded. This is a material risk for a
rename-only RPC containing one room, especially when field 4
is absent; an entire plan may be reconstructed rather than
merely renaming an existing room reference. Constructor defaults,
complete copy helper behavior and actual resulting persisted delta
remain to be independently verified.

At 0x2e19d4..0x2e19ec an existing plan record matching field 2
takes the branch to 0x2e1bcc. The existing-plan path
0x2e1bd0..0x2e1c18 copies scalar fields and calls helpers for
name, walls and room-vector-like storage, then rejoins 0x2e1a50.
The helper 0x2b75f8 checks incoming cleaning-plan ID against
the parent current-plan field at +0x20, locates a matching
60-byte record and copies its scalar and vector fields
(0x2b7690..0x2b76d4). This is not a name-only operation.
The preceding archive comparison showed that the native main
and plan room records differ at field_20 for every room.
Consequently the existing selected plan ID 1 is NOT sufficient
to demonstrate preservation of the plan.

Added regression coverage for whole-plan room-list replacement,
copying main records into the plan, resetting field_20 of
either the target or unrelated room, resetting center bits
or field_5, changing plan name, and reordering rooms. Only
the name-only mirror delta passes the unchanged strict guard.
These are synthetic candidate deltas, not predictions of
firmware runtime behavior.

Next inspect the complete constructors/vector-copy helpers
(0x2b596c, 0x2211bc, 0x2576a0), and the RobotApp producer
to determine whether it supplies the complete plan or only
the requested room records. Independently inspect the
already known map_plan parser for an ordinary supported
name-update path that can omit field 2; do not assume that
alternative is safe. Do not send rename_room on the device
while the possible plan replacement remains unresolved.
All write/navigation interlocks remain false. No map, HA
configuration or firmware changes or device commands occurred.

## 10 December — native constructor and vector copy confirm collateral-change risk

The individually approved, SHA-verified offline job returned 0.
The referenced branch callsites were reverified and both stock
binaries were read without executing firmware. The returned
instruction words for 0x2b596c, 0x2211bc, 0x38b810 and
0x389cf4 were independently disassembled locally with LLVM.

The native room constructor 0x2b596c..0x2b59a4 stores zero at
room+4, +5, +6 and +0x14 (STRB at 0x2b5990..0x2b599c).
It also clears the name vector pointers and the two words
at room+0x18/+0x1c. Thus new room objects do not inherit
the existing room's field_20 or center coordinates.

The room vector assignment helper 0x2211bc uses a 32-byte
record stride. At 0x221220..0x221260 it copies the ID,
other byte fields, name vector, field_20 (LDRB/STRB at
0x22124c/50) and both center words. The similar branches
at 0x221340..0x221354, 0x2213cc..0x2213e0 and
0x2214b4..0x2214c8 also copy field_20 and both center
words. The shrinking branch at 0x221274..0x2212ec
destroys surplus records and assigns the new vector end.
This is a full vector assignment, not a name-only merge.
The 0x2576a0 allocation path likewise copies field_20
and both center words when appending a native room.

The full RobotApp rename parser reaffirms that it sets
map field 1 from params[0] and field 2 to literal 1,
then for each requested pair adds a repeated room message
and sets its ID via 0x3378fc and name via 0x38d180.
There are no calls in that bounded loop to populate the
other room fields or retrieve the existing complete plan.
Combined with the receiver's earlier identified second
pass and plan-ID-1 branch, the constructor/vector evidence
establishes a concrete static collateral-change risk,
including possible replacement of the plan's room list
and non-name room values. This is not a measured runtime
delta; do not claim that every rename necessarily destroys
a plan. Runtime delivery, exact branch conditions and
persistence remain untested.

The actual map_plan dispatcher target 0x389cf4 has a
normal return at 0x389f08; the longer returned range also
contains separate neighboring parsers. The first parser
reads only params[0] and params[1] numeric fields, creates
a different object via 0x30a0dc, calls its two setters at
0x389dbc/0x389dd8, and emits selector 0x110b at 0x389e78.
No room-name string or repeated room records are supplied
by this parser. It is not a demonstrated alternative
room-name-only operation. Do not assign behavior of its
neighboring parsers to map_plan.

Decision: keep stock rename_room disabled in the editor.
Do not use a successful transport acknowledgment as a
substitute for the strict name-only readback. The existing
offline native catalogue codec and guard provide a useful
basis for separately qualified non-live name-edit previews,
but do not authorize any native-file replacement, internal
IPC injection, firmware changes, or a live experiment.
The next implementation milestone should be an explicitly
inert rename preview with preserved plan-specific fields;
a persistent device update needs a separately qualified
method and controlled before/after/reload evidence.
No robot access, commands, firmware execution, native
map or HA configuration writes occurred.

## 10 December — independently guarded native room-name preview

Added `native_room_name_preview.py`, an inert snapshot-only API.
Requires an independently qualified catalogue, unique native map and
room, exact source identity, valid requested name and complete existing
strict delta/binding checks. Builds hypothetical catalogue bytes only
in RAM; returns aggregate booleans and counts, never bytes, source
identifiers, names, RPCs or a command. By default all cleaning-plan names
remain untouched. Explicit mirror selection previews only identical
old-name references; distinct plan-specific names and every non-name
field (including field_20), plan metadata, room order, and all other
files remain intact. This is a conservative preview policy rather than
a claim about vendor propagation. Synthetic tests cover both active
and inactive maps, mirror modes, distinct plan names, field preservation,
stale identity, unknown IDs, invalid names and guard refusal. The prior
strict validator is unchanged. No HA UI or native file replacement
mechanism was deployed. All hardware/navigation interlocks remain false.

## 10 December — native room-name preview validated on saved archives

The individually approved, SHA-verified offline job returned 0.
The new native_room_name_preview.py implementation at fb8e745
passed all 16 hypothetical name-only previews: six on the first
archive (three rooms), ten on the second (five rooms). Every
default-mode trial preserved plan names and every explicit
mirror-mode trial updated exactly one matching old-name mirror.
All eight stale-source-identity trials were rejected.
The unchanged strict guard rechecked native binding, plan room
order/count, all non-name fields and every other snapshot file.
Both complete archives retained their original SHA-256 and file
identity. No private room names, IDs, geometry or hashes exported.

This qualifies the offline preview against both saved archives,
not a device edit, current physical-floor identity, or persistence.
Stock rename_room remains disabled due to the qualified plan
reconstruction risk. Next integrate the inert preview into the
existing native workspace using an explicitly snapshot-bound room
selection, without adding any command or native-file write route.
Keep browser-local presentation distinct from independently checked
MRPT deltas; do not claim client-only name changes are validated
unless the actual source-bound preview has been evaluated.
All hardware and navigation interlocks remain false. No HA
configuration, archive or robot map changes occurred.

## 10 December — reversible single-catalogue candidate preparation

The running HA validator is separately qualified for 16 accepted
and 10 refused hypothetical intents (c3fee6f). That does not
demonstrate a persisted device edit. Instead of the factory
rename_room path, which can reconstruct cleaning-plan records,
prepare a single native catalogue delta with the byte-exact
codec. The previous same-content replay on 5 December
(test-same-map-replay.py, V8-map-restore-research.md) provides
evidence that isolated writers and a normal reboot can preserve
an unchanged native snapshot. It does NOT prove that modified
catalogue bytes are accepted or safe to install.

Added native_rename_transaction.py. It shares the reviewed
snapshot/ordinal resolution and private candidate construction
with the existing offline preview. Public preview and HA
validation contracts remain unchanged; neither returns native
catalogue bytes. The new offline module constructs only one
modified catalogue in RAM, rechecks that exact byte sequence
using the strict rename guard, and keeps the original bytes
plus fingerprints of every captured member. It independently
rebuilds the candidate from trusted archive/PNG/intent inputs.
The recovery preview requires the exact proposed snapshot and
restores the original bytes in memory, not a reverse name
substitution. This avoids overwriting plan-specific names that
happen to match the proposed name. Synthetic tests exercise
both mirror policies, exact field preservation, stale intent,
forged candidates, and refusal when unrelated files or bytes
differ. Private candidates have no archive serializer, device
transport, command generation or file-write API.

Next run the same candidate/recovery checks against both
independently pinned saved archives. Before designing a live
single-file transaction, obtain fresh qualified active map,
writer/lifecycle evidence, immutable original backup and a
separately approved rollback and reboot protocol. Do not reuse
the historical same-content replay as an altered-content
installer. No current device write, backup replacement,
activation, physical-floor assertion or navigation permission.

## 10 December — reversible candidate audit on both native archives

The separately approved read-only audit returned code 0.
The installed reference MRPT decoder was verified against its
pinned SHA-256. Both immutable source archives and independently
qualified workspace PNGs were verified before and after the audit.

All 16 private single-catalogue candidates (six for three rooms
and ten for five rooms, respectively) were prepared, rebuilt
identically from the pinned input, and restored byte-exactly in
memory. Eight exact plan-name mirrors were updated across the
explicit mirror-policy cases. Sixteen attempts to recover from
an unexpected observed snapshot and eight forged-candidate
attempts were rejected. In total: 72 successful checks across
preparation, deterministic reconstruction, simulated recovery
and negative cases. No native candidate bytes or private
identifiers were exported.

This is evidence of reversible, source-bound candidate generation,
not device installation or actual persistence. The historical
5 December same-content replay must not be used as an altered-
content installer. Before a live experiment, obtain a new
read-only device snapshot and verify its exact member inventory,
active map identity and catalogue, confirm docked/idle conditions,
and design a separately authorized maintenance and recovery
transaction with immutable original bytes and writer isolation.
Unexpected post-reboot changes must block automatic replacement.
No robot commands or archive, workspace or HA configuration writes
occurred. Native write, persistence and navigation flags remain false.


## 10 December — exact capture comparison and continuation checkpoint

Added native_rename_capture_comparison.py and its synthetic regression
suite. Rebuild the private candidate from independently pinned original
inputs before classifying a pair of supplied snapshots. Distinguish exact
original, exact proposed, nonmatching captures, unexpected member inventory,
unexpected non-catalogue bytes, unexpected catalogue bytes and invalid
capture. All captured members are compared, not only the finished grid or
the room list. Neither equality nor classification proves that a capture
is fresh, authentic or a complete inventory of the actual device. The
caller must supply independently verified capture provenance and inventory.
The comparison never authorizes firmware writes, rollback, persistence
or navigation, and never emits private names, source hashes or bytes.

The two new regression methods (14 classification subcases across
both mirror policies, plus a forged-candidate rejection) ran successfully
using the pinned MRPT parser. At commit 74717a6e389be33073e2eb2ec11b0c6c08e6e98f
all eight push/PR workflow runs completed successfully; push diagnostic
run 48513226717 contains the actual test output.

A read-only HA state check on 10 December found both vacuum entities
docked, Floor Control not busy and not pending, but its active floor
remains unconfirmed (review required). No fresh native file capture,
device command, configuration change or installation was performed.
Do not confuse HA docked state with qualified native identity.

NEXT: obtain a separately authorized read-only fresh two-pass capture.
Review collector provenance and inventory (including unfinished lifecycle
members), normalize only the verified mnt/UDISK prefix, and compare the
complete captured native set against each pinned archive without exporting
private identifiers. If neither exactly matches, do not repurpose an old
candidate; qualify the fresh baseline and regenerate any preview only
from that baseline. A live write/rollback or reboot protocol is a separate
milestone requiring writer isolation, immutable original bytes, fresh
identity and explicit authorization. All interlocks remain false.


## 10 December — fresh baseline audit prepared

The HA template state and fixed maintenance_bridge_viomi diagnostic
were checked successfully. Both local/cloud vacuum entities are docked,
charging is on, battery is 100%, no pending transaction was found.
The historic last switch identifies the ground floor, but the live
map ID is unavailable and Floor Control remains in review. The fixed
diagnostic does not perform a live native capture. The existing
viomi_native_rename WebSocket validates archival name-change intents
only; it does not supply a live capture or execution route.

Added audit_fresh_native_baseline.py and synthetic tests. The audit
checks the reviewed installed capture and control module SHA pins,
uses the existing shared floor lock and docked checks, verifies the
two privately pinned saved archives before and after the read, and
requires two matching authorized SSH reads with remote_write_requested
false. Verify each member digest, bounded size and known path before
normalizing the exact mnt/UDISK prefix. Compare all members, including
unfinished lifecycle files, and report only aggregate counts and
candidate/inventory flags. Refuse rather than infer identity from a
matching catalogue or a historical floor label. Temporary scratch
files are used to load the existing reader; there are no native or
configuration writes, robot-control RPCs or archive replacements.

At commit b7daf60f8f134110ea4d490964709d4eb8e939d1 all eight CI
runs succeeded, including the three new tests (push diagnostic run
48515368870). The exact two-file bundle was checksum-verified and
prepared in Maintenance Bridge v4. It has NOT been executed; separate
approval of that specific plan is still required. No runtime evidence
from the new audit exists yet. The installed-module pins, archive
provenance and current capture are still gates; if a gate fails,
investigate without widening it or using a different execution path.

NEXT: obtain specific approval for the prepared audit, collect its
bounded result, and distinguish exact archive match from changed
members or unqualified capture. Do not prepare a native-file write
from historical archives. All persistence, write and navigation
interlocks remain false.


## 10 December — fresh baseline audit completed

The specifically approved Maintenance Bridge v4 plan completed with
returncode 0, no truncation and empty stderr. The report verified two
matching authorized SSH reads, seven captured native members, unchanged
owner-pinned archives, a consistent inventory and a complete unfinished
file pair. Finished candidate evidence was not qualified.

Compared with the archived ground-floor set, the current capture has
no missing members, two additional members and three differing common
members. The native room catalogue is byte-identical. Compared with
the upper-floor archive, one member is missing, three are additional,
three common members differ and the catalogue differs. Neither archive
is an exact match. Ground-floor catalogue identity is evidence, not
physical-floor or active-map proof. The result does not identify which
three common members changed or which finished-candidate predicate
failed; further read-only evidence is required.

No robot-control commands, native-file writes or HA configuration
writes occurred. The existing pinned archives were not modified.
The completed plan is not reusable. Keep all write, navigation and
persistence interlocks false.

NEXT: add a bounded, privacy-preserving diagnostic of failed candidate
qualification predicates and per-member equality categories (no
private paths, raw data or source hashes). Distinguish scheme/grid
geometry and lifecycle changes from catalogue changes; do not assume
that the catalogue match establishes current map identity. Obtain
separate approval for any new live capture. Do not prepare a native
write from either historical archive.


### 2026-12-10 — fresh native baseline audit V2 prepared

- Reviewed code: `059acd6abd46120ad7f7589e6c8b9ccbfd6bc244`. All eight push/PR workflow runs passed after correcting the fixed scheme-category regex.
- V2 adds fixed member-category comparisons, aggregate grid-cell differences, scheme-section equality and observational qualification predicates cross-checked against the existing comparator. No relaxation of the native-write guard.
- The three pinned Python files were prepared and hash-verified by the maintenance bridge. Execution still requires a separate explicit authorization; no live V2 result yet.
- Next: inspect the failed predicates and changed member categories from a fresh read-only capture. Do not equate catalogue equality or matching grid prefixes with physical-floor confirmation or native-write permission.


### 2026-12-10 — fresh native baseline audit V2 completed

The specifically approved plan cb623de799b741aaaf88a8ba48abd244 completed
with returncode 0, empty stderr and no truncation. Both authorized SSH
read passes agreed; all seven captured members and archive pins verified.
The original archives were unchanged. Inventory remains consistent, both
finished members and the complete unfinished pair are present.

Exactly one of eleven observational qualification checks failed:
scheme_matches_finished_grid. The decoder returned a parsed candidate,
valid map ID and finished-grid digest, simulation eligible with zero
review flags. These other successes do not override the failed check.

Ground-floor comparison: the catalogue and config marker are byte-exact;
finished SLAM, finished resume and the scheme file differ; the unfinished
SLAM and unfinished resume are additional. Scheme preamble and cell bytes
are identical to the archived scheme; the opaque trailing bytes differ
while their length is unchanged. The grid-prefix audit does not decode the
entire scheme or identify which suffix sections changed.

All six grid comparisons share a comparable metric frame of 640000 cells.
Current finished vs archived ground-floor finished: 9965 different
(1.5570%); current unfinished vs archived ground-floor finished: 17535
(2.7398%); current scheme vs archived ground-floor scheme: zero. Current
scheme vs current finished: 9965; current scheme vs current unfinished:
17535; current finished vs current unfinished: 21975 (3.4336%).
Against the upper-floor archive, current scheme differs by 39601 cells
(6.1877%), finished by 40034 (6.2553%), unfinished by 45122 (7.0503%);
the native catalogue differs and the scheme member identity differs.
Neither archive is an exact match.

Evidence supports an archival ground-floor association and independent
checkpoint/room-scheme evolution, not proof of physical floor, active
navigation geometry, corruption, or firmware lifecycle causality.
No physical-floor, persistence, map-write or navigation authorization.
No robot-control commands, native writes or HA configuration writes.

NEXT: reuse the already reviewed full-scheme semantic decoder and compare
the live scheme with the independently pinned ground-floor reference,
especially area, wall, door, pose and non-cell grid sections. Preserve
the same read-only/provenance gates and report only aggregate equality
and counts. Determine whether the differing equal-length suffix is
limited to dynamic pose fields or includes room geometry. A separate
approved live capture is required; do not modify the qualification gate
or promote an old catalogue candidate to an installation.


### 2026-12-10 — fresh native scheme semantics audit V3 prepared

At commit 2f3eba0316da26ef3c578740ff93fb89997df6ca, the V2 collector
accepts an optional offline section-comparison callback after verified
two-pass capture and archive-pin checks. The new entry point
audit_fresh_scheme_semantics.py uses the separately pinned public
native_mrpt.py and the existing full-grammar semantic cross-check.

The new reader records ten exact contiguous serialized sections
(header, grid, two individual top-level poses, pose list, areas, walls,
doors, extra pose list, footer) and verifies full byte reconstruction.
It reports only section equality, bounded counts and changed-section
labels. Raw byte equality catches even differences that numeric decoded
comparison may hide. An archival association requires same scheme member,
byte-identical catalogue and identical static serialized sections; it is
NOT physical-floor confirmation or proof of the pose runtime semantics.
No authorization gate has been relaxed.

All four new synthetic tests using the actual pinned decoder passed
(push diagnostic run 48522508350); all eight push/PR workflows succeeded.
The immutable six-file job was prepared and SHA-verified in Maintenance
Bridge v4, plan 727ce1280a1d4c129fb34982d6944195. Execution awaits
specific authorization. No new live capture or runtime V3 result yet.
Next: determine which serialized sections differ and whether the two
top-level pose records alone account for the differences. No map write,
restore, robot command or HA configuration change is authorized.


### 2026-12-10 — fresh native scheme semantics audit V3 completed

The specifically approved plan 727ce1280a1d4c129fb34982d6944195
completed with returncode 0, no truncation and empty stderr. Two
matching authorized SSH passes, seven native members, unchanged
owner-pinned archives, consistent inventory and complete unfinished
pair were reverified. The V2 quantitative differences were reproduced
exactly. Only scheme_matches_finished_grid still fails the existing
eleven-condition observational qualification.

Both archived comparisons fully consumed the reconstructed scheme
grammar and reconstructed every byte from ten contiguous sections.
For the ground-floor archive, exactly pose_1 and pose_2 differ.
All eight other sections are byte-identical: header, entire grid
including settings, pose list, areas, walls, doors, extra pose list,
and footer. The three areas, four doors, zero walls, zero primary
pose-list entries and 1348 extra poses match. Scheme member identity
and catalogue are also identical. The raw comparison corroborates
the independent decoded section equality. The ground-floor archival
association is supported. For the upper-floor reference, scheme
member and catalogue differ, as do grid, both poses, areas, doors
and extra pose list (five areas, 12 doors, 1407 extra poses).

The term static sections here is an analytical grouping, not a proof
of the firmware lifecycle. Exact meanings of the two differing pose
records remain unverified. Neither archived association nor this
single docked capture establishes physical floor, live navigation
geometry, persistence, or safe installation. Finished SLAM still
differs from the scheme grid by 9965 of 640000 cells (1.5570%).
No robot control commands, native writes, HA configuration changes
or archive changes occurred.

NEXT: implement an explicitly read-only archival-association
classifier with separate checkpoint-coherence and physical/runtime
qualification dimensions. Require unique archive association, exact
catalogue and scheme-member identity, exact non-pose serialized
sections, verified source provenance and supported inventory;
include negative tests for ambiguous references, altered geometry,
unexpected member sets and unavailable captures. Preserve the
existing Floor Control and write/navigation gates unchanged. Use
the V3 observation to motivate that design, not as permission to
rewrite a map or to assume that both pose records are harmless.


### 2026-12-10 — exact archival association and HA sensor publisher prepared

Added observe_floor_identity_exact.py. It reuses the established
observe_floor_identity inventory, provenance, independent reference,
metric-frame and decoded-section checks, adds exact non-pose serialized
section equality, and keeps archive identity separate from the existing
checkpoint reference gate. The production entry point reuses the V3
capture's owner-pinned archive and member digest checks, shared lock,
and now requires both fresh Floor Control and legacy docked guards
before and after the two-pass SSH capture. The pure classifier itself
does not claim caller provenance or authorize physical floor, writes,
persistence, navigation, restore, or room cleaning.

Added publish_archival_floor_exact.py. The new one-shot publisher only
accepts a unique, fresh exact observation with verified caller
provenance, unchanged owner-pinned archives, two fresh docked guards,
and consistent checkpoint evidence. It passes only the existing
allowlisted diagnostic contract to the local HA MQTT sensor
sensor.viomi_archiwalny_kandydat_mapy. No new entity, discovery change,
retained state, scheduler or Floor Control mutation. Existing TTL
remains 180 seconds. On refusal there is no attempted publication;
a network failure during publication is reported as unconfirmed.
No device-control action is available through the sensor.

Six new exact-classifier tests using the actual pinned MRPT decoder
and four publisher boundary tests passed. These include signed-zero
differences in a static section which the old decoded comparison
would accept, tampered members, duplicate archives and stale or
unqualified observations. At commit
a386ab7f48ce8585ea0c74ca87f706a33aaa0b69 all eight push/PR workflows
passed (push diagnostic run 48524636277).

A read-only HA state check found the robot docked, charging, battery
100%, Floor Control review required, no busy/pending transaction,
and existing advisory sensor unavailable. The exact ten-file job
has been prepared and SHA-verified by Maintenance Bridge v4:
plan e6fe59244676415f93cf13601335e8c3. It has NOT executed.
A specific approval must cover both the new capture and the
conditional single local MQTT observation. Next: verify execution
and read back the existing sensor and unchanged Floor Control state.
Do not enable periodic execution, native writes or navigation from
this observation.


### 2026-12-10 — exact archival association published and verified in HA

Specifically approved plan e6fe59244676415f93cf13601335e8c3 completed
with returncode 0 and no truncation. Both fresh docked HA reports
had age 0.0 s. The exact non-pose section observer recognized the
unique archived ground-floor candidate, with 9965 differing SLAM
cells and the existing checkpoint reference gate still false.

One unretained diagnostic observation was published using the
existing MQTT sensor contract, TTL 180 seconds. Independent HA
template readback confirmed sensor.viomi_archiwalny_kandydat_mapy
state obserwacja, candidate parter, matching observation epoch,
9965 changed cells and complete unfinished pair. Physical-floor
confirmation, active-floor confirmation and navigation authorization
remained false. Floor Control busy=0, pending=0, review=1. Robot
docked, battery 100%. No robot commands, native writes, HA config
changes or Floor Control mutation.

This is a runtime-verified one-shot diagnostic, not installation of
an automatic observer or proof of browser rendering. The observation
expires normally. Do not treat retained historical data or the
archive association as an active-map confirmation.

NEXT: review the existing dashboard consumption and safe refresh
design. Prefer a single bounded on-demand observation over an
unnecessary frequent SSH polling loop. Preserve TTL, independent
freshness gates, and all navigation and map-write interlocks.
Separately investigate firmware checkpoint coherence and the
qualification needed before any actual room-name transaction.


### 2026-12-10 — existing standard HA dashboard template verified

While the specifically approved MQTT observation was still fresh,
the exact Jinja content from archival-floor-standard-markdown-card.yaml
was rendered by the actual HA template engine, using current sensor
attributes and current Floor Control state. The rendered output was
"Archiwalny kandydat: parter", 9965 differing SLAM cells, and the explicit
warning that active floor confirmation, room/zone cleaning and restore
remain blocked. The existing V3 gallery uses this same Markdown card
contract. No new UI resource or dashboard change is required for this
diagnostic text. Browser layout and installed view configuration were
not independently inspected in this turn.

Decision for the next implementation milestone: retain the existing
180-second, non-retained diagnostic contract and avoid periodic SSH
polling just to keep the indicator green. A future on-demand refresh
should have a fixed, reviewed entry point, bounded runtime and a
single in-flight operation; it must not expose arbitrary shell or
Python execution through a dashboard card. It requires separate
installation approval. The existing sensor can naturally expire.
Prioritize the distinct native-room rename/SLAM coherence research
rather than repeatedly re-proving the same archival association.
No persistent observer, scheduler, map edit or navigation unlock
was installed.


### 2026-12-10 — fixed owner archive refresh qualified offline

The existing archive_refresh_local.py now has nine passing isolated
regression methods, including install idempotence, private permissions,
tampered source/bundle and symlink refusal, extra-member refusal,
single-flight lock, 60-second attempt cooldown, clock rollback and
stale/future report rejection, sanitized result validation, real synthetic
subprocess timeout and output limits, and absent Supervisor environment.
The actual fixed observer is not executed by those tests.

All eight push/PR workflow runs passed at commit
df6fbf934b6b9b3784dbaff37d4d4b1000f431f5 (diagnostic run 48535730534).
All ten dependency SHA-256 pins were independently checked against the
exact repository sources, including the public MRPT decoder pinned
separately. The complete eleven-file installation bundle was prepared
and hash-verified by Maintenance Bridge v4, plan
ab608ad0b581405dbc185b08eb5c6a90. This plan has NOT been executed.
It installs only the fixed owner CLI and its private verified bundle
under /config/viomi-map-manager/archive-refresh-v1; no observer run,
configuration change, HA service registration, scheduled execution,
robot commands or native map changes. Supervisor API access is disabled
for this installation job. Any first live refresh is a separate action.

NEXT: obtain specific approval for installation, verify its result,
then separately qualify a single owner-triggered refresh and its
expiring MQTT observation. No new dashboard execution endpoint or
generic terminal interface. Retain the existing active-floor and
navigation interlocks; no periodic SSH polling.


### 2026-12-10 — fixed owner archive refresh installed and verified

The owner specifically approved plan ab608ad0b581405dbc185b08eb5c6a90.
Maintenance Bridge returned state done, returncode 0, outcome installed,
empty stderr and no truncation. Independent post-install read-only SHA-256
checks of all eleven installed files (the fixed refresh_archive.py and ten
bundle modules) matched the reviewed source pins. HA template readback
confirmed docked, charging on, battery 100%, advisory unavailable,
Floor Control active floor empty, review=1, busy=0 and pending=0.

Installation did not run the observer, register a service, change HA
configuration, restart HA, issue robot commands or modify native maps.
The one-shot installation plan is consumed and must not be replayed.
A real refresh through the installed owner CLI is still unverified.
NEXT: separately authorize one bounded invocation of the fixed installed
CLI with the required local Supervisor environment, verify its fresh
advisory MQTT readback and unchanged interlocks. Do not start a scheduler
or enable a dashboard execution endpoint. Keep native map writes blocked.


### 2026-12-10 — installed owner refresh functional acceptance PASS

The specifically approved plan 0a0f15a805254b95a48a9893e03a11fa
ran the installed fixed CLI (Python isolated mode, no bytecode output).
Maintenance Bridge returned done, returncode 0, no truncation and empty
stderr. The CLI completed a new read-only observation, identified the
ground-floor archival candidate, found the same 9965 changed SLAM cells,
and published one expiring local MQTT advisory with TTL 180 seconds.
The checkpoint reference gate remains false.

Independent HA template readback at observation age 10.3 seconds
confirmed sensor state obserwacja, the same observation epoch and
candidate, and 9965 changed cells. The robot remained docked, charging
on, battery 100%; Floor Control active floor empty, review=1, busy=0,
pending=0. Physical floor, active-floor confirmation, native writes
and navigation authorization remain false. The exact existing Markdown
card template rendered successfully in HA, displaying the candidate
and 9965-cell discrepancy with the explicit restriction warning.
Browser rendering was not inspected. No robot-control commands,
robot map writes, HA configuration changes or Floor Control mutation.

This qualifies the installed owner-triggered refresh end-to-end.
No new dashboard execution endpoint, scheduler or continuous SSH
polling was installed. The advisory expires naturally. The finished
SLAM vs scheme mismatch is unresolved; do not lower existing
qualification gates. NEXT: prioritize read-only firmware lifecycle
and checkpoint coherence analysis rather than repeat the same
successfully validated refresh. Native rename installation still
requires a fresh qualified source, writer isolation and separate
rollback/persistence evidence.


### 2026-12-10 — targeted stock checkpoint writer audit prepared

The previously validated installed archival refresh is complete.
The next unresolved question is the separate lifecycle of the saved
room scheme and finished/unfinished SLAM checkpoint files. Earlier
stored timeline evidence and the fresh exact observer consistently
show a stable room scheme, a changed finished grid and an independent
unfinished pair. This is not a diagnosis of firmware corruption or
proof of native navigation safety.

Added arm_checkpoint_calls.py and synthetic ELF/ZIP tests. The new
static audit uses the previously stored factory 0017 everest-server
member, with the independent factory SHA-256 pin. It does not extract,
load or execute the ELF. Five previously investigated address windows
(loadSchemeSlamData candidate 0x4e2a40, loadSlamData 0x4e6bb0,
loadFinishedSlamData 0x4e76bc, saveSlamData 0x4e7be4 and
saveFinishedSlamData 0x4e7dac) are treated as bounded candidate ranges,
not proven function extents. Exact fixed filename literals, separate
finished/unfinished references, A32 direct branch candidates and
per-window counts are reported alongside bounded factory instruction
words. Stripped/unknown names, indirect branches and Thumb paths
are not silently assigned semantics. No private device/map data is
read or emitted.

All three new synthetic test methods and all eight push/PR workflow
runs passed at cd7d0f2e84b210dd15de82c57970ed3b7eb759bc
(diagnostic run 48538854018). Maintenance Bridge prepared and
SHA-verified the five-file bundle, plan
1ed1b11a21fa49b5a6b4ed61ce0fc430, with no Supervisor API access.
This exact plan has NOT been executed. It requires its own approval.
NEXT: collect the bounded result; independently disassemble the
factory words and qualify paths/callers for finished and unfinished
writers. If a static premise is unqualified, investigate rather than
relax the checkpoint, write or navigation gates. No robot access,
firmware execution, native or HA configuration write is authorized.


### 2026-12-10 — first static checkpoint audit refused; V2 prepared

The specifically approved plan 1ed1b11a21fa49b5a6b4ed61ce0fc430
returned state failed, returncode 1, empty stdout, no truncation
and the generic stderr "ERROR: static checkpoint audit refused".
No instruction evidence or verified source identity can be inferred
from this run. The consumed plan must not be replayed. The cause
remains unknown: the first version hid the specific failed condition.
Historical 3 December records corroborate the fixed archive path,
everest-server ZIP member and expected factory SHA-256; this does
not verify the current archived bytes.

V2 retains exactly the same factory archive/member/hash pin, ARM
windows, read-only access and size/metadata checks. It adds fixed
failure-stage labels for archive acquisition, ZIP and member checks,
ELF/window/scan, archive recheck, and output encoding. A refusal
returns code 2 and a bounded JSON diagnostic without private path
or exception details. If the output limit requires it, only the
optional sample lists are reduced with explicit truncation flags;
all counts and complete fixed instruction windows are preserved.
No source-integrity check or navigation/write gate is relaxed.

All five synthetic tests and all eight push/PR workflow runs passed
at adb086842c32d92a548da9079c6f01dce38c4e46
(push diagnostics 48540313437). The five-file V2 bundle was prepared
and SHA-verified in Maintenance Bridge, plan
6a666460c1e441ac9a08e39bc25ca66c, no Supervisor API access.
It has not executed; separate specific approval is required.
NEXT: collect V2 output; either qualify the fixed windows and
callsite evidence, or diagnose precisely the reported refusal.
No new robot access, firmware execution or device/config/map
changes were performed or authorized.


### 2026-12-10 — checkpoint V2 source refusal, V3 verified, focused V4 prepared

Approved V2 plan 6a666460c1e441ac9a08e39bc25ca66c returned code 2
with archive_first_read / FileNotFoundError. The expected historical
ZIP path was unavailable. No firmware analysis occurred in V2.

Approved V3 plan 98e63b37dc284be1b3765c591d7fb77f completed with
returncode 0, no truncation and empty stderr. The earlier-established
offline SquashFS inventory contained one image with one matching
everest-server member, zero unreadable images/members and zero SHA
mismatches. The image inventory was unchanged. All five fixed A32
windows were returned, together with seven direct BL references.
No defined symbols qualified the proposed names: retain candidate
labels rather than claiming exact vendor function names.

Independent LLVM A32 disassembly of the returned exact V3 words
(no ELF execution) refines the earlier candidate window boundaries:

- Read wrapper at 0x4e76bc reads object fields +0x6c/+0x70 and
  calls 0x4e6bb0 at 0x4e7738; the adjacent, distinct wrapper at
  0x4e77b8 reads +0x84/+0x88 and calls it at 0x4e7834.
- Write wrapper at 0x4e7dac reads +0x6c/+0x70 and calls
  0x4e7be4 at 0x4e7e28; the adjacent wrapper at 0x4e7ea8
  reads +0x84/+0x88 and calls it at 0x4e7f24.
- All four sites set r2=1 before the shared routine call.
  Both path groups use the same common save/load routines;
  the prior broader window contained several adjacent functions.
- The generic writer at 0x4e7be4 takes a string argument from r1,
  checks parent+0x10, constructs temporary objects, and reaches
  0x206d4c, 0x20665c and 0x206e0c in that order. Exact imported
  identities, error semantics and durability are not yet qualified.
- A32 direct BL references at 0x23dd08 -> 0x4e76bc,
  0x23de34 -> 0x4e7dac, 0x23e02c -> 0x4e2a40 establish
  static callsites, not executed sequence or same-function proof.
- Distinct exact file literals were correlated at 0x4e43f8
  (finished grid) and 0x4e4508 (unfinished grid); separate resume
  literals also exist. The association of those strings with
  object fields +0x6c or +0x84 has not been verified yet.
  Do not assign the path fields from guessed function names.

This is strong evidence for shared serialization with distinct path
selection, not proof of normal runtime checkpoint divergence,
physical floor, persistence, writer isolation or safe room navigation.

Added arm_checkpoint_field_binding.py to reverify the eight selected
literal pairs, seven direct edges and twelve exact wrapper instructions,
then return five narrow windows around path initialization and callers.
Four synthetic regression methods and all eight CI workflows passed
at 43c0ab849af08f70d4307aac23302888e0ca03ef. The seven-file bundle
was prepared and SHA-verified, plan 4ca95ca9a30e4d5e87783ac09a4164a8,
but NOT executed. A separate specific approval is required.
NEXT: resolve filename-to-field dataflow, and caller conditions.
No robot access, firmware execution, native/HA configuration writes
or permission changes. Existing navigation/write gates stay false.


### 2026-12-10 — V4 complete: distinct checkpoint dispatch cases

Specifically approved plan 4ca95ca9a30e4d5e87783ac09a4164a8 completed
with returncode 0, empty stderr and no truncation. One unchanged
saved SquashFS image and its one exact SHA-pinned everest-server
member were verified. All eight selected filename reference pairs,
seven direct calls and twelve exact wrapper words were reverified.
The five fixed instruction windows were returned.

Local LLVM A32 disassembly of the returned grid-path window
(0x4e4380..0x4e45e0) and dispatcher window (0x23dc80..0x23e0c0)
provides the following more specific static evidence:

- At 0x4e43f8..0x4e4408, r1 is the verified finished-grid literal
  0x90731c, r2=15, r0 a temporary string, followed by BL 0x206080.
  Its constructed temporary is passed to 0x205bb8 at 0x4e4468
  with destination r5. The assignment of r5 before this window
  remains to be qualified.
- At 0x4e4490, ADD r11,r4,#0x84 explicitly establishes the
  second object destination. The verified unfinished-grid literal
  0x9073a8, length 26, is passed to the same 0x206080 at 0x4e4518;
  the constructed temporary is passed to 0x205bb8 at 0x4e4574
  with r0=r11 (0x4e4550). This strongly associates the second
  field group with the unfinished path; the imported helper
  identities and complete alternative branches remain unqualified.
- Dispatcher CMP r3,#36 (0x23dce8) / BNE guard selects the
  0x23dd08 call to 0x4e76bc. CMP r3,#37 (0x23dcdc) /
  BEQ 0x23de1c selects the 0x23de34 call to 0x4e7dac.
  CMP r3,#62 (0x23dd10) / BEQ 0x23ddfc selects the newly
  identified 0x23de14 call to the second writer at 0x4e7ea8.
  These separate handlers each branch to common completion
  0x23ddc8, rather than forming one consecutive write sequence.
- The second loader 0x4e77b8 is called at 0x23e00c, in a
  less-than-62 branch starting at 0x23dff4; its exact selector
  depends on dispatch constraints outside the returned window.
  The scheme-related candidate 0x4e2a40 is separately called
  at 0x23e02c and also returns to common completion. Do not assign
  a public RPC or exact incoming selector to it without evidence.
- The separate resume-data literal references remain distinct.
  No conclusion about matched grid/resume write atomicity or
  persistence follows from these static paths.

The selector constants are internal comparisons, NOT public
control commands or proof of a runtime event. These findings
make independent checkpoint evolution plausible, not evidence
that the present 9965-cell discrepancy is harmless for navigation.
No change to Floor Control, native writes, or safety interlocks.

V5 arm_checkpoint_dispatch.py rechecks the preceding exact words
and adds eight known direct edges, six fixed factory diagnostic
string references, and four missing constructor/dispatcher windows.
The factory literals are bounded ASCII, not runtime device logs.
All three new synthetic test methods and all eight CI workflows
passed at 9bac635945dd1a8880f3a93ff71cbfa4cf693c89. The eight-file
bundle was prepared and SHA-verified by Maintenance Bridge, plan
1658af1dcb654e0ea5130751e7dcda6c, no Supervisor API access.
It has NOT executed. Specific approval is required.
NEXT: resolve r5 initialization and the actual factory diagnostic
labels, then qualify the common string/I/O helpers and the relation
between scheme and independent checkpoint writes. No robot access,
firmware execution, native map or HA configuration writes occurred.


### 2026-12-10 — checkpoint V5 complete; finished and unfinished path fields qualified

The specifically approved plan 1658af1dcb654e0ea5130751e7dcda6c
completed with returncode 0, no truncation and empty stderr.
The stock SquashFS source and pinned everest-server SHA-256 were
reverified and the image inventory was unchanged. Twenty-four
instruction checks, fifteen direct calls and six bounded diagnostic
literals succeeded.

The exact factory diagnostic strings identify the first checkpoint
load/save as finished SLAM, the second checkpoint load/save as
unfinished SLAM, and the distinct calls as load scheme map and
delete finished SLAM. The diagnostic literals are statically
associated with separate dispatcher cases, not observed runtime
events or public command identifiers.

Independent LLVM A32 disassembly of the returned V5 constructor
suffix (0x4e41cc..0x4e4380), joined to the contiguous V4
grid-path window, resolves the remaining destination-register
question:
- 0x4e41dc preserves the object base in r4.
- 0x4e4224/0x4e4228 initialize distinct string fields at
  object+0x6c and object+0x84 (with length fields +0x70/+0x88).
- 0x4e4350 ADD r5,r4,#0x6c establishes the first destination;
  the finished-grid literal 0x90731c feeds the path builder
  0x206080 at 0x4e4408, and MOV r0,r5 at 0x4e4444 supplies
  the assignment helper 0x205bb8 at 0x4e4468.
- 0x4e4490 ADD r11,r4,#0x84 establishes the second destination;
  unfinished-grid literal 0x9073a8 feeds the same builder
  at 0x4e4518; MOV r0,r11 at 0x4e4550 supplies the same
  assignment helper at 0x4e4574.
Together with the already verified wrapper words and the factory
diagnostic cases, this strongly qualifies the first field group as
finished and the second as unfinished. Both write wrappers call
the common 0x4e7be4 routine. The scheme load is a separate
dispatcher case. The names of the two string imports remain
to be independently resolved.

Local disassembly of the complete previously returned writer
window 0x4e7be4..0x4e7dac shows a path argument in r1 saved to
r6; the routine checks parent+0x10, constructs temporary objects,
and calls 0x205cfc, 0x206d4c, 0x20665c and 0x206e0c at
0x4e7c38, 0x4e7c94, 0x4e7cb4 and 0x4e7cbc respectively.
The first normal return sets r0=1 at 0x4e7cf0, while the
parent-null branch returns zero. This is a static return path,
not proof of durable successful persistence. The independent
catalogue writer 0x252e18 and object+0x2c0 were previously
qualified. Resolve the selected stream calls using actual
relocations before asserting their exact imported identities.

The V6 entry arm_checkpoint_io_imports.py compares those bounded
writer callsites and the separate catalogue writer with actual
ELF relocation-backed imports. The shared dynamic import resolver
now loads room-specific trace helpers only when needed; no change
to its relocation qualification. Three new synthetic regression
methods, three existing dynamic import tests and all eight CI
workflows passed at c10d362c71fb17562176a5a3a980d562d002b159
(push diagnostic run 48549770367). Maintenance Bridge prepared
and SHA-verified the eight-file V6 bundle, plan
753861680a3f4515bf58093659c2f546, with HA API access disabled.
It has NOT executed. Specific approval is required.

NEXT: resolve stream open/write/close and path assignment helpers,
compare the direct call inventories of the SLAM and catalogue
writers, and distinguish confirmed import identities from unresolved
local/indirect effects. Independent checkpoint architecture does
not by itself prove correct synchronization, actual physical-floor
identity, safe navigation or safe catalogue replacement. No firmware
execution, robot access, native or HA configuration writes occurred.
All write/navigation interlocks remain false.


### 2026-12-10 — V6 exact-anchor refusal; evidence-based V6r1 prepared

Approved plan 753861680a3f4515bf58093659c2f546 returned code 2
at fixed_writer_import_resolution / previous_checkpoint_instruction_mismatch.
The source acquisition succeeded: one saved SquashFS image and one
exact pinned factory ELF, no unreadable or nonmatching members and
unchanged image inventory. Import identities and writer comparison
were not returned. No device or configuration changes occurred.

An independent local unpacking of the already returned V3, V4 and V5
little-endian instruction windows verified all twelve checkpoint words
used by V6, and the six selected stream/cleanup direct-call targets
inside the shared writer. The remaining V6 word at 0x252e70 was a
specific encoding assumed for the previously documented instruction
ADD r1,r4,#0x2c0. A32 has multiple rotated-immediate encodings for
this value, including 0xe2841e2c and 0xe2841d0b. The precise actual
word is not present in the captured checkpoint windows, and the
first V6 failure did not identify which anchor failed. Thus the
likely encoding issue is not yet a confirmed runtime diagnosis.

V6r1 retains the exact twelve captured word checks and the unchanged
factory ELF SHA-256 pin. It verifies the catalogue instruction's
unconditional ADD-immediate opcode, source/destination registers,
no flags update and exact offset 0x2c0, rather than requiring an
assumed encoding. It also reports the fixed failing address for
instruction and callsite checks. Successful reports include the
actual catalogue word. No checks for the selected import calls or
navigation/write permissions were removed. Two new synthetic test
methods cover equivalent and invalid encodings and address-specific
anchor refusals. All eight push/PR workflows passed at
345de304d69fd08d9a48a85e4bc894aaea0308e9.
The eight-file V6r1 bundle was prepared and hash-verified in
Maintenance Bridge, plan 406e3b11130345b188d62fec773a291e.
It has not executed; separately authorize the exact plan.
NEXT: obtain the actual word and relocation-qualified imports,
or the precise failed site. No robot commands, native map or HA
configuration writes, firmware execution, or changed interlocks.


### 2026-12-10 — V6r1 complete; separate checkpoint and catalogue writers qualified

The specifically approved plan 406e3b11130345b188d62fec773a291e
completed with returncode 0, no truncation and empty stderr.
The stock binary SHA and unchanged SquashFS inventory were reverified.
All twelve checkpoint words matched. The actual catalogue ADD at
0x252e70 is 0xe2841d0b, not the originally assumed 0xe2841e2c;
both encode ADD r1,r4,#0x2c0. This explains the original V6 refusal.

The ELF dynamic relocation table contained 727 named undefined jump
slots. All ten selected checkpoint callsites resolved, including:
- 0x4e7c38 -> CFileOutputStream constructor;
  0x4e7c94 -> CFileOutputStream::open(string const&,bool);
  0x4e7cb4 -> CStream::WriteObject(CSerializable const*);
  0x4e7cbc -> CFileOutputStream::close();
  0x4e7cdc -> CFileOutputStream destructor;
  0x4e7ce4 -> COccupancyGridMap2D destructor.
- Both finished/unfinished literal append calls resolve to
  basic_string::_M_append, and both field assignment calls to
  basic_string::swap, corroborating the V5 field binding.
- The distinct catalogue writer at 0x252e18 uses the identical
  stream constructor, open, WriteObject and close imports,
  with the independently verified catalogue object at +0x2c0.

The bounded SLAM writer window contained 22 direct BL sites,
17 resolved imports and five local sites (two distinct local
targets: 0x6a9ab0 and 0x30e940). The catalogue window contained
nine direct BL sites, five imports and four local sites. No direct
BL from the examined SLAM writer to the catalogue entry was
observed. These are separate static persistence paths, not proof
of absence of indirect effects or concurrent writers, actual
checkpoint lifecycle, successful live persistence or atomicity.

Decision: stop repeating broad firmware scans and use the acquired
evidence to qualify a non-writing experiment on already stored
snapshots. The existing strict live/checkpoint gate remains
unchanged. In particular a hypothetical name-only catalogue delta
is NOT permission to install or navigate on a divergent checkpoint.

Added native_rename_checkpoint_shadow.py. It reads only the two
owner-pinned floor references and newest already saved double-read
ZIP, verifies archive integrity, complete recognized member sets,
distinct reference grids, exact catalogue and byte-exact non-pose
scheme match, full grid grammar and comparable metric frames.
It constructs hypothetical name-only changes in RAM, using the
unchanged original guard on the coherent reference. It checks all
observed non-catalogue bytes, exact in-memory restoration, independent
room/area correspondence and the unchanged strict snapshot guard.
A mismatching finished grid must still be refused by that guard.
Opaque resume data is preserved, not certified. No candidate bytes
or private identifiers are exported, no current live state is claimed,
and all device-write/navigation flags stay false.

Five new synthetic tests using the actual pinned MRPT decoder and
all eight CI workflows passed at
267325ec3f0913c07781e200ddd84a05bc286e00
(push diagnostics 48552459967). The tests include a coherent
and divergent checkpoint, malformed/partial inventories, altered
static scheme, independent reference pins and newest snapshot
selection. An initial plan preparation was refused for an overly
long description; the shorter description did not alter execution
scope or code. The exact nine-file bundle was SHA-verified and
prepared in Maintenance Bridge: plan
fd94d6b5aca944899338461d657eb224. It has NOT executed. Specific
approval is required. No Supervisor API access, SSH to robot,
MQTT, map/HA configuration writes or firmware execution.

NEXT: obtain the real stored-snapshot shadow result. If it passes,
retain the strict guard and separately design writer isolation and
fresh-state/rollback evidence; if it fails, diagnose the actual
precondition rather than selecting a favorable older capture.


### 2026-12-10 — stored-snapshot shadow rename completed; normal-mode service diagnostic prepared

The specifically approved Shadow plan fd94d6b5aca944899338461d657eb224
completed with returncode 0, no truncation and empty stderr.
Both independently pinned floor references and the newest stored
double-read ZIP were verified, with all source archives unchanged.
The unique archival candidate was ground floor, with three room
records. All six hypothetical name-only trials (both mirror
policies for each room) passed on the coherent reference and
preserved the observed non-catalogue bytes, room/area binding
and exact in-memory original restoration. Three exact-name
cleaning-plan mirror updates were counted across the trials.

The observed stored scheme differed from finished by 9965 cells
and unfinished by 17500 cells. All six strict observed-snapshot
trials were correctly refused; zero passed. This is diagnostic
evidence of isolated catalogue byte transformation, NOT a
qualified live edit. No candidate bytes exported, no SSH to
robot, no MQTT, no map or HA configuration writes. No change
to the existing strict guard, restore or navigation permissions.
Resume semantics, atomicity, live freshness, physical floor,
writer isolation and persistence remain unverified.

The next milestone is a fresh normal-mode stability observation
that recognizes the complete unfinished pair without altering
the existing strict service/restore preflight. The historical
same-content boot/replay test does not qualify changed catalogue
bytes or the present seven-member inventory.

Added observe_checkpoint_services.py. It uses only the existing
SHA-reviewed owner capture/control modules and the separately
pinned public native_capture.py read-only SSH transport. A fixed
bounded probe reads the recognized native file set (finished pair,
catalogue, unique scheme, marker, optionally complete unfinished
pair), stock manager fingerprint, autostart link and identities
of the six known service processes. Two samples under the existing
shared lock and fresh docked HA checks compare full file fingerprints,
boot and process identity (normal R/S scheduling transitions are
allowed). Private identifiers, process IDs, hashes and native bytes
are not exported. The report is observational, not a maintenance
mode check or proof of full writer isolation. No service changes,
reboot, movement, restoration, MQTT or device/HA configuration
writes.

All four synthetic test methods, including running the fixed shell
against a local synthetic filesystem/proc fixture, and all eight
CI workflows passed at faf18de8143a46c3037122099b5c5c95158d2e04
(push diagnostics 48557331089). The three-file bundle was hash
verified and prepared in Maintenance Bridge, plan
56e6ecfa48a24b52991e252e449684b1. It has NOT executed.
Separate specific approval is required for the two read-only SSH
samples and fresh HA docked state checks.
NEXT: examine actual service topology and stability, then define
a separately reviewed writer-isolation and exact fresh snapshot
recovery protocol. Do not stop services or deploy any name delta
based on the shadow result alone. All existing write/navigation
interlocks stay false.


### 2026-12-10 — live normal-mode service diagnostic completed; active ELF comparison prepared

Specifically approved plan 56e6ecfa48a24b52991e252e449684b1
completed with returncode 0, no truncation and empty stderr.
Two read-only samples separated by 10.25 seconds showed exactly one
instance of each known service: Monitor, RobotApp, AuxCtrl,
everest-server, upgrade and log-server. Normal topology and the
stock robotManager fingerprint matched in both. The boot identity,
process identities, inventory and fingerprints of all seven native
members were unchanged. Both samples included the complete
unfinished pair. No service changes, robot control commands, map or
HA configuration writes. Independent HA readback: docked, charging,
100% battery, no confirmed active floor, review=1, busy=0, pending=0.
This is stable normal-mode evidence, NOT writer isolation.

Before designing any maintenance transaction, resolve a significant
qualification gap: the earlier 5 December runtime inspection
reported a different everest-server build from the stock image.
All V3-V6 checkpoint routine findings concern the pinned stock ELF,
not necessarily the executable currently running on the robot.
Do not assume that stock addresses or persistence behavior transfer
to another build.

Added observe_active_everest.py as a separate read-only diagnostic.
It independently verifies the stock SquashFS binary SHA-256, uses
the established owner SSH transport, fresh docked HA guards and
shared floor lock, and obtains two bounded copies of the actual
executable file of the unique running everest-server process.
It checks boot and process identity around each read, and requires
the samples to agree before comparison. The script reads only the
executable file linked by /proc/PID/exe, not process memory,
environment, command line, credentials, other binaries or maps.
Because sha256sum was unavailable in the previous device inspection,
the binary comparison is performed in HA RAM. No binary file is
persisted or exported. Output contains only aggregate identity,
executable PT_LOAD byte-equivalence at matching addresses, and
the number of five stock instruction windows that match. Even an
exact executable match is not proof of runtime writer semantics,
loaded library identity, writer isolation or safe installation.

Four synthetic tests and all eight CI workflows passed at
45676d95df1697b55ee2b681c8915bae40c7b77d
(push diagnostic 48559366743). The nine-file bundle was SHA-verified
and prepared in Maintenance Bridge, plan
f57cdb879220488eaec22e328855be39. It has NOT executed.
Separate specific approval is required for the two bounded SSH reads
and fresh HA docked state checks. No change to restore, navigation
or native write interlocks.

NEXT: obtain the active executable comparison. If it differs,
qualify runtime-specific static evidence without reusing stock
addresses as authoritative. If it matches, still require separate
writer isolation, fresh exact checkpoint qualification, and recovery
evidence before any proposed native edit.


### 2026-12-10 — active ELF differs from stock; runtime-specific evidence plan prepared

Specifically approved plan f57cdb879220488eaec22e328855be39
completed with returncode 0, empty stderr and no truncation.
The pinned stock SquashFS member and unchanged image inventory
were verified again. Two bounded read-only samples of the active
everest-server executable separated by 13.8 seconds had the same
boot/process identity and identical binary bytes. Both fresh
docked checks passed. The active ELF is recognized ARM32, but
is NOT byte-identical to stock, its executable PT_LOAD segments
are NOT byte-identical at matching addresses, and zero of five
previously researched stock instruction windows match.

Thus stock V3-V6r1 evidence cannot be assigned to the actual
running binary by virtual address. The reason for the different
build/file is not established by this comparison. The stored-map
Shadow experiment remains valid as an offline data-format result,
not an operational qualification. No binary was exported and no
robot control, map/configuration writes or service changes occurred.

Added observe_runtime_checkpoint_calls.py and an optional bounded
local inspector callback to the existing active-ELF observation.
The default comparison is unchanged. Only two matching active ELF
samples with recognized ARM32 are eligible for the new inspector.
It locates fixed known checkpoint and catalogue literals and
six known diagnostic messages, and discovers A32 literal-reference
candidates independently of stock virtual addresses. It resolves
the actual ELF dynamic jump-slot relocations and classic PLT stubs
for allowlisted MRPT/string imports, and reports bounded nearby
direct-call candidates and open/write/close triples. These are
heuristic static candidates, NOT qualified function boundaries,
runtime reachability, path binding or writer isolation. Thumb and
indirect paths remain unqualified. The active executable is analyzed
in HA RAM; raw executable bytes, actual private identifiers and
hashes are not exported. The bounded report contains fixed labels,
static virtual addresses and counts only.

Five new synthetic tests and all eight CI workflows passed at
139bb07101fa003a2d8888aff5ba45409bf48efa
(push diagnostic 48563349148). The eleven-file bundle was
SHA-verified and prepared in Maintenance Bridge, plan
bd9cc4c05cd047aeafe75b58ac0ae1c9. It has NOT executed.
Separate specific approval is required for the two read-only
SSH reads and fresh HA docked state checks. No process memory,
secrets, native maps, service changes, reboot or binary export.
All existing navigation/write/restore interlocks remain false.

NEXT: obtain the runtime-specific semantic references and actual
import candidates. Prioritize a small number of matching diagnostic
call paths and storage targets rather than transferring stock
function addresses or repeating stock scans.


### 2026-12-10 — runtime checkpoint discovery completed; focused binding audit prepared

The specifically approved plan bd9cc4c05cd047aeafe75b58ac0ae1c9
completed with returncode 0, empty stderr and no truncation.
The two active executable samples had identical bytes, boot and
process identity (gap 12.81 seconds); both fresh docked guards
passed. The independently pinned stock image was unchanged.
As previously observed, the running ARM32 ELF differs from stock
and none of the five stock windows match at their original addresses.

All six known diagnostic strings were independently discovered with
one A32 reference candidate each. The actual dynamic relocations
and classic PLT stubs qualified all eight selected import roles.
The aligned-word scan identified 14 output-open candidates,
84 WriteObject candidates, 18 output-close candidates and eleven
bounded nearby open/write/close triples. These are static candidate
counts, not eleven proven writers or evidence of executed code.

The diagnostic contexts identify these candidate direct calls:
- finished load 0x29d6a0 -> 0x4f2a94;
- finished save 0x29d7cc -> 0x4f3184;
- unfinished load 0x29d9a4 -> 0x4f2b90;
- unfinished save 0x29d7ac -> 0x4f3280;
- scheme load 0x29d9c4 -> 0x4ede10;
- finished delete 0x29d78c -> 0x4edc2c.
These were discovered from the runtime diagnostic references,
not translated from assumed stock addresses. The nearby context
does not by itself establish the full dispatcher control flow.

The four wrapper entry candidates differ from their independently
qualified stock counterparts by exactly +0xb3d8. The runtime
stream triple 0x4f306c/0x4f308c/0x4f3094 has the same displacement
from the stock common writer stream calls, while the two runtime
grid filename references 0x4ef7b8 and 0x4ef8c8 differ from their
stock counterparts by +0xb3c0. This supports a focused local
structural hypothesis rather than uniform relocation of the whole
executable. The catalogue filename reference is 0x228f1c and the
candidate stream triple 0x22eee0/0x22ef00/0x22ef08; the latter
is not yet identified as the catalogue writer.

Added observe_runtime_checkpoint_binding.py with 64 explicit
anchors across six groups: diagnostic reference/direct call,
wrapper pointer/length/flag, common read/write edges, checkpoint
filename/path fields, grid writer imports/operands and candidate
catalogue path/object/imports. The hypothesized shifted instruction
words and semantic ADD operands must be checked against the
actual stable active ELF; each mismatch is reported separately.
All selected import callsites require actual relocation-backed
identity. A bounded unconditional direct BL inventory tests for
a direct edge from the common writer candidate to the catalogue
candidate. No assertion about indirect effects or full dataflow.
The report emits only counts, fixed labels and booleans. The
existing reader and all strict write/navigation guards are unchanged.

Five new synthetic tests and all eight CI workflows passed at
4b294ff30ef2c4c2db91cdb7526d9372b62c3006
(push diagnostic 48564935184). The eleven-file bundle was
SHA-verified and prepared in Maintenance Bridge, plan
e95c7827026749a49b686bb5a7d44470. It has NOT executed.
Separate specific approval is required for two read-only executable
reads and fresh docked HA checks. No process memory, secrets,
native maps, service changes, reboot or binary export.
NEXT: obtain the matched/failed anchor groups; distinguish
runtime-specific static storage evidence from actual writer
isolation, persistence and physical-floor confirmation. Keep
the successful Shadow result separate from live qualification.


### 2026-12-10 — Runtime V2 completed, focused V3 gap audit prepared

Specifically approved plan e95c7827026749a49b686bb5a7d44470
completed with returncode 0, empty stderr and no truncation.
Both docked guards passed; the two executable reads were identical
with the same boot/process identity (13.16-second sample gap).
The factory source was reverified and remained unchanged.

Runtime V2 matched 59/64 anchors:
- diagnostic references and direct dispatcher calls: 12/12;
- separate checkpoint wrapper fields and flags: 12/12;
- common reader/writer edges: 2/4 (both writer edges matched);
- checkpoint path literals and fields: 10/12;
- common grid writer stream calls and operands: 12/12;
- candidate catalogue writer: 11/12.

The five unmatched hypotheses are the two common-loader target
addresses, two constructor field-initialization instructions and
one catalogue append call. They are NOT reclassified as passed.
The bounded common-writer window contained 22 unconditional
direct BL sites, none directly targeting the hypothesized catalogue
writer entry. This does not exclude other paths or indirect writes.
The current running executable has strong static evidence of the
same general checkpoint writer architecture as stock; neither
full dataflow nor runtime persistence/writer isolation is established.

Extended observe_runtime_checkpoint_binding.py (Runtime V3) while
retaining all original 64 checks. New bounded diagnostics directly
decode both actual loader targets, compare their equality, inspect
allowlisted input-stream imports in the shared preceding interval
when qualified, decode unconditional immediate STR candidates
for fields +0x6c and +0x84 in the fixed constructor interval, and
identify the catalogue helper's actual relocation-backed import
role and nearby relevant calls. Unknown or absent imports are
explicitly reported. No raw executable bytes, private hashes,
process identifiers or arbitrary strings are exported.

All eight RuntimeCheckpointBindingTests passed in PR diagnostic
48588700562 at 6894aeab1a2728771627e6257201ce361fed6072.
Seven of eight CI workflows had passed at the observation point;
the push diagnostic was still running. The eleven-file V3 bundle
was SHA-verified and prepared: plan 92e49d6e9efd47c9a5cec4b1fcc0911c.
It has NOT executed. Specific approval is required for the two
read-only executable samples and docked HA checks. No service
changes, reboot, map writes, process-memory or secrets access,
or binary export. Existing guards remain unchanged.

NEXT: resolve the five specific static uncertainties using V3,
then reassess the separate writer isolation and fresh checkpoint
qualification milestones. No percentage of matching anchors is
an authorization or probability of safe installation.


### 2026-12-10 — Runtime V3 completed; transition to fresh checkpoint qualification

Specifically approved plan 92e49d6e9efd47c9a5cec4b1fcc0911c
completed with returncode 0, empty stderr and no truncation.
The two executable reads matched with stable boot/process identity
(18.05-second gap); both docked guards passed. The pinned factory
source remained unchanged. The original V2 result remains 59/64.

Focused V3 evidence explains four unmatched address hypotheses:
- Both loader callsites actually target 0x4f1f98, rather than
  hypothesized 0x4f1f88. The bounded preceding loader interval
  contains relocation-backed input constructor, open, ReadObject,
  close and destructor candidates. This is static import and
  direct-call evidence, not proof of executed order.
- The constructor has STR candidates at 0x4ef5dc and 0x4ef5e0,
  with base r4, sources r3/r2 and offsets 0x6c/0x84 respectively.
  The actual stores are eight bytes earlier than the V2
  initialization hypotheses. Together with the already matching
  path assignment and wrapper anchors, these corroborate distinct
  finished/unfinished fields in the active executable.
- The remaining catalogue path helper resolves to an imported
  function outside the allowlisted roles. The nearby swap is
  independently relocation-qualified. Do not assign append
  semantics to the unknown helper or claim that all anchors pass.

The common grid writer still has all 12 stream/operand anchors
matched, with 22 bounded unconditional BL sites and no direct BL
to the catalogue writer candidate. Both wrapper-to-writer edges
match. The original catalogue writer candidate remains 11/12.
No runtime writer isolation, full register dataflow, durability
or authorization follows. All eight V3 CI workflows are now
confirmed successful at 6894aeab1a2728771627e6257201ce361fed6072.

Decision: sufficient static evidence to end this round of
address-by-address comparison; do not treat the remaining
unidentified path helper as solved. Further static scans are
not a substitute for the live checkpoint and recovery gates.
Independent HA status: docked, charging, battery 100, active
floor unconfirmed, review=1, busy=0, pending=0; prior advisory
expired/unavailable. No changes were made to robot or HA.

Prepare a fresh exact archive association and checkpoint audit
using the existing reviewed observe_floor_identity_exact.py
unchanged, with no MQTT publication. The eight-file bundle
from c86fdaa48a56e5d803b8f6834d768b87fc28c0dd (plus the
separately pinned public MRPT module) was SHA-verified:
Maintenance Bridge plan 281806de076e4d7d8afff1aaa4d935c1.
It has NOT executed. Requires specific approval for read-only
SSH capture and fresh docked HA checks. No service changes,
reboot, movement, map/configuration writes, or archive mutation.

Decision after fresh capture:
- If the strict checkpoint condition still fails, report the
  actual failed conditions and cell delta. Do not remove the
  gate or replace live checkpoint files with historical bytes.
  A separately reviewed, normal stock map-lifecycle observation
  may be considered to obtain a coherent checkpoint.
- If the condition passes, this is only an eligible read-only
  baseline, not a confirmed physical floor or a writer-isolated
  transaction. Before any actual catalogue modification require
  a fresh bound intent, independently confirmed floor, exact
  original bytes, an explicitly reviewed isolation/recovery
  procedure and separate authorization. A divergent post-write
  snapshot must not trigger automatic blind replacement.
No old same-content replay is authorized as a modified-content
installer. All current write/navigation/restore gates remain false.


### 2026-12-10 — fresh checkpoint observation completed; hold until a meaningful lifecycle event

Specifically approved plan 281806de076e4d7d8afff1aaa4d935c1
completed with returncode 0, no truncation, and two fresh docked
HA guards. Two independent SSH reads agreed; both owner-pinned
archives were reverified and remained unchanged. The unique
archival association remains ground floor: exact native catalogue,
map ID, static scheme grid and all non-pose serialized sections
match. The two pose sections differ from the archive. The complete
unfinished pair remains present.

The only failed reference condition is scheme_matches_finished_grid.
The scheme/finished comparison again counts 9965 unequal cells
(1.55703125% of 640000 cells). This is the same COUNT as the earlier
observations, NOT evidence that the actual changed cell positions,
finished-grid bytes or all seven live members are unchanged across
those separate observations. Physical floor is not confirmed.
The successful diagnostic return code is not a successful write
or navigation preflight. All control/restore/write flags remain
false. No MQTT, robot-control commands, map or HA configuration
writes occurred.

Decision: do not schedule or repeat identical captures in idle state
merely to obtain a different result. Do not delete the unfinished
pair, copy old checkpoint files, reset the map, reboot or weaken
the existing strict guard to manufacture equality. Static firmware
evidence supports distinct storage paths but does not establish
scheme/finished equality as a vendor invariant. The equality
condition remains our conservative qualification requirement.

The next useful observation is after a genuine normal map-lifecycle
event. An owner may, if they independently verify the physical
floor and normal operating conditions, use the original supported
whole-floor cleaning function in the ordinary way and allow a
natural completion and return to dock. This is a proposed
diagnostic opportunity, NOT a robot-control authorization or a
guaranteed repair. Do not initiate custom room/zone movement or
floor restoration on the present evidence. No cleaning was
started by this approved read-only job.

After a naturally completed stock cycle (not a short interrupted
run), prepare one fresh approved read-only qualification with
the existing exact observer; compare candidate, catalogue/static
scheme, complete pairs and strict failed conditions to this
baseline. Record failure if the observer cannot qualify the
changed scheme. A change in count alone is not cross-capture
byte-equivalence or causality. If the checkpoint still fails,
do not automatically repeat cleaning or force a save. Continue
with a separately reviewed isolation/recovery design, or keep
native edits in preview-only mode. If it passes, require fresh
physical-floor confirmation, bound rename intent, exact original
backup, independently qualified isolation and recovery protocol
and specific approval before a native write. The successful Shadow
experiment remains separate from live qualification.


### 2026-12-11 — completed normal cleaning and revised floor-transfer model

Owner moved the stationary robot upstairs, but the normal bridge refresh
still refused to identify a qualified active map. The approved offline
stored-scheme audit 66a4e0f13d0b4a8787b02fd5853ac58c completed with code 0.
The new capture at 08:06:54 CET associated uniquely with the ground-floor
archive, including the reconstructed static scheme and catalogue, not
the upper floor. Both reference archives remained available. No floor
switch was executed: the installed transaction validator requires a
recognized coherent source with the original five-member inventory.
The complete unfinished pair falls outside that inventory.

The owner then returned the robot to the ground floor and explicitly
authorized normal whole-floor vacuum cleaning (Standard, no mop).
HA confirmed start around 09:45 CET. At 10:35 the history count had
advanced from 11 to 12, 50 minutes, 47.69 square meters, 54% battery,
docked. The charging field lagged the charging status code; subsequent
HA readback confirmed charging on (57%). The owner noted that the
bathroom might have been missed; do not infer exhaustive physical
coverage. No room/zone coordinates or native map changes were sent.

A single post-cleaning bridge refresh completed, still requiring review.
Specifically approved offline timeline plan
bc3bc2b327c34ea3934220894a6042dc completed with returncode 0, no
truncation and empty stderr. All eight stored captures parsed.
The two latest captures both associate their scheme grid and
catalogue with the ground-floor archive, and both include complete
finished and unfinished pairs. All comparisons use 640000 cells.

| CET | scheme vs finished | scheme vs unfinished | finished vs unfinished |
| --- | ---: | ---: | ---: |
| 08:06:54 (before) | 9965 | 17535 | 21975 |
| 10:37:23 (after) | 10486 | 17535 | 21772 |

The difference count between scheme and finished increased by 521;
scheme vs unfinished count stayed equal. The finished vs unfinished
count decreased by 203. These are counts relative to each other,
NOT direct cell-by-cell deltas across the two times. Equal counts
do not establish identical values or unchanged opaque files.
The ordinary completed cycle did not establish the strict scheme/
finished equality requirement. It provides additional observational
evidence that a saved scheme and a working checkpoint may follow
different update lifecycles; equality is our conservative condition,
not a demonstrated vendor invariant. Do not prescribe repeated
cleaning, reset, forced save, or deletion of unfinished files.
No new physical-floor or navigation authorization is inferred.

Decision: separate preservation of a divergent but recognized
source from qualification of an archived coherent transfer target.
Keep the existing production Floor Control and strict native rename
validators unchanged. Do NOT boot a divergent source as an automatically
qualified rollback, or weaken its navigation gate.

Added native_floor_transfer_shadow.py, a pure in-memory state model.
It verifies the newest stored double-read evidence, independent
owner-pinned references, exact catalogue and non-pose scheme
association, recognized complete file inventory, full grid
qualification and room/area binding. The opposite archived floor
must pass strict coherent five-member qualification. The proposed
model preserves all original bytes in an immutable-in-memory
backup, stages only target members, quarantines displaced source
members (including both unfinished files), leaves the marker untouched,
and publishes the target catalogue last. Enumerates exact intermediate
states and refuses any mismatched state/backup rather than blind
rollback. This is NOT a physical filesystem, power-loss, isolation,
live installation or post-boot test. All write/restore/navigation
permissions remain false.

Four new synthetic regression methods and all eight CI workflows
passed at c08d4496894fa42e44fe5b230c077cabf5eed191
(push diagnostic 48756854894). Ten exact source files SHA-verified
and prepared in Maintenance Bridge, plan
bcd642703a334989bb28dd48c416ec01. It has NOT executed.
Specific approval is required for the offline private archive model.
No SSH, robot control, HA API, archive/map/config writes or live install.
Next: obtain the real model result; if qualified, test a real local
filesystem staged transaction with durable recovery and injected
interruptions before considering any separately approved device
operation. If the real source fails qualification, diagnose rather
than select an earlier favorable capture or waive the strict target.


### 2026-12-11 — real archived shadow PASS; isolated filesystem trial prepared

Owner-approved plan bcd642703a334989bb28dd48c416ec01 completed
with returncode 0, no truncation and empty stderr. The newest stored
post-cleaning source associated uniquely with parter; strict coherent
pietro target qualified against the second owner-pinned reference.
All seven source members and all five target members preserved in
the abstract model. Difference counts were 10486 finished and 17535
unfinished relative to the scheme. Eight exact interruption prefixes
verified across seven abstract steps; all 96 intentionally altered
states/backup trials refused. Both references and original evidence
remained unchanged. No raw bytes exported, no SSH or device operations,
no authorization to boot the divergent source.

Added native_floor_transfer_fs_trial.py. It reuses the same pinned
source qualification, but tests actual same-filesystem renames in
new private temporary directories with durable initial manifest,
backup and staged target, file/directory fsync, old files quarantined
before each replacement, and target catalogue published last.
The marker is never moved. Each rename is now its own state, not the
combined abstract copy/replace operation. Child processes deliberately
exit via os._exit at operation boundaries; new processes reconstruct
the exact prefix from disk before resuming. No arbitrary path or
command is accepted by the trial CLI. The seven deliberate invalid
states include backup, staged and live byte alteration, invalid
manifest, extra path, symlink and hardlink. Synthetic tests also
check a corrupted partial state and reject path traversal.
This is process-restart evidence only; not a power-loss simulation,
device filesystem test, writer-isolation proof or deployed recovery
implementation. It never writes original archives or device files.

Four new synthetic filesystem test methods passed. All eight CI
workflows passed at a97eee617e2f3ef8eaeb5a4bac5b7ebe554b2305
(diagnostic push 48760534935). For the seven-member source and
five-member target fixture, ten atomic renames, eleven exact
interruption boundaries, twenty-two child runs and seven deliberate
invalid filesystem states tested. Eleven exact code files SHA-verified
and staged in Maintenance Bridge plan b2b8985d807843e490f85944baf43538,
not executed. Next: separately approved trial of the newest real
post-cleaning archive and both pinned references using private local
scratch only. Source archives remain read-only; temporary working
copies are created and removed in HA's terminal environment.
No live robot install, map mutation, reboot, movement or HA API.


### 2026-12-11 — real archived filesystem trial PASS; device prerequisites prepared

Owner-approved plan b2b8985d807843e490f85944baf43538 completed
with returncode 0, empty stderr and no truncation. Actual private
temporary filesystem test with newest stored post-cleaning source
and both independent owner-pinned reference archives: source 7
members, coherent opposite target 5 members, 10486/17535 differing
cells relative to scheme. Ten local renames, eleven recovered
interruption boundaries, twenty-two child process runs and seven
invalid filesystem states correctly refused. Original source backup
and target bytes matched exactly, old members quarantined, marker
untouched, catalogue last, file and directory fsync. Both original
reference archives and stored capture remained unchanged.
The private temporary copies were removed. No SSH, robot motion,
service changes, map writes, HA configuration changes or private
byte export. This does not demonstrate power-loss durability,
device filesystem rename behavior, or live writer isolation.

HA at 11:10 CET confirmed docked, charging on, 75%, report age
4 seconds, pending/busy=0 and review=1. No need for another
cleaning cycle.

Added native_floor_transfer_device_preflight.py, a read-only
preflight for the eventual real transfer. Uses SHA-pinned existing
local capture and Floor Control modules, two fresh docked guards,
shared floor lock, dual-pass fresh native bytes, verified complete
inventory and both independently pinned archives. Strict target
qualification remains mandatory. Queries only device tool presence,
same filesystem device IDs, /mnt/UDISK mount options, free space,
known robotManager content and normal autostart link. The reserve
policy is source plus target bytes plus 16 MiB. No writes or
service operations. A pass would establish prerequisites only,
not isolation or authorization to switch. A missing command or
unrecognized output fails safely.

Four new parser/inventory tests and all eight CI workflows passed
at 018668d71263ebebbce56c078df2bd10600887bb (diagnostic push
48761765162). Eleven pinned code files prepared in Maintenance
Bridge plan f063da95ca5e421e90c1ab898145fa03; not executed.
The next step requires explicit approval for this specific
read-only SSH and HA status verification. Actual transfer needs
a separately reviewed and approved durable device journal,
verified backup and writer isolation, then byte-level post-boot
validation and physical floor confirmation. Do not execute a
transfer on the currently wrong physical floor or bypass the
production navigation guard.


### 2026-12-11 — device preflight v1 refused; v2 diagnostic prepared

Owner-approved plan f063da95ca5e421e90c1ab898145fa03 returned code
2, ValueError, no stderr or truncation. No reported robot writes,
motion, reboot, service change or HA configuration writes. The
first implementation did not record the failed stage; the actual
cause is unknown. Do not claim insufficient space, failed SSH or
a map qualification failure on this evidence alone. At 11:18 CET
HA reported docked, charging on, 79%, pending/busy=0 and review=1.

V2 retains all substantive prerequisites and adds named stages,
fixed privacy-safe refusal codes, explicit unavailable stat/df
results, and bounded support for BusyBox df -k and wrapped output.
Unavailable measurements never count as readiness. Manifest
member verification uses the already reviewed size and SHA fields
instead of requiring exactly two metadata keys. Both independently
pinned references, strict target qualification, fresh guards and
inventory checks remain required. Six preflight test methods and
all eight CI workflows passed at
9694f3cdc5d668b8afea09d9961d06ec76fa80c4
(diagnostic push 48762726852).
Prepared eleven pinned code files, plan
4c798358e24f4412a7b472f0506d90bb, EXECUTE:72b41e22d75d797e.
Not executed; requires specific owner approval. Same read-only
scope. No device transfer or automatic retry.


### 2026-12-11 — device preflight V2: storage sufficient; tool compatibility unresolved

Approved plan 4c798358e24f4412a7b472f0506d90bb completed with
returncode 0. Both fresh docked guards and the dual read passed.
Source associated with parter (7 members); strict opposite archived
target pietro qualified (5 members). Differences relative to scheme
10486 finished, 17535 unfinished. Both owner-pinned archives unchanged.
Reported ext4, one exact mount record, read-write mount, 67.0 MiB
free versus conservative 21.9 MiB required. Reviewed robotManager
digest and normal autostart matched; boot remained stable.
However stat device IDs were unavailable, required-tool presence
failed and direct sha256sum was missing. The overall prerequisites
gate remained false. A false same-filesystem observation here means
not established, NOT proof of different filesystems. No writes or
service changes. Writer isolation remains unverified.

Added focused observe_floor_storage_compat.py. Avoid repeat native
map captures. Verify reviewed local modules, shared floor lock and
fresh docked guards before/after fixed read-only SSH query. Report
exact direct command availability and separately listed BusyBox
applets, without treating either as option compatibility. Parse
/proc/self/mountinfo to test a unique full ext4 mount and absence of
nested or stacked mounts under the transaction root; require
non-symlink existing directories. Missing mountinfo stays unknown.
Byte-level readback hashing remains on HA if remote SHA is absent.
No new writes, temporary files on robot, mount changes, movement
or isolation operation. Five synthetic parser tests are included
in the passing push diagnostic workflow 48763637642 at 62dc1f2ca43c193b739d506c786e5bb3956d4a26.
All eight push/PR workflows passed.
Prepared specific read-only plan 85e36d33e8914312908c9f9baccd3a52,
EXECUTE:08478902fc0392c6, two pinned files. Not executed. Further
live work requires the owner's exact approval; no transfer is
authorized by a successful storage observation.


### 2026-12-11 — storage compatibility PASS; bounded synthetic device trial prepared

Approved plan 85e36d33e8914312908c9f9baccd3a52 completed
with returncode 0, no truncation and empty stderr. Both fresh docked
guards passed; no map recapture. Mountinfo establishes one common
full ext4 read-write mount, no nested mounts under the transaction
root. All eight core command names are available directly.
Only stat and sha256sum were absent in the queried command inventory;
neither was listed as a BusyBox applet. HA-side exact byte readback
can replace remote SHA calculation. Command option compatibility
and device rename behavior remain unverified. No writes or robot
actions. HA at 11:29 CET: docked, charging on, 86%, busy/pending=0.

Added trial_floor_storage_synthetic.py, an explicitly bounded test
of real device storage operations, using only small synthetic files
in a newly created private randomly named scratch directory directly
under /mnt/UDISK. Never touches live log/, config/, map contents,
service state or autostart. Rechecks reviewed modules, takes existing
exclusive floor lock and fresh docked guards, verifies mount layout
and tool presence before scratch creation. Uses fixed synthetic
tar stdin input, cp -p, chmod, five mv operations in three phases,
sync, and four separate SSH tar readbacks compared byte-for-byte
in HA. Publishes the synthetic catalogue last and retains original
synthetic backup. Successful cleanup removes only exact scratch
members and empty directories, no recursive deletion. On failure
after possible creation, reports the scratch identifier for separate
review, never blindly retries or removes unverified files.
Four synthetic regression methods, including real local shell
operations in a disposable fixture, passed in diagnostic push
48764594088 at 8e090b7c3c0bdd834d491edda589078c8f14f1e9. Both push workflows passed.
All six PR workflows also passed.
Three exact pinned scripts staged in plan
8ae03b7c58904736b8a2204d87b81b0e, EXECUTE:942bb58b19248510.
Not executed; requires specific approval because it creates,
moves and deletes temporary synthetic files on the robot.
No real map writes, service changes, isolation, restart, motion
or restore. A successful result is command compatibility evidence,
not power-loss durability or actual map transaction qualification.
Next after this trial: review a durable live transaction journal
and controlled writer-isolation test, with separate approval and
physical floor checks. Do not start a new round of map recaptures.


### 2026-12-11 — device scratch PASS; durable private transfer journal

Approved synthetic device trial 8ae03b7c58904736b8a2204d87b81b0e
completed with returncode 0, no truncation and empty stderr.
Two fresh docked guards, four independent byte-exact readbacks,
three transfer phases with five actual device scratch renames,
tar binary input/readback, cp -p and mv -f, sync, original backup
preservation, catalogue last and removal of the temporary
directory all passed. No actual map writes, service changes,
reboot, movement or HA configuration writes. This validates
the tested BusyBox operations on the real device ext4 mount,
not power-loss durability or actual live-map writer isolation.
HA shortly afterward reported docked, charging on, 90%,
busy/pending=0, review=1. Do not repeat this compatibility test.

Added native_floor_transfer_journal.py: durable private HA
journal primitives, using the existing exclusive Floor Control
lock and previously tested strict target/source qualification.
Both independently pinned reference archives are required.
Store the original complete ZIP, exact target ZIP and canonical
immutable manifest with source/target digests and transfer moves.
File and directory fsync, exact byte verification and atomic
no-overwrite publication of the distinct pending pointer.
The prepare operation does not arm pending. The arm operation
alone never authorizes device operations. Legacy recovery must
refuse the distinct journal format. Pending is deliberately not
automatically cleared. Reopening checks both owner pins and the
immutable plan digest, then exact byte-state prefix classification
against all live, staged and old members; partial or unknown
states cannot be inferred from a phase counter. No authority
to boot the divergent original source, no navigation or restore
authorization, no transport in this module.
Five journal regression tests passed (including all eleven
exact rename boundaries, modified backup/pins/plan, occupied
lock, existing pending and corrupted partial state).
All eight CI workflows passed at fa6d5cebebb8d3c2a05d90f89a2bae64c16df14a
(diagnostic push 48765706103).

Decision: stop separate synthetic storage/preflight and reboot
rehearsal loops. Integrate the journal with a bounded live
transaction runner, using the previously reviewed isolation
primitive with explicit new boot and absent writer processes,
and fresh byte-exact source verification after isolation, before
any map write. A complete independently checked target and
post-boot validation are required before clearing a pending
gate. If source bytes change during isolation or an unknown
partial state is observed, retain all evidence and fail closed.
Recovery from interruption must use the exact journal and be
separately approved, never boot mixed or divergent rollback
state automatically. Ensure any combined operation fits the
bridge deadline or has a documented recovery path.
The robot is still physically on the ground floor; no loading
the upstairs target until the owner confirms the actual target
floor and a specific operation is approved. Journal module
is code in the draft branch, not deployed to HA. No pending
live execution plan has been created at this stage.


### 2026-12-11 — isolated transfer executor integrated with durable journal

Added native_floor_transfer_executor.py, an internal bounded executor
for an already isolated device. The owner-approved caller must first
hold the existing exclusive floor lock, establish the target physical
floor, arm the exact private journal, and verify a separately established
isolated new boot. The library itself provides no CLI, service control,
reboot, movement, pending clearance, or navigation authorization.

Every generated remote operation binds to the known device MAC, expected
boot ID, absent robotManager autostart links, absent known writer processes
and unique complete ext4 RW mount without nested mounts. Transfer paths
derive solely from the immutable journal's validated native inventory.
The marker and unrelated ordinary logs remain untouched. Unknown map-like
members, unexpected scratch paths and nonregular tar members are refused.
An absent stage is created only after the isolated live bytes exactly
match the preserved source. Stage the complete target with fixed 0644
permissions before renaming any native member. Require independent
readback, exact staged/live/old prefix, unchanged durable plan and
archive bytes. Each subsequent operation is a single guarded rename
with sync and independent complete readback. The target catalogue
remains last. Bound the number of moves and deadline per invocation.
No blind cleanup or retry of a partial stage. On transport loss,
the next specifically approved invocation can re-open the same
verified pending journal and classify the observed exact prefix.
Unknown prefix fails closed. Completed transfer leaves pending intact
and does not authorize boot.

Six integration test methods passed. Actual fixed shell transfer
scripts executed in disposable local fixtures with only the real
device identity/isolation guard replaced by a local directory guard;
global sync was skipped in shared CI. Tested complete transfer across
separate lock contexts, lost response after a successful rename,
wrong physical target label and plan digest, corrupted partial state,
unknown native member/malformed tar and absence of service/boot
operations. Verified original backup, quarantined source, exact
target and unrelated log preservation. All eight push/PR workflows
passed at 99d02139a796bbcc2ebd4568cf08796727d7cf7d, including diagnostic push 48767005422.
These are local executor tests, not device map writes, isolation,
power-loss durability or actual post-boot proof.

Next: connect fresh off-dock preparation and separately authorized
service-isolation lifecycle to this executor; verify target and
post-boot device state before any pending clearance. Keep the
existing deployed Floor Control unchanged. Robot last observed
docked and charging on the ground floor; do not load upper floor
there. No new Maintenance Bridge execution plan prepared in this
iteration.


### 2026-12-11 — integrated lifecycle and first supervised upper-floor release prepared

Corrected the isolated executor's compound shell guards to explicitly
fail closed. Added native_floor_transfer_lifecycle.py integrating
fresh stationary HA reports, owner-pinned archive checks, capacity
checks, exact current backup, shared exclusive lock and durable
pending journal. Write-once origin, isolated-boot, boot-intent and
completion receipts bind to the immutable plan. The lifecycle uses
the reviewed stock robotManager digest, exact boot identity and
known writer process absence. Requires a new isolated boot before
any native file transfer; never trusts command return status alone.
Rechecks source, target, storage and journal. If the source changes
during isolation, unknown prefix occurs, post-boot readback differs
or time expires, retain pending and evidence, do not blindly retry,
boot mixed state or install the divergent original as a rollback.
Only exact full target bytes after a distinct normal boot, strict
production validator and fresh stationary target-floor HA reports
can clear pending. No automatic cleaning or physical/UI floor
confirmation inferred. Pending can remain active on interruption
and the device can be left in maintenance mode; a separately
approved continuation of the exact digest is required. No claim
of device power-loss durability or actual live isolation yet.

Eight lifecycle fault tests passed, with a fake device adapter and
real private local journal, in addition to prior fixed-shell
integration and real synthetic device storage tests. A static
release packages 15 SHA-checked source members, including the
independently pinned native_mrpt decoder. Payloads contain code only,
no private map data. The entry
run_upper_floor_transfer_release.py fixes the first operation to
physical pietro and uses the reviewed source commit
5e333596c871adc6483cf60f26f62298d87285cc. No network downloads at
execution. Two package verification/import tests passed. All eight
push/PR workflows passed for release commit 765616ea7177a16c699b14e2ed78398ef17fdb57
(diagnostic push 48769416827, PR 48769424052).

Prepared exact Maintenance Bridge plan
f991f7cc863c4d75bafecbba956dd6b4
digest 44a0756f25b3815d66fe6d0754de422c144db7ac2b8c6878063bd0ae9f114c50,
approval EXECUTE:44a0756f25b3815d. Three pinned source artifacts,
300-second bridge limit, 275-second lifecycle budget.
THIS IS A REAL native map-write and service/reboot operation,
not another diagnostic. Not executed. The robot's last HA report
was docked/charging, 100%, busy/pending=0; report was stale by
731 seconds at 12:04 CET. Owner must physically move the robot to
the upper floor, verify stationary idle away from stairs,
and explicitly approve this exact live operation including
backup, isolation, two restarts, transfer and readback. The code
also checks fresh HA state and battery >=50% before isolation.
Do not start cleaning or manually reboot during a pending
transaction. Existing deployed Floor Control remains unchanged;
normal map confirmation and first supervised cleaning remain
separate after actual successful target verification.


### 2026-12-11 — first supervised live switch interrupted at wait_new_boot

Owner explicitly confirmed the robot physically upstairs, stationary
away from stairs, and approved the exact live plan
f991f7cc863c4d75bafecbba956dd6b4. The first HA report had idle
with charging still on; subsequent forced update at 12:11 CET
confirmed idle, charging off, battery 100%, error 0. Only then was
the approved job started once. HA showed pending=1, followed by
temporary unavailability. Request d7b13c10333e4a7c9afce6174841117a
returned code 2, TimeoutError at wait_new_boot, retained pending
pointer with transaction identity and immutable plan digest.
This function occurs in both reboot phases: the sanitized report
alone does NOT establish which reboot timed out or whether transfer
had begun. No repeat restart was issued. At 12:17 CET HA again
reported idle, charging off, 96%, report age 12.9s, pending=1,
review=1. The existing read-only bridge diagnostic also confirmed
pending exists; historical last-switch record is NOT current proof.

Prepared separately approved exact pending recovery plan
1171e460411f4afeaa52cfe8a5b1ce54, EXECUTE:e79ba11aa303ba76.
Not executed. Reuse the unchanged SHA-pinned release and verify
the actual pending journal, source backup, both archive pins and
all durable boot receipts. Observe current service/boot state.
Only continue the same operation if already on a verified isolated
new boot or a qualified post-transfer restart/verification state.
No repeat of the original isolation reboot in this plan. Unexpected
normal-mode state is read-only diagnosed with fresh stationary guard
and exact source/target comparison; no mutation in that branch.
No new transaction, divergent rollback, cleaning or physical move.
Retain pending on every failure, and clear it only through the
previously reviewed exact post-boot verification. No private map
fingerprints or current transaction-specific archive data published.
Do not start cleaning or manually reboot before recovery is resolved.


### 2026-12-11 — exact target readback after restart; completion-only operation prepared

The previously approved conditional recovery plan was blocked by the
tool's safety check before execution. It was not retried. Owner ran
separate read-only journal and target checks in HA Terminal. Reported
source and target backup digest checks true; origin, isolated and
boot-intent receipts present, completed absent. Subsequent read-only
dual capture between two fresh idle guards reported TARGET EXACT true,
INVENTORY EXACT true, 5 members, AUTOSTART true. This establishes
owner-reported byte-exact upper-floor target readback, not a closed
transaction or navigation approval. HA still reported pending=1,
review=1, idle, charging off, 93%, no error. Do not repeat the map
transfer or restart.

Added finalize_verified_floor_transfer.py: an independent
completion-only operation for an already transferred target after
normal boot. It cannot call the lifecycle start/advance methods,
transfer, service changes, or reboot. Reopens the exact immutable
journal and both pinned archives, verifies origin/isolated/boot-intent
receipts, distinct current normal boot and autostart, two fresh
stationary guards around strict byte-exact target capture, unchanged
boot and archive pins, then calls the original checked completion
receipt primitive. Retains source and target evidence, does not
confirm the UI floor or authorize movement. On any failure keep
pending. Three completion-only tests and all eight CI workflows
passed at 1d79c59b12ad8ef9821bc71e0bffc0c29bc7a1e2. Prepared separate plan
6ec51223386042c59e890daae8e3d9a6, EXECUTE:734c671b13a8d8a8.
This plan makes no robot writes or service changes; only a verified
completion record and matching pending pointer may change in HA.
Not executed; specific approval required. The previously blocked
broader recovery is not part of this operation.


### 2026-12-11 — first supervised upper-floor switch completed and verified

Owner approved the independent completion-only plan
6ec51223386042c59e890daae8e3d9a6. Execution returned code 0,
no truncation and empty stderr. The exact immutable journal,
original backup, strict target, boot intent and distinct normal
boot all verified. Two fresh stationary guards bracketed exact
target capture; all five native members byte-identical. Original
source backup retained and the matching pending pointer cleared.
No further map writes, service changes, reboot or cleaning.
Independent HA readback and the existing diagnostic confirmed
pending=0. One ordinary Floor Control refresh completed at
12:44 CET with acknowledged request, recognized floor pietro,
busy=0, pending=0, review=1. Robot idle, charging off, battery
91%, fresh report age 4.4 seconds. The legacy historical
last-switch record remains historical; the new lifecycle's
completion receipt records this verified transfer.
First distinct-floor restore on this path is now demonstrated.
Visual confirmation of the correct floor and actual localization/
supervised navigation remain separate. Do not silently clear review
or start cleaning. No integration of this new transfer runner into
the production map-selection UI has yet been deployed. Retain the
original and target archives, completion receipts and quarantined
source. The timeout at wait_new_boot was resolved by verification,
not by assuming failure and repeating the write or restart.
