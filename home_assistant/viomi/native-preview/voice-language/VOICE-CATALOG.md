# Viomi voice pack catalog and owner-operated HA selector

Reference device: Viomi V8, stock 3.5.3_0017. This is a candidate for the existing household integration, not the public portable component.

## Current state, 2026-12-12

The reference household integration now has an owner-operated HA language selector with eleven options. This is separate from the public portable component. The archive audit, physical device readback and UI verification are different evidence classes.

| Code | Language | Qualification |
|---|---|---|
| pl | Polish | Exact Xiaomi ZIP: 81/81 internal MD5s and stock audio filenames verified. Owner confirmed Polish speech; actual curVoice=pl and EN → PL selector transition confirmed. |
| en | English | Factory audio present; PL → EN selector transition and actual curVoice=en confirmed. |
| zh | Mandarin Chinese | Factory audio present; selectable, hardware transition not yet tested. |
| zh_hk | Cantonese | Archive qualified (81/81, exact reference filenames); selectable, hardware transition not yet tested. |
| de | German | Archive qualified; selectable, hardware transition not yet tested. |
| es | Spanish | Archive qualified; selectable, hardware transition not yet tested. |
| it | Italian | Archive qualified; selectable, hardware transition not yet tested. |
| ko | Korean | Archive qualified; selectable, hardware transition not yet tested. |
| ru | Russian | Archive qualified; selectable, hardware transition not yet tested. |
| th | Thai | Archive qualified; selectable, hardware transition not yet tested. |
| fr | French | Archive qualified; selectable, hardware transition not yet tested. |
| pt | Portuguese | 80/80 internal checks passed, one filename missing relative to PL; excluded. |
| tr | Turkish | 80/80 internal checks passed, one filename missing relative to PL; excluded. |

Historical catalog: https://github.com/rytilahti/python-miio/issues/837#issuecomment-717948526. The source discusses Viomi SE/V19 and V13, not the V8 RPC schema. None of the historical archive checksums matched the current downloads. The audit below records the actual archive identities, not signatures or guaranteed compatibility on every device.

## Reference HA implementation

- [Read-only sensor V3](sensor.py) retains the installed coordinator's serial MIIO channel. It derives active language from actual curVoice and reports a genuine UTC sample timestamp, target, progress and operation when available. It never uses the requested language as readback.
- Normal polling is every 300 seconds. While the existing owner-operated language script is active, additional 30-second refreshes are allowed with a 25-second minimum attempt interval and a bounded operation age, only when docked and charging. No separate MIIO connection is created. The [synthetic regression tests](test_voice_language.py) are independent from hardware evidence.
- The owner-operated select is non-optimistic, guarded by fresh idle language telemetry, docking, battery/firmware and map transaction state. The operation must produce a new genuine sample with the requested language and idle status. No automatic retry.
- The existing [three-option YAML template](voice-language-select.yaml) is the original public reference source, not a byte-for-byte export of the installed eleven-option package. The expanded package uses the audited source checksums and locally retained vendor URLs. Its configuration check and script/template reload succeeded. The signed URLs are not published.
- The live selector is available on the existing dashboard, with read-only operation status. A candidate [native control for the volume-test panel](volume-panel-voice-control.js) is prepared; exact frontend integration and browser verification remain open. The existing card must remain usable until the new placement is verified.
- Hardware observation: PL → EN confirmation after about 247 seconds with V2; EN → PL confirmation after 8.895 seconds with V3. These are elapsed times to confirming telemetry, not guaranteed download/installation durations.

Do not expose private HA configuration, tokens, signed URLs or the owner's maps. This document records qualified results; it is not an installation script or a replacement for the existing integration.

## Archive qualification, 2026-12-12 (V2)

The approved read-only audit completed with returncode=0, no stderr and no truncation. Synthetic tests passed: 11 URL cases and 2 archive cases. All 11 current vendor archives downloaded successfully. The PL reference exactly matched the previously pinned archive SHA-256. Every existing MP3 passed its internal manifest MD5 (889/889); nine archives match the exact 81-filename PL reference set, while PT and TR each omit one file and contain no extra files. None of the current archive MD5 values matched the historical catalog. The initial V1 audit failed before any archive qualification due to a URL encoding TypeError; V2 supersedes that result.

| Code | Bytes | Archive MD5 | SHA-256 | Verified MP3 | Missing vs PL | Archive qualification |
|---|---:|---|---|---:|---:|---|
| pl | 4617487 | `7a15a99efff18d753b563d79f407ec7a` | `514acb108e9440b6782db7f810103a3a678d480b4e9e25dfe470beec24fd83da` | 81/81 | 0 | PASS |
| zh_hk | 3157897 | `558c94a8d33b0b5b61124650e1ab74c6` | `e7c632cd1f723d1770a015c03583445bb959bf8af0646f56c782acb2568f1101` | 81/81 | 0 | PASS |
| de | 1057175 | `35d2dd58cc20c255272cca2af8e89345` | `06ebdc0d37173bd87e9a09f91aff0d5ae47bcf03319d6a6d0d512dfeeeecac00` | 81/81 | 0 | PASS |
| es | 4244356 | `a8f61c50c4c01ad02626fddaead39436` | `69341823eb75460df10fe51d2f7b7320826bcf1741317dbdf984aeff0eda33ff` | 81/81 | 0 | PASS |
| it | 4856506 | `e9aef9dcb2c756e3e0e0dd30b6d26ef8` | `ce2aec0f61f01375c576ba0b89a18e9c7574fd4e95abf13beeb4f7f1eebfbc51` | 81/81 | 0 | PASS |
| ko | 886665 | `ef8446b6c596ed3b0ef2141a54ed4c3a` | `69b1c28e1364ffc1c6d04779667b32b8445fcce11b8b939ff9470118d99b4a17` | 81/81 | 0 | PASS |
| ru | 5282464 | `46bc27933ffea98d87a2a2f46dec18b8` | `6527e877c846ce1e72538db1b0c690b8605759a08b53df8374f235c14fee7d7e` | 81/81 | 0 | PASS |
| th | 5382544 | `278e51a619236e3e2d0c1b6de36f540a` | `361ec0b2e6ab56688a51a52eea84314a9f7552f8a6c82360870ca57f63df5a7e` | 81/81 | 0 | PASS |
| fr | 3963701 | `651db28b27375ab4268795d3daf03ea3` | `6d4b3db50f3f86ae7f97496e9687367e005f83e67618dc4e4c2eb447f5be272c` | 81/81 | 0 | PASS |
| pt | 4768727 | `5bb5586d4a33c77b46578f0a2e7ced0b` | `714387e0bb7cc1865f1f3b2ced4b7ea1ea6acfe764f5d81d0fff756e3d8013a9` | 80/80 | 1 | INCOMPLETE |
| tr | 3916347 | `73ee2168665bf425127411e18e09f9ab` | `e17618b0f8951182f7c7079f2f6a4f6847402aff28be579a601b6b074bfb18e9` | 80/80 | 1 | INCOMPLETE |

These are archive integrity and filename-compatibility results, not hardware playback tests or manufacturer signatures. PL has confirmed speech, and PL/EN transitions have confirmed device readback on the reference V8. The eight other complete downloads are available in the reference selector but remain candidates for hardware qualification. PT and TR remain excluded from a verified-compatible list until the missing filename and its significance are established; their internal manifests are intact. The audit did not identify which filename is missing or whether the omissions are identical. The audit itself did not activate any languages or change the selector. Subsequent reference HA deployment added the eight options, with PL/EN transitions confirmed separately; ZH and the newly added languages remain untested on hardware. No signed URLs or device credentials are included here.
