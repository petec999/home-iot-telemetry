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

## 9 December — fixed-pose wall-proximity audit completed

The authorized repeat of all four historical comparisons returned 0.
The exact scores and pose-stability booleans were unchanged. At the
stricter MRPT threshold (32), symmetric wall-proximity F1 was:

| Export | Reference | 0 cells | 1 cell | 2 cells |
|---|---|---:|---:|---:|
| 2026-11-28 | Ground floor | 0.372615 | 0.775301 | 0.911791 |
| 2026-11-28 | Upper floor | 0.082880 | 0.210765 | 0.325117 |
| 2026-12-05 | Ground floor | 0.391064 | 0.805541 | 0.931519 |
| 2026-12-05 | Upper floor | 0.098333 | 0.238029 | 0.354305 |

For the 5 December ground-floor pair, at radius 2, cloud-to-native
wall coverage was 0.997040 and native-to-cloud coverage 0.874078.
The asymmetric coverage supports different wall thickness/representation
or quantization, but does not prove which cause accounts for all
differences. The original qualification flag remains false in all
four comparisons. No robot commands or map writes occurred.

Next offline diagnostic: native_3i_room_anchor_audit.py projects native
CCleanRoom/CAreaGeneration anchors (corroborated within the same
catalogue and scheme) into the cloud raster using the existing
occupancy-only poses. It does not refit on room labels. A named 3x3
patch must be consistent, including active/normal label normalization.
Reports show counts of stable, missing, mixed and shared labels across
both thresholds, not room IDs or coordinates. These anchors are
held out of the occupancy fit, but still not independent physical
landmarks or proof of a vendor pointArr frame. Only synthetic tests
have run for this new diagnostic; real-data execution is separate.

## 9 December — real historical room anchor audit completed

The approved local-only run of the pinned anchor audit completed with
returncode 0 for the two historical cloud exports and both distinct
native archives. At the original occupancy-only best poses:

| Export | Native reference | Stable named anchors at both thresholds | Distinct stable labels | Equal numeric IDs | Same integer pose |
|---|---|---:|---:|---:|---|
| 2026-11-28 | Ground floor | 3/3 | 3 | 0 | yes |
| 2026-12-05 | Ground floor | 3/3 | 3 | 3 | yes |
| 2026-11-28 | Upper floor | 1/5 | 1 | 0 | no |
| 2026-12-05 | Upper floor | 1/5 | 1 | 0 | no |

All three ground-floor anchors reached distinct named 3x3 patches at
both thresholds; no shared labels, outside-raster anchors, or mixed
patches occurred for these pairs. The November export has four named
segments, the December export three. Numeric native/cloud equality
is therefore not a stable cross-snapshot identity rule: the November
pair has zero matching numeric IDs despite strong geometry and anchor
evidence. This does not independently establish a renumbering history
or prove that each physical room remained unchanged.

These historical results corroborate the occupancy-only geometry fit
without fitting to the room anchors. The original exact-wall gate
remains false; no active-floor confirmation, vendor coordinate
calibration, or permission to edit or navigate has been established.
No robot commands, SSH connections, map writes, or HA configuration
changes occurred. Next useful evidence is an independent current,
same-snapshot native/cloud correspondence and region-level overlap
rather than another fit to these same three anchor points. Keep
household IDs, coordinates, names and map hashes private.

## 9 December — candidate room-area overlap, not just anchors

The new offline region-overlap audit reconstructs candidate native
interiors with existing packed CAreaGeneration boundaries and corroborated
room seeds (same signed occupancy convention as the existing native room
mask tool). No gaps are closed and no cloud room labels are used to create
native masks. Shared seed components, boundary/pose disagreement, unstable
strong-to-weak interior membership and insufficient input are refused.

Compare entire region pixel sets at the two original occupancy-only fits
(16/32), without a new room-label fit. The overlap matrix retains complete
native and cloud denominators, including unmatched pixels outside the
other map. Public counts show substantial splits/merges (10% experimental
share), bidirectional coverage, mean/min best Jaccard, and reciprocal unique
best matches meeting 70% coverage in both directions. Counts of those
matches stable across both thresholds are also reported. Neither these
thresholds nor the previously observed anchor agreement constitute verified
room identities. All existing physical-map, navigation and write gates
stay false. This is a new synthetic-tested diagnostic; the historical
local-data execution is a separately approved step.

## 9 December — historical complete room-region audit completed

The individually approved, pinned, read-only audit completed with
returncode 0 for all four pairs. At native occupancy threshold 32:

| Export | Native reference | Stable reciprocal region pairs (both thresholds) | Mean best IoU | Minimum best IoU | Native interior coverage by named cloud regions | Cloud coverage by native interiors |
|---|---|---:|---:|---:|---:|---:|
| 2026-11-28 | Ground floor | 3/3 | 0.905535 | 0.889458 | 0.987208 | 0.861318 |
| 2026-12-05 | Ground floor | 3/3 | 0.874946 | 0.795762 | 0.993379 | 0.868360 |
| 2026-11-28 | Upper floor | 0/5 | 0.263087 | 0.054530 | 0.588462 | 0.539260 |
| 2026-12-05 | Upper floor | 0/5 | 0.283002 | 0.039938 | 0.628472 | 0.577027 |

The ground-floor minimum strong/weak interior ratio was 0.999308
(upper floor 0.998883). All three ground-floor reciprocal matches
passed both directional 70% coverage thresholds, with no substantial
split or merge at the diagnostic 10% criterion. Both ground-floor
poses were identical across occupancy thresholds. The upper-floor
comparisons yielded no stable reciprocal matches, and poses differed
across thresholds. The 5 December upper-floor comparison had a single
reciprocal match at threshold 32 only; it was not stable.

Together with the independent anchor projection and fixed-pose wall
proximity findings, this supports historical geometry-based room
correspondence. Native interiors are inferred, not vendor-certified
masks; the earlier exact-wall geometry gate is still false. The
historical comparisons do not verify a live map, independent current
coordinate calibration, stock pointArr semantics, or native writes.
No robot commands, SSH connections, map-file changes or HA config
writes occurred. Retain the current navigation and write interlocks.

Next: consolidate the historical evidence into a private, source-bound
offline preview contract that refuses ambiguous room relationships, and
validate the stock V8 room-edit coordinate/argument contract separately.
Do not promote archived room IDs into live navigation targets or
relax the original gate simply because these historical scores are high.

## 9 December — integrated historical split preview

`native_3i_dual_split_preview.py` combines the verified input archive
bytes, occupancy-only integer poses, named 3x3 anchor patches, and
reciprocal full-region overlaps. The caller must supply independently
verified SHA-256 values for the compressed cloud source, native
finished grid, catalogue and scheme. The same integer pose must hold
at both thresholds; the selected room must match uniquely by anchor
and area, without substantial competing labels. Bidirectional wall
coverage within two cells must be at least 75% for the separate
preview-only policy. This is an experimental criterion selected after
reviewing historical diagnostics; it does not change the original
exact-wall gate or establish current-map identity.

One horizontal/vertical cut in native storage-cell coordinates is
checked against both source masks, with no clipping of cloud geometry.
The line may not cross another candidate native room or a different
cloud room label. Both masks must start connected, and both must
produce two nontrivial identical 4/8-connected components. The
corresponding children require reciprocal coverage and stability
between the native thresholds. In-memory preview bytes mark child
1, child 2 and a temporary cut strip; they retain every original
selected-room pixel. No IDs are allocated, no vendor RPC is generated,
and no map file or configuration is changed. The public summary omits
all private IDs, geometry, masks and hashes. The preview is not a
verified native room edit, calibrated navigation or a stock pointArr
contract. Synthetic tests exercise the pipeline; historical local
execution remains a separate approved diagnostic.

## 9 December — real historical dual-mask demonstration completed

