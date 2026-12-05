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


## 2026-12-03: verified ARM code paths from uploaded factory binaries

The supplied viomi-native-analysis.zip was extracted locally; all five manifest SHA256 checks passed. Factory image hash matches the native audit above. Both executables have ARM32 ELF program headers and PT_DYNAMIC, despite missing section headers. Reading DT_HASH/DT_SYMTAB/DT_STRTAB recovered 20,505 dynamic symbol entries (18,338 defined function entries, including aliases) in RobotApp and 20,434 (17,033 defined function entries) in everest-server. ARM instructions were disassembled offline, with PLT relocations resolved. No firmware was executed and no robot commands were sent.

### Confirmed dispatch

- RobotApp CMiioParseBuf::parseData at 0x384878 dispatches map_plan to paraseDeviceMapIDSelectMapPlanReq (call 0x3852e0 -> 0x389cf4), add_map to paraseDeviceMapIDSelectHistoryMapReq (0x385320 -> 0x389f0c), set_cardoper to parseCardOperReq (0x3854e0 -> 0x38a108), and set_newmap to parseXMNewMapSave (0x3854a0 -> 0x38bc94). These are actual calls, not just string matches.
- map_plan parses array items into mapid and ctrl_type and emits internal message 4363. In everest-server CAppCleanState::handleMapIDSelectMapPlanReq (0x2e1e30), control type 1 selects an existing map (changeMap at 0x2e20a4); type 2 deletes it (deleteMap at 0x2e20e4 and deleteSchemeFile at 0x2e20f8). A nonzero plan ID changes the branch to cleaning-plan operations. This is not a general import API; do not probe arbitrary values on a live robot.
- add_map parses a history map ID and emits 4365. CAppCleanState::handleMapIDSelectServerHistoryMapReq (0x2e2e60) constructs QueryDeviceMapBinDataReq and sends message 470 at 0x2e2f8c. However, RobotApp CManagerMiioSocket::handleQueryDeviceCleanMapBinDataReq (0x21423c, size 136) only parses the request and destroys the object before returning; no download or response is issued in that handler. A separate URL serializer exists but is not called there. This is strong evidence that the intended historical-map download chain is incomplete in stock 0017; no working alternative chain was demonstrated.
- CCustomerMapList::pushCustomerMapList (0x2ba1a4) checks duplicate IDs, enumerates existing entries and removes an existing entry before appending a new one (deleteMap call at 0x2ba318). CRobotApp::saveGlobalMap subsequently removes the evicted scheme file (0x2541f0 -> deleteSchemeFile). Thus one-map replacement is implemented in native persistence logic, not merely a missing Mi Home UI. Existing-plan selection code is present nevertheless.
- set_newmap uses a boolean save/discard field; handleSetSaveWaitingMapInfoReq (0x2e464c) normalizes it and calls saveSchemeInfo. It is not a confirmed extra-slot selector.

### Native persistence verified by calls and path construction

- CRobotCartoSlam::loadSlamData (0x4e6bb0) opens a file, reads an MRPT object with COccupancyGridMap2D and publishes a global grid to the application model. saveSlamData (0x4e7be4) opens an output stream and writes the MRPT object. CEntitySlamCarto::handleMessage actually calls loadFinishedSlamData (0x4e76bc) and saveFinishedSlamData (0x4e7dac). loadSchemeSlamData (0x4e2a40) reads scheme state through the model.
- CCustomScheme::loadSchemeFile (0x3085c8) appends a decimal map ID to m_scheme_data_path; the base string is /mnt/UDISK/log/scheme_data.info (VA 0x924e20). It reads an MRPT object. saveHistoryMapScheme2Local (0x2e5dd4) deserializes an octet vector to an MRPT object, checks the CSchemeData runtime type, writes the object and has an ID-zero branch for loading the saved scheme. This is not the cloud visualization frame format.
- CRobotApp::saveCustomerMapListToFile (0x252e18) and loadCustomerMapList (0x255d3c) serialize/deserialize the native customer map list. TOption constructor appends customer_map_list_path.plan to CFilePath::m_debug_log_file_prefix at 0x24cf4c. CRobotCartoSlam constructor appends carto_slam.data and unfinished_carto_slam.data to the same prefix at 0x4e4408 and 0x4e4518. Global initialization at 0x213bc4 uses base 0xde8fc4; 0x213d34 initializes the string at base+196 = 0xde9088 with /mnt/UDISK/log/. Thus these three full paths are statically established in the default configuration.
- Native candidate snapshot set: /mnt/UDISK/log/customer_map_list_path.plan, /mnt/UDISK/log/carto_slam.data, /mnt/UDISK/log/unfinished_carto_slam.data (if present), and scheme_data.info files suffixed with map IDs. Related files/configuration may be required. The exact complete snapshot set and runtime filesystem contents remain unverified.

