# Viomi voice pack catalog and owner-operated HA selector

Reference device: Viomi V8, stock 3.5.3_0017. This is a candidate for the existing household integration, not the public portable component.

## Known languages

| Code | Language | Qualification |
|---|---|---|
| pl | Polish | Exact Xiaomi ZIP: 81/81 internal MD5s and stock audio filenames verified. Owner used normal HA action successfully; Polish speech and fresh curVoice=pl confirmed. |
| en | English | Factory audio observed. Valetudo treats as built-in. Selector local/local arguments need V8 hardware test. |
| zh | Mandarin Chinese | Factory audio observed. Valetudo treats as built-in. Selector local/local arguments need V8 hardware test. |
| zh_hk | Cantonese | Historical Xiaomi catalog for SE; not qualified for reference V8. |
| de | German | Historical catalog only. |
| es | Spanish | Historical catalog only. |
| it | Italian | Historical catalog only. |
| ko | Korean | Historical catalog only. |
| ru | Russian | Historical catalog only. |
| th | Thai | Historical catalog only. |
| fr | French | Historical catalog only. |
| pt | Portuguese | Historical catalog only. |
| tr | Turkish | Historical catalog only. |

Historical catalog: https://github.com/rytilahti/python-miio/issues/837#issuecomment-717948526. The source discusses Viomi SE/V19 and V13, not the V8 RPC schema. Do not copy old checksums into the selector; the old Polish archive MD5 did not match the currently downloaded package. For V8, confirmed PL MD5 is 7a15a99efff18d753b563d79f407ec7a. Before enabling another downloaded language, qualify the exact public vendor archive, paths, MP3 names, internal manifest and checksums, and test the resulting actual voice. Do not confuse language packages for Dreame, Roborock, Xiaomi 1C or Viomi SE with V8 packages. No audio files, signed URLs or device credentials are committed here.

## Candidate HA package

File: voice-language-select.yaml. Installed using normal HA packages, after owner approval and configuration validation. No action runs at startup. Existing V2 sensor remains the source of actual language; select is not optimistic.

Owner configures the public Polish archive URL once in local HA helper input_text.viomi_voice_pl_source (password mode is display masking only, not encrypted storage). Do not use a device token or a private credential in the helper. Initial options: Polish, English, Mandarin. Factory return parameters local/local are a hypothesis based on the SE catalog and Valetudo built-in treatment; not yet confirmed on this V8. Only the owner initiates selections from HA. Never invoke the selector from an agent as an alternate route to a blocked tool call.

Select: select.viomi_v8_local_voice_language. It requires the known vendor host and PL ZIP path, a genuine recent V2 sample, idle voice operation, docked/charging state, fresh Floor Control heartbeat, and no active map transaction. Before the device action the script refreshes vacuum status and checks firmware, battery and fresh reported time. Single mode prevents duplicate script runs. No action if language already matches. A single requested change must produce a new genuine V2 sample, the desired current language and idle state within eight minutes. Failure or timeout is not success and is not retried automatically. Five-minute polling can miss brief intermediate operation states.

This package does not change the robot, map or firmware when loaded. Never treat a staged package, YAML syntax or synthetic template render as a successful HA runtime installation.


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

These are archive integrity and filename-compatibility results, not hardware playback tests or manufacturer signatures. Only PL has confirmed installation and speech on the reference V8. The eight other complete downloads are candidates for further device qualification. PT and TR remain excluded from a verified-compatible list until the missing filename and its significance are established; their internal manifests are intact. The audit did not identify which filename is missing or whether the omissions are identical. No new languages were activated, no HA selector changed, and no restart was requested. EN/ZH factory options remain separately untested through the selector. No signed URLs or device credentials are included here.
