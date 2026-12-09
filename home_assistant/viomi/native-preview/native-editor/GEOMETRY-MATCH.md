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

## 9 December — first comparison on four real archival pairs

The individually approved, local-only audit of two historical cloud
exports versus the two checksum/manifest-verified native references
completed with returncode 0. No map files or HA configuration were changed.
The score at the stricter signed MRPT threshold (32):

| Export | Reference | Floor Jaccard | Wall Jaccard | Weighted score | Pose stable across thresholds |
|---|---|---:|---:|---:|---|
| 2026-11-28 | Ground floor | 0.921717 | 0.228965 | 0.748529 | yes |
| 2026-11-28 | Upper floor | 0.502584 | 0.043231 | 0.387746 | no |
| 2026-12-05 | Ground floor | 0.928952 | 0.243058 | 0.757478 | yes |
| 2026-12-05 | Upper floor | 0.501080 | 0.051709 | 0.388737 | no |

The ground-floor archive was much closer in both comparisons. Nevertheless
neither pair passed the preregistered exact-wall Jaccard minimum (0.25 at
both thresholds); there was no qualified unique archive candidate. This is
a real historical-data observation, not an active-floor confirmation.

The next diagnostic measures bidirectional wall coverage and harmonic F1
at Chebyshev radii 0, 1, 2 cells, at each *already selected* original pose.
It neither optimizes another pose nor alters the original acceptance gate.
A sharp increase in both directional coverages supports (but does not by
itself prove) a difference in wall raster thickness or quantization.
One-sided coverage exposes missing or extra walls; equal geometry on
only one side is not sufficient. The two positive radii are experimental
diagnostic choices, not a new navigation tolerance. The synthetic tests
cover perfect alignment in all orientations, thick walls, negative
offsets and count monotonicity. The real-data repeat has not yet run.