### Conclusion and next validation gate

Native one-at-a-time floor snapshots are more promising than attempting to enable the incomplete cloud download handler or forcing a second map into the native list. Factory analysis alone cannot supply the live robot's serialized SLAM state. A read-only native filesystem inventory and backup via an authorized access method are needed before designing or testing a restore. No blind map_plan/add_map calls, root exploits, firmware patching, or live filesystem writes have been attempted. Keep the existing cloud export/rendering separately; it is not a verified native backup. Do not claim that multi-floor navigation or native restore works until a backed-up map is restored and navigation, pose, rooms and virtual walls are validated.


## 2026-12-03: second static iteration — snapshot consistency and serialization

All results below refer to the supplied factory executables, not live files from the vacuum. No device action or firmware execution was performed.

### Startup consistency is mandatory

- CRobotApp::initialize calls loadCustomerMapList at 0x255f38 and verifyMapListWithLocal at 0x255f40, in that order.
- verifyMapListWithLocal (0x24ea8c) enumerates the default log directory, filters names containing the literal scheme_data.info (0x90b988), obtains IDs via CCustomerMapList::getAllMapId (call 0x24ebf0), and compares filenames to the formatted IDs. The formatting literal is %u at 0x90ae50.
- For an unlisted scheme it logs "[CRobotApp] no find in list %s !" (0x90ba04) and invokes mrpt::system::deleteFile at 0x24eea8. This is a startup cleanup path, so restoring only the scheme or restoring files piecemeal while starting the firmware could destroy it. This is not a recommendation to stop or restart a live robot.
- changeMap calls setCurrentCustomerPlan, getCurrentPlan, updateVirwallFromPlan, setSchemeMapID and saveCustomerMapList (0x2daa34 through 0x2daaa0). Selecting geometry is not enough: the list, current plan and restrictions are associated state.

### Exact serialization evidence

Class names resolved from actual TRuntimeClassId structures in everest-server, rather than inferred from symbol text. Versions are immediate constants returned by the writer functions.

| Class | Version | Writer address | Evidence |
| --- | --- | --- | --- |
| CCustomerMapList | 0 | 0x2b54d8 | byte flag, current CCustomerPlan object, uint32 count, serialized plans |
| CCustomerPlan | 0 | 0x2b5228 | byte, uint32 map ID, byte-counted name, uint16/byte, uint32 current plan ID, uint32 room count and objects, byte plan count and objects |
| CRoomCleanPlan | 0 | 0x2b5344 | uint32 plan ID, byte-counted name, uint32 field, uint32 wall count and objects, uint32 room count and objects |
| CCleanRoom | 0 | 0x2b543c | two bytes, byte-counted data, byte, two floats |
| CCleanVirwall | 0 | 0x2b51b0 | two uint32 fields, uint32 count, CRobotPose2D objects |
| CRobotPose2D | 0 | 0x6b558c | nested MRPT CPose2D object |
| CSchemeData | 1 | 0x606368 | two uint32 fields, native occupancy grid, two poses, collections of poses, areas, walls and doors |
| COccupancyGridMap2D | 5 | 0x163fc in libmrpt-maps.so | 8-bit cell type, width, height, five floats, raw grid bytes, further settings |

The list/plan readFromStream implementations independently confirm field ordering (0x2ba4dc, 0x2b9944, 0x2b9544, 0x2b9334, 0x2b8c08). map ID is the field at object +8 (matchMapID at 0x2b5f8c); active cleaning plan ID is field +32 (getCurrentPlan at 0x2b7a18). Class names are CCustomerMapList, CCustomerPlan, CRoomCleanPlan, CCleanRoom, CCleanVirwall, CRobotPose2D and CSchemeData, as resolved from the class descriptors.

CSchemeData constructor (0x606e10) confirms COccupancyGridMap2D at +16, two CRobotPose2D objects at +544/+608, and containers of poses, CAreaGeneration and CVirtualWall. Thus a cloud raster is not equivalent to this persisted navigation scheme. The linked Cartographer implementation does not imply that these native files are standard Cartographer pbstream files; the actual load/write routines use MRPT serialization.

Upstream framing corroboration: https://github.com/MRPT/mrpt/blob/1.5.7/libs/base/src/utils/CStream.cpp ; CPose2D v0 floats/v1 doubles: https://github.com/MRPT/mrpt/blob/1.5.7/libs/base/src/poses/CPose2D.cpp . The exact vendor libmrpt-base was not included in the uploaded package; framing must ultimately be checked against a real native file.

An offline candidate decoder was written and tested on synthetic nested MRPT objects, malformed/truncated inputs, grid prefixes and ID consistency checks. It is not a restore tool. No actual saved native map file was available for validating the decoder. A copy was provided as a chat attachment/link rather than committed to this repository.

### Distinguish two history paths

- everest-server handleUploadHistoryMapToServer (0x2e4b20) constructs DeviceCleanMapBinDataReportReq, serializes it and sends an internal message with type 814 (0x2e4df0, 0x2e4e20). RobotApp includes the generated protobuf class. A scan of direct ARM BL references to its constructor found only descriptor registration and New(); this is negative evidence, not proof that indirect invocation is impossible.
- RobotApp handleQueryDeviceCleanMapBinDataReq is still a parse-and-return stub (0x214270–0x21429c). The existing serializeGetHistorymapurl is called from handleEventGetUploadurl, not that stub (0x210da0). The ordinary handleEventPutHistoryMap uploads a file and signals the history-record manager (0x210ed0 and 0x210f10); this cannot be assumed to transport a CSchemeData archive.
- set_cardoper dispatches card-cleaning control messages, not a proven map restore operation (parseCardOperReq at 0x38a108, handler symbol CAppCleanState::handleCardCleanControlReq at 0x2d9208).

Decision: prioritize a private, read-only snapshot of the live native files via an already authorized access method. Do not send unknown map commands or modify firmware. Even a structurally consistent candidate set is not proof of complete restoration. Need actual files and a controlled restore validation with localization, boundaries and rooms before floor-switch controls are enabled.


## 2026-12-05: live restriction readback and mixed set_wall round trip — PASS