The individually approved, SHA-pinned read-only audit returned 0.
Both ground-floor comparisons yielded three eligible room pairs.
The bounded demonstration searched ten possible axis-aligned line
positions per room (or stopped earlier on success):

| Cloud export | Native archive | Eligible pairs | Rooms with passing dual-mask preview | Attempted lines | Lowest child IoU among passing previews |
|---|---|---:|---:|---:|---:|
| 2026-11-28 | Ground floor | 3 | 2 | 12 | 0.872803 |
| 2026-12-05 | Ground floor | 3 | 1 | 21 | 0.910056 |

Both upper-floor comparisons were refused before demonstration, as
expected from previous independent occupancy and room-region tests.
No user edit intent was created. These are sample-line successes, not
evidence that the remaining rooms cannot be split. The bounded search
and conservative connectivity/child-coverage checks can reject lines
for different reasons; the existing demonstration aggregates refusals
rather than identifying the exact per-line failure category.

The original exact-wall qualification remains false. The integrated
preview has passed synthetic CI (all eight workflows) and demonstrated
real historical dual-mask splits. It is not connected to the GUI and
does not establish the stock firmware arrange_room operation. No robot
commands, SSH connections, map writes, HA configuration changes or
private geometry exports occurred.

Next useful work: classify preview refusal reasons without exposing
room IDs or geometry; then integrate source-bound private previews into
the existing visual editor. Independently continue static verification
of stock V8 type/pointArr semantics before any proposed native edit.

## 9 December — fixed refusal codes for the dual-mask preview

The preview retains its existing safety/geometry thresholds and does not
change any of the historical eligibility rules. Refusals now distinguish
invalid/diagonal lines, crossing another room, endpoints inside the
selected mask, disconnected source regions, cut size, component counts,
4/8-connectivity disagreement, too-small children, cross-source child
overlap and threshold instability. Cloud and native failures have
separate codes where meaningful. The new `public_refusal()` reports
only whitelisted constant codes; arbitrary exception text is suppressed.

These codes are the diagnostic/UI interface for a future generic
historical preview. The current HA visual editor still uses the separate
K11 candidate mask workflow; no UI deployment or firmware changes are
made here. The next approved local audit will count rejection reasons
and compare the old ten-line search with a wider, bounded search.

## 9 December — private display handoff to the visual editor

`private_display_bundle()` serializes the two validated preview masks
as separate tightly cropped views with their own dimensions and SHA-256.
The private JSON retains source fingerprints but omits IDs, line
coordinates, world offsets and any executable edit intent. It is not
a map file or navigation calibration. The serializer returns bytes only.

The visual editor gains an independent local-file comparison section.
It checks the fixed schema, bounds, allowed pixel codes and per-mask
checksums, and paints the two cropped source-order masks separately.
It neither overlays them on the existing K/U image nor stores or
uploads them. Source hashes are checked for format but not independent
provenance by the browser. Closing/clearing discards the views. The
existing K/U editor, saved-map gallery and navigation restrictions
are unchanged. Deployment and creating actual private local bundles
remain separate from this source/CI milestone.

## 9 December — real refusal audit and fragmentation follow-up

The approved wider demonstration completed with returncode 0.
Across the two ground-floor historical comparisons, 81 attempted
lines produced three passing previews and 78 refusals. Of the
refusals, 69 were `cloud_disconnected_source` and nine were
`crosses_other_cloud_room`. The expanded search found no new passing
rooms. These are counts of attempts, not 69 separate damaged rooms.
Three private display bundles were validated in memory; no files
were published or created. Both upper-floor pairs remained unqualified.

The next diagnostic (`native_3i_fragment_audit.py`) analyzes each
eligible room once, distinguishing 4- and 8-connectivity, dominant
component share, ties and secondary components of at most four pixels.
For secondary pixels it measures the fraction overlapping the same
native room at both occupancy thresholds, only the weaker threshold,
another native candidate room, unassigned cells or the outside grid.
Tied largest components are excluded from secondary classification.
No fragments are removed, joined or classified as noise. The four-pixel
bin is descriptive only, and the previous split refusal remains active.
Actual fragment semantics require real-data audit; no firmware or GUI
deployment is implied.

