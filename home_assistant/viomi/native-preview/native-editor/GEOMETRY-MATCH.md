# Private 3i/MRPT geometry matching (experimental)

The 9 December real historical cloud-file audit established two valid
3i room tables, not a native coordinate transform. This next-stage
matcher compares byte-validated cloud image masks and full native
MRPT signed 8-bit occupancy masks without requiring identical map IDs.

- Eight quarter-turn/reflection orientations; translation relative to
  the explored bounding box, plus/minus three cells per axis.
- Same resolution only; no resampling or arbitrary-angle search.
- Cloud known floor labels (1, 2, 10–109) and wall (255), separate
  native free/occupied masks at signed thresholds ±16 and ±32.
- Separate floor and wall Jaccard indices, weighted score 75/25,
  distinct-orientation margin and stable pose across both thresholds.
  Symmetric/ambiguous and low-score maps are not qualified candidates.
- Scores and candidate booleans only; no map IDs, transforms, hashes,
  room names, private geometry, or commands in the public report.

Thresholds are experimental, not validated on the reference V8 yet.
Translation search is deliberately bounded; absence of a match does
not prove a different physical floor. A positive match does not establish
same physical map, independent landmarks, stock pointArr semantics or
permission to move or edit the robot. No HA or device writes.