User-supplied HA terminal output is the evidence for the live test. The read-only [audit-wall-readback.py](https://github.com/petec999/home-iot-telemetry/blob/170af0d9628bad0b274ba9fbc22e0b116663fc0b/home_assistant/viomi/audit-wall-readback.py) distinguished an explicitly present empty restriction section from an absent section. A subsequent export from the same nonzero map ID contained five line records with distinct record IDs but only two distinct line geometries (multiplicities 3 and 2). Preserve multiplicity; do not deduplicate automatically.

The user then added a rectangular restriction in Mi Home and ran [test-mixed-walls.py](https://github.com/petec999/home-iot-telemetry/blob/9b934c7a4e5d4055383b51f1b247c52be997d227/home_assistant/viomi/test-mixed-walls.py) with --apply and explicit TEST confirmation. The terminal reported:

- Existing lines: 5; rectangles: 1.
- Plan: 6 -> 8 -> 6.
- Verified: 8 records.
- Verified: 6 records.
- PASS: line AND rectangle round trip, geometry and counts restored. Navigation enforcement not tested.

This is live evidence that the local HA/MiIO set_wall path accepts both types (type 2 line, type 1 axis-aligned rectangle) in a single replacement list on this unit, and that subsequent cloud map readback reported the expected geometry and multiplicity. The test only duplicated existing shapes, then restored the original geometry/count. It did not establish exact record identity preservation, new barrier geometry enforcement during motion, power-loss persistence, or safe automatic restoration while another client edits a map. No cleaning was started by the test. The user's raw maps and transaction journal remain private on HA, not in this repository.

Next implementation gate: use named, floor-bound temporary restrictions alongside a complete validated baseline; refuse unsupported opaque metadata or missing restriction sections; serialize transactions; persist original state and intent before any write; require verified fresh readback before start; restore only on the same confirmed map and expected restriction set after a verified cleaning lifecycle. If uncertain, block further managed writes and retain recovery state. Test an actually new line and rectangle on a safe supervised flat area, independently of any stairs or hazards, before treating the restrictions as demonstrated during cleaning. This result is independent of native SLAM/map switching and does not prove two-floor restore.


## 2026-12-05: live SSH capture, normal restart and same-map replay — PASS

Evidence: user's terminal output from the actual V8 3.5.3_0017, not an emulator. Passwordless root SSH from HA was established using a dedicated RSA key; re-pairing had changed the MiIO token and the two HA entries were refreshed. No credentials or private native map archives are committed here.

- [Native SSH capture](https://github.com/petec999/home-iot-telemetry/blob/f96b53f22972b30f2975e1a38722c4bf61fd5bdb/home_assistant/viomi/viomi-native-ssh-capture.py) produced two matching reads of map ID 1796383779: 3 rooms, 4 doors, consistent 800 x 800 occupancy grids at 0.05 m resolution. The live RobotApp executable is not at /usr/sbin/RobotApp. The runtime collector obtained all three executing binaries and MRPT libraries. Factory identity mismatch was not waived as an attestation; the same-map test uses the observed live files instead.
- Observed marker /mnt/UDISK/config/memory_map_specail.ini is a zero-byte device-lifecycle marker. No delete_map_file_logic.txt was present. Do not copy or synthesize the marker across floors.
- Normal reboot: all five captured files, including marker, matched the initial private archive byte for byte. New boot ID was required by the test.
- [Same-map replay](https://github.com/petec999/home-iot-telemetry/blob/3cb2a793a7e855c94af71e40a543bf2e70d2c29e/home_assistant/viomi/test-same-map-replay.py): offline self-test passed; backed up the live map, disabled robotManager autostart, rebooted into isolated maintenance mode, verified absent map-writer processes and exact matching contents, and replaced four fixed files using staged same-filesystem renames. User output confirmed REPLAY_OK; inode changes 17->57 (carto_slam.data), 37->58 (resume_data.info), 52->59 (scheme_data.info1796383779), 46->60 (customer_map_list_path.plan); byte lengths 640543, 985724, 781924, 628 respectively. Re-enabled robotManager, rebooted normally, verified identical file contents/inventory and obtained SUCCESS. Marker untouched. HA local entity was docked, has_map on, battery 98% at 17:44 CET. Map image entity remained available, but its source timestamp was still 17:06; not proof of fresh geometry rendering.
- Limitations: this validates same-content replay and post-reboot byte-level consistency only. It does not establish that all floor-specific state has been identified, different-map restoration, physical localization, room-targeted navigation, or wall enforcement. The role of resume_data.info under a different map remains to be established. A safe distinct-map transaction must include verified backups, isolated writers, crash recovery and rollback, strict map-ID validation, removal/quarantine only of proven obsolete map-specific files, and supervised localization away from stairs. Do not reset the existing floor until recovery has been prepared. Preserve raw archives privately on HA.

