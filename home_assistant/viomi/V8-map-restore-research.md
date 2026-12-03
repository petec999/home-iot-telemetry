# Viomi V8 map restore research — 2026-12-02

Target: viomi.vacuum.v8 / 3.5.3_0017, stock firmware, one active floor. Goal: restore real navigation state, not just render an archive.

## Observations

- HA local integration reports legacy_single_map, has_map=on and remember_map=on. The cloud image entity recovered while the robot was cleaning (2026-12-02 12:18 local). This does not establish a map restore capability.
- The previous raw cloud export has a 640,000-byte raster and other sections. Its header ID is not proven to be a firmware map slot ID.
- Existing read-only map diagnostics returned no map_num/cur_mapid and get_map failed; do not infer that arbitrary set_map IDs are valid.
- [OpenHAB V8 command list](https://community.openhab.org/t/xiaomi-robot-vacuum-binding/31317/1960) mentions set_map, set_newmap, set_resetmap and set_uploadmap. Their presence does not establish import semantics on 0017.
- [Valetudo issue 1414](https://github.com/Hypfer/Valetudo/issues/1414) documents robot-initiated map upload, not download/import. Its map upload endpoint is not a restore endpoint.
- [Congatudo backup/restore](https://congatudo.cloud/misc/important-files-and-folders/) documents copying /mnt/UDISK/log on related hardware. This is evidence for an investigation target, not a confirmed V8 restore procedure.
- [Robotinfo V8](https://robotinfo.dev/detail_viomi.vacuum.v8_0.html) identifies the encrypted stock firmware 0017, MD5 9f866f4b8c1d3163e49b17c336adc909. The public listing has no direct binary link.
- [Viomi rooting issue 31](https://github.com/rumpeltux/viomi-rooting/issues/31) contains a 2026-10-04 success report for this firmware, but [Valetudo supported robots](https://valetudo.cloud/pages/general/supported-robots/) explicitly warns of unrecoverable V8 bricks. Do not execute rooting or flash procedures based on the anecdote.
- [Xiaomi help](https://www.mi.com/global/support/article/KA-07342/) mentions historical map restoration in the app; model-specific applicability is unverified. A [V8 user report](https://miuipolska.pl/forum/topic/46920-styj02ym-nowy-robot-mija-2019/page/14/) mentions the UI label on firmware 0017, not a verified restore mechanism. [Another V8 report](https://miuipolska.pl/forum/topic/53942-robot-ca%C5%82y-czas-wczytuje-star%C4%85-map%C4%99-styj02ym/) indicates that the same label might initiate deletion/reset. Do not press it as a test.

## Next decision gates

1. Inspect model-specific Mi Home plugin code or an existing authorized trace of map-management commands; do not trigger reset/new-map commands just to discover semantics.
2. Obtain an authentic firmware sample for offline analysis, or an already authorized read-only device shell. Confirm actual file paths and native SLAM format. No root/firmware changes are authorized by this research note.
3. Only after a complete native backup and a verified restore method, test restore while docked and with physical supervision; compare active floor geometry and localization before enabling room or zone commands. Never use PNG or the cloud header ID as an import payload.
4. Keep current HA floor archives read-only and separate from native map slots. Do not enable a floor-switch UI that implies restore works.

Status: no proven stock V8 native map import, no robot write commands executed in this investigation.

## Follow-up: app archives and temporary-map behavior

- VEVS public catalog lists V8 1001041.zip (version 84, build 9026946) and V7 1000369.zip (version 147, build 9106438): https://mi.vevs.me/mihome/public?cgi=pluglist . Catalog is metadata only.
- Independent historical translated bundles on AndroidFileHost: V8 https://androidfilehost.com/?fid=17248734326145723760 (2021-01-28, MD5 5a8157778a9d3437d5f7d84a90970029); V7 https://androidfilehost.com/?fid=17248734326145739818 (2021-02-20, MD5 f37e55408663165baec399a0df924ff0). Download pages confirmed; archive bytes not acquired. Do not install either package for research; inspect only offline.
- A 2020 openHAB thread quotes a V7 command list including add_map, map_plan, set_cardoper: https://community.openhab.org/t/xiaomi-robot-vacuum-binding/31317?page=84 . Not evidence of support or parameters for V8. The same thread reports no result when querying map_plan as a property on a V8. Do not send unknown mutating commands.
- Two independent user comments in https://www.robotworld.pl/xiaomi-mi-robot-vacuum-mop-pro-white/dyskusja (January and February 2022) describe disabling remember-map before upstairs cleaning, then returning the robot to the downstairs dock and reenabling remember-map. This is a practical fallback, not proof of two persistent maps or guaranteed preservation on this particular unit. The observation of zero ID maps is consistent with temporary mapping but not proof.
- https://python-miio.readthedocs.io/en/latest/_modules/miio/integrations/viomi/vacuum/viomivacuum.html confirms set_remember([0/1]) and selection-only set_map([id]). No native upload of SLAM data in these methods.
- Xiaomi's own HA integration issue https://github.com/XiaoMi/ha_xiaomi_home/issues/1446 confirms legacy V8 cloud state updates are affected by retirement of old protocol translation (Dec 2025). Keep the existing local polling integration.

Next step: obtain the two bundle archives; compare literal RPC call sites and parameter construction around add_map, map_plan, set_cardoper, set_newmap, get_map, set_map. No native restore verified, and no robot writes performed.


## Cloud transport slot test — 2026-12-02

User supplied screenshot of probe-cloud-map-slots.py report. Slots 0 and 1 are downloadable and have identical original floor/wall geometry and same nonzero image ID, but different raw SHA-256. All normalized Jaccard scores are 1.0. Slot 1 compared to the archived parter reference has same nonzero image ID, differing original geometry, best rotation 0°, floor 0.9904, walls 0.8892, occupied 0.9931. Slot 2: standard URL request code 0 returned URL but GET returned HTTP 404; pro request code -8 with no URL. This proves neither independent floor storage nor restore capability. Slot 1 saved privately in HA. The reported room-cell histogram is 10:1265, 11:6794, 12:7802, 13:4550. Do not equate transport object names with SLAM slots. No write operation or floor change tested. Next: verify map lifecycle and native SLAM storage rather than treating slots 0/1 as separate floors.


## Stock 0017 firmware recovered offline — 2026-12-03

User supplied terminal evidence that the official `viomi.vacuum.v8` firmware archive (MD5 `9f866f4b8c1d3163e49b17c336adc909`) was recovered with a native Alpine bkcrack build. No running bkcrack process remained. Local files reported:

- `/config/viomi-firmware/offline-analysis-1nf03oy4/stock-0017-decrypted.zip`
- `/config/viomi-firmware/offline-analysis-1nf03oy4/image-00.bin`
- `/config/viomi-firmware/offline-analysis-1nf03oy4/analysis.json`

The user's report tail includes actual firmware strings `%d_%d_%d_globalSlam.temp`, `CCartographerSlam.cpp`, and Cartographer `SparsePoseGraph` names. This is strong evidence for the Cartographer-based SLAM implementation in 0017 and a candidate temporary native SLAM filename. It does NOT establish the complete native format, a persistent file's directory, a working restore handler, or a method to inject cloud raster data as SLAM state. The original OTA contains factory code, not the user's saved navigation state.

Previous observed map lifecycle: live slot 0 had a different geometry and no room metadata during a run, while slot 1 retained the archived ground-floor ID and similar geometry; after docking, the slots had identical floor/wall geometry and four rooms. A set_uploadmap(2) request was attempted in the prior conversation; the device response was not captured in the transcript. Do not infer native restore or causality from that observation.

Next: inspect actual recovered ELF symbols and storage strings with [audit-native-map-storage.py](https://github.com/petec999/home-iot-telemetry/blob/40573b23fa5ce1a7a66647fc18b48aca2c6122f3/home_assistant/viomi/audit-native-map-storage.py), and compare with the existing protobuf inspector. Both are offline, no device access or firmware execution. The image is on the user's HA host, not the assistant's analysis environment. Neither the new audit's actual firmware result nor a restore operation has been verified.


## Native storage evidence from stock 0017

The user ran the offline native storage audit on the recovered factory image SHA256 `7b3bb0602de3f904aa196a67717b6840b0883c2b7bed4e4076e7239a5fbc9100`. Actual reported strings and file offsets:

| ELF | File offset | Literal |
| --- | --- | --- |
| RobotApp | 0x409ef8 | /mnt/UDISK/config/history_map_config.ini |
| everest-server | 0x8f1029 | map_file = /data/config/savemap_yy.simplemap |
| everest-server | 0x950868 | %d_%d_%d_globalSlam.temp |
| everest-server | 0x8ef130 | globalSlam.temp |
| everest-server | 0x967aa8 | /mnt/UDISK/config/carto_map.lua |
| everest-server | 0x8fb524 | delete_map_file_logic.txt |
| everest-server | 0x8f8938 | memory_map_specail.ini |
| everest-server | 0x8fcf5c | [CRobotApp] saveGlobalMap %d! |
| everest-server | 0x8f61bc | [CEntityApp] processSaveMap = %d |
| everest-server | 0x95116c | [CRobotCartoSlam] saveSlamData data failed %s! |
| everest-server | 0x952a30 | backup.gridmap |
| everest-server | 0x952a1c | current_map.gridmap |
| libmrpt-slam.so | 0x98688 | /data/log/backup.gridmap |
| libmrpt-slam.so | 0x98668 | /data/log/current_map.gridmap |
| libmrpt-slam.so | 0x9446c | [CMetricMapBuilder::loadCurrentMapFromFile] Loading current map from ' |

RobotApp contains exact literals `set_newmap`, `set_resetmap`, `set_uploadmap`, `remember_map`, `map_plan`, `set_cardoper`, `add_map`. No exact `get_map` or `set_map` literal was reported by the audit. Neither the actual handler nor supported parameters have been proven. The supplied 2021 Mi Home main.bundle was searched directly: it contains get_map/set_map calls for other supported variants but no add_map/map_plan/set_cardoper occurrences. The [September 2020 openHAB discussion](https://community.openhab.org/t/xiaomi-robot-vacuum-binding/31317?page=84) lists those three names for V7 and reports an empty response to a V8 get_prop(map_plan) attempt; this is not a successful RPC test or parameter specification.

Both RobotApp and everest-server are ARM ELF binaries. The prior filtered symbol audit returned zero matches; it does not prove that the corresponding code is absent. Next step: inspect the actual ARM code, string cross-references, runtime path construction and internal dispatch. The coexistence of MRPT and Cartographer strings does not establish which save path is active, nor that a .gridmap file alone contains the full localization state.

A private factory-only extraction utility is available at [pack-native-analysis.py](https://github.com/petec999/home-iot-telemetry/blob/ee81be03618879e5b27023b4c13db4964d50df25/home_assistant/viomi/pack-native-analysis.py). It packages the two factory executables, selected MRPT libraries, relevant factory config/init files if present, and a hash manifest. It excludes HA configuration and user maps and does not access the robot. The script has not yet been executed against the actual image. No restore was attempted.
