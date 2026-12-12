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
