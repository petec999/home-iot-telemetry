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