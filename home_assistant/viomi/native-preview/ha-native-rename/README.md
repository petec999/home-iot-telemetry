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
