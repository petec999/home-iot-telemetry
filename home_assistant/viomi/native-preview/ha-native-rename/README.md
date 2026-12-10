# Optional local native-room rename validator

Development-only HA integration `viomi_native_rename`. It is independent of the
robot integration and does not register services or robot commands.

One authenticated, administrator-only WebSocket command:
`viomi_native_rename/validate`. The only request field beyond the command type
and HA message ID is the bounded JSON intent string. A single global execution
slot and a one-second minimum interval limit validation load. No access to
the maintenance bridge is exposed. Fixed server-side paths are selected
only by the two allowed archival labels. A separately generated owner-private
0600 source-pins file must contain the independently regenerated archive
and PNG hashes. Requests cannot supply trusted hashes or paths.

Activation requires a separate reviewed installation of the pinned Python
modules (package-relative imports), the pinned independent MRPT decoder,
the private pins file, and explicit YAML opt-in `viomi_native_rename:`.
It requires an HA restart, separately approved by the owner. Merely adding
source files to the repository does not activate the integration. No
household archive identifiers, names, paths beyond the fixed layout or
private hashes belong in GitHub.

The result is a hypothetical name-only MRPT delta check, not a native
catalogue update. The WebSocket result cannot authorize write or navigation.
Errors expose only a generic reason, not private file details.

The pure service is tested using real synthetic archives. The HA adapter
needs additional integration tests and a live authenticated WebSocket
acceptance check before declaring the feature deployed.

The reviewed `adapter.py` is installed as the integration's `__init__.py`.
The source directory is deliberately not a Python package so unrelated unittest
discovery does not try to import Home Assistant in an offline CI environment.

## 10 December — installed backend and live WebSocket acceptance

The reviewed integration and GUI from commit
`8f688c7448e59f4144338bef10ab363638c94b9f` were deployed locally.
The first approved installation stopped at its directory-layout
check before modifying production files. The corrected installer
accepted the documented /config root alias to /homeassistant,
while continuing to reject unexpected child symlinks. It completed
with code 0: 13 package files, package import checks and both
archival preflights, private source pins, configuration and editor
backups, explicit YAML opt-in, and readback verification.

The HA configuration check action returned success. Following
separate owner approval, Core was restarted; it became reachable
again, the loader identified the new custom integration, and the
robot was reported docked. No related setup errors were observed.

The separately approved live WebSocket acceptance job returned
code 0 using the authenticated local Supervisor proxy. The actual
running `viomi_native_rename/validate` endpoint accepted all 16
hypothetical name-only proposals for the eight rooms across both
archives, covering both name-mirror policies. All 10 invalid
proposals were refused with the expected error. Responses met the
strict contract including preservation of non-name fields and
cleaning-plan parameters, with persistence, navigation and native
write permissions false. The source archives and workspace PNGs
were verified unchanged. No robot commands or archive, workspace
or HA configuration writes occurred during this acceptance test.

This confirms the running backend, not an interactive acceptance
test of the actual HA browser card. The next check is to reload
the card, select a room, enter a proposal, and press the new
"Sprawdź zmianę MRPT" button using an administrator account.
Do not declare firmware rename or persistent map editing supported.
Private source hashes, credentials, room IDs and names remain
outside the repository.