The direct CLI is also the read-only Python entry point, keeping the
existing bridge dependency limit unchanged. It accepts exactly two dated
cloud source triples followed by two native archive triples (label,
absolute filename, SHA-256). It revalidates native ZIP member hashes and
provenance and uses only local reads. No private input paths or source
fingerprints are committed. The initial proposed launcher exceeded the
bridge's ten-module limit and was refused before execution.

The bridge also refused CLI arguments in Python mode. The fragment
auditor now has its own bounded in-memory archive reader, preserving the
same member allowlist, limits, and manifest validation. This removes
one dependency on the general floor diagnostic module. An ordinary
approved inline launcher can invoke its main function with the private
input list and exactly ten staged dependencies, without modifying bridge
policy. Regression tests cover member hashes, unexpected members and
unsafe manifest paths. The original CLI remains usable for manual runs.

## 9 December — real historical fragment diagnosis completed

The approved pinned fragment audit completed with returncode 0.
The ground-floor historical comparisons yielded:

| Export | Eligible rooms | Fragmented rooms | 4-connected components | 8-connected components | Secondary components | Secondary components <=4 cells | Minimum largest-component share |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-28 | 3 | 1 | 5 | 5 | 2 | 2 | 0.999614 |
| 2026-12-05 | 3 | 2 | 7 | 6 | 4 | 2 | 0.869803 |

No largest-component ties occurred, and no fragmented room became
fully connected with 8-neighbor connectivity. November secondary
pixels were entirely outside all reconstructed native candidate
interiors. December secondary pixels overlapped the corresponding
native interior at both thresholds by 0.002523; the remaining
0.997477 were unassigned by the native interior masks. No secondary
pixel overlapped another native room or was outside the native grid.
Unassigned does not mean occupied, invalid or safe to remove: it can
include native free space outside the reconstructed interiors as
well as boundaries or unknown/occupied cells. In December at least
one room has a substantial secondary share (13.0197%), so a blanket
small-island deletion or largest-component policy is inappropriate.

All previously established preview restrictions remain active.
No pixels removed, no private geometry exported, no map writes,
no robot commands, no HA configuration changes. Both upper-floor
comparisons remained unqualified against these ground-floor exports.

Next: classify unassigned secondary pixels against the original
native signed occupancy and packed room boundaries, and investigate
whether a native-first preview can display unresolved cloud fragments
separately instead of deleting them. Keep the two-source strict preview
and stock firmware operation qualifications distinct.

## 9 December — native-first preview and unresolved occupancy diagnosis

The same verified native archive reconstruction is factored into
`_prepare_native()`, used by the existing dual-source preview and a
new `native_preview()`. The native-only mode requires all three
original native file hashes, a coherent catalogue and scheme, and
stable seed-connected room interiors. It no longer requires a cloud
export or vendor ID association. It checks a horizontal/vertical
sample line against both signed occupancy thresholds, refuses other
room crossings and invalid component counts, and requires strong
children to be unique subsets of the corresponding mid-threshold
children. The original selected strong-mask area is accounted for
including the temporary cut strip.

The native-only result is explicitly a separate offline candidate,
not a replacement for the strict dual-source preview. No cloud
fragments are deleted, resolved, or silently reclassified. It emits
no firmware payload and authorizes neither a map write nor navigation.

Fragment diagnostics now subdivide unassigned secondary pixels by
signed MRPT occupancy (seven mutually exclusive bins: strong, moderate,
weak free; zero; weak, moderate, strong occupied). A separate packed
boundary fraction may overlap those bins and is never added to them.
The audit binds this evidence to the same reconstructed native masks
and original three native sources. Its direct CLI also demonstrates
native-only preview cuts on both native archives independently of the
historical cloud export comparisons. The bounded sample search is
not proof that every possible split is valid. Synthetic checks only
at this stage; real-data execution is separately approved.

## 9 December — real native-first demonstration and occupancy audit completed

The individually approved, SHA-pinned read-only audit returned 0.
Both native archives passed the independent native-only preview
demonstration, with no requirement for cloud export geometry:

| Native archive | Candidate rooms | Rooms with passing native-only preview | Attempted sample lines | Lowest successful child stability |
|---|---:|---:|---:|---:|
| Ground floor | 3 | 3 | 3 | 1.000000 |
| Upper floor | 5 | 5 | 7 | 0.999173 |

The two refused upper-floor lines had the native_component_count
reason. All eight rooms had at least one passing bounded sample
line; this is not a guarantee of arbitrary cut validity.

For unassigned secondary cloud pixels only, the November export
had 100% strongly occupied native cells (signed value < -32) and
66.6667% on packed boundaries. In December the signed occupancy
breakdown was: strongly free (>32) 95.6998%, weakly free (1..16)
0.0843%, weakly occupied (-16..-1) 0.0843%, moderately occupied
(-32..-17) 0.0843%, strongly occupied (<-32) 4.0472%; other bins
zero. Packed boundary overlap was 8.1788%, an independent measure
that can overlap the occupancy bins. Native free space not assigned
to a reconstructed room is not evidence that the region is a
removable artifact, an authorized navigation region, or correctly
assigned to the cloud room. The earlier fragmented-source refusal
in strict dual-mask mode remains unchanged.

No map writes, configuration changes, robot commands, SSH connections,
or private geometry exports occurred. Native candidate interiors are
still inferred from saved boundaries and seeds, and the proposed
split is an offline mask operation only. Next implementation priority:
a source-bound private native-only visual-editor import/preview that
works on both archived floors; separately resolve native serialization,
room-edit RPC semantics, current-map validation and rollback before
considering an actual device write.

## 9 December — interactive native-only archive workspace

The private native workspace serializer builds a cropped lossless RGB
PNG from the verified native catalogue, scheme and grid. The crop
retains every ordinal room cell at both thresholds (with up to two
cells of margin); R/G carry the mid/strong labels and B carries an
occupancy/boundary display code. It omits original room IDs, world
offsets and command payloads. Metadata includes the source and pixel
hashes, archive label, exact bounds and false write/navigation flags.
The caller must validate the original archive; the browser validates
PNG structure, CRCs, dimensions, decoded pixels and mask consistency,
not independent source provenance.

The existing visual editor gains a separate native workspace for each
archived floor. It reads only the two exact private HA Media filenames,
selects any ordinal room, snaps a two-click line to a chosen axis,
and independently reproduces native connected-component, size,
other-room, area-accounting and threshold-stability checks in JS.
Masks and preview state remain in memory; no cloud, upload, save,
or command endpoint is used. K11 and dual-source comparison remain
unchanged. A synthetic Python-to-JavaScript fixture checks the actual
serialized PNG and exact retained split mask parity. Publication of
private workspace PNGs and deployment of the new JS are separate
owner-approved operations. No production files were changed here.

## 9 December — private native workspace deployment completed

The individually approved installation of the tested visual editor
asset at commit 45a87b24eb5827b4aceb24210cc3f9be54bc5643 returned 0.
Both private HA Media workspace PNGs were created and independently
validated against the pinned native archives (three ground-floor
and five upper-floor candidate rooms). The exact prior editor asset
was backed up privately, and the replacement editor and both workspace
files passed final byte-for-byte readback. No existing workspace or
archive file was overwritten; no robot commands, HA Core restart,
Lovelace configuration writes, or native archive writes occurred.

Deployment is file-verified. Interactive acceptance in the actual
HA browser remains pending: reload the editor, load each floor
workspace, select an ordinal room, and preview a valid two-click
axis-aligned cut. The earlier synthetic Python/JS parity and real
native-only preview tests are not a substitute for this browser
acceptance. All map-write/navigation gates remain false. Private
room geometry, workspace contents and archive hashes stay local.
