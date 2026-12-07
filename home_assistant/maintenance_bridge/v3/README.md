# HA Maintenance Bridge v3 — controlled maintenance over existing Home Assistant MCP

This version adds a managed change queue to the working v2 diagnostic bridge.
It does **not** create an SSH or HTTP listener and does not change the existing
WireGuard configuration. The command runner stays in **Advanced SSH & Web Terminal**.

**2026-12-07 compatibility fix:** On the user's HA OS installation `/config` is
an expected symlink to `/homeassistant`. The initial v3 installer rolled back
because the management-path validator rejected `/config/configuration.yaml`.
The corrected release explicitly accepts **only the `/config` mount** (not
symlinks below it), tests the full `submit → queue → runner → result` route under
that layout, and includes the actual (bounded) management error in installation
failures. v2 stayed operational after the automatic rollback.

## Available actions

- `shell_command.maintenance_bridge_exec`, field `command_b64`: unchanged v2
  read-only command allowlist (`ha core info`, `uptime`, `df -h`, etc.).
- `shell_command.maintenance_bridge_manage`, field `payload_b64`: structured v3
  file and test operations. The argument is URL-safe Base64 of UTF-8 JSON.
- `shell_command.maintenance_bridge_result`, field `request_id`: retrieve results
  for tasks still `pending` after the initial response window.

### v3 operations

| `op` | Function | Modifies project files? |
|---|---|---|
| `read` | Selected source-file lines, with basic secret-line redaction | No |
| `test` | `syntax`, `sha256` or `ha_core_check` | No |
| `stage` | Stage 1–12 file replacements, verify expected old SHA-256 and syntax | No |
| `inspect` | Review a stored plan and its target checksums | No |
| `apply` | Apply an explicitly approved plan, atomically per file, with backups and HA YAML checks | Yes |
| `rollback` | Restore a previously applied plan, only if target checksums still match | Yes |

**Example staging payload:**

```json
{
  "op": "stage",
  "note": "Update Viomi source after review",
  "files": [
    {
      "path": "/config/custom_components/xiaomi_viomi/sample.py",
      "expected_sha256": null,
      "source": {
        "type": "github",
        "repo": "petec999/home-iot-telemetry",
        "commit": "PUT_EXACT_40_CHARACTER_COMMIT_SHA_HERE",
        "path": "home_assistant/viomi/sample.py",
        "sha256": "PUT_EXACT_64_CHARACTER_FILE_SHA256_HERE"
      }
    }
  ]
}
```

This is illustrative only; both hashes must be real and verified. For an existing
file, `expected_sha256` must be its *current* digest, not `null`. For small edits,
`source` may instead be `{"type":"inline","content_b64":"..."}`. Inline text is
limited to 12 KiB, downloadable GitHub files to 512 KiB, and the total HA service
request to 18 KiB before the outer Base64 encoding.

Staging returns `plan_id`, `digest`, old/new per-file SHA-256 and a marker such as
`APPLY:abcdef012345`. Staging **never** changes installed project files.

**Apply** is a separate, consequential action, and should only be called after
explicit authorization for the particular proposed changes:

```json
{"op":"apply","plan_id":"PLAN_ID","digest":"PLAN_DIGEST","approval":"APPLY:DIGEST_PREFIX"}
```

To reverse an applied plan use the analogous `ROLLBACK:` marker. Rollback refuses
to overwrite files that have changed since that plan was applied. A private,
mode-0700 local plan directory retains original content backups under
`/config/ha_maintenance_bridge/plans/`. No backup contents are returned to ChatGPT.

## Security boundaries

- All run commands are from the existing diagnostic allowlist. **No arbitrary
  root shell**, package installer, Bash pipelines, user-supplied scripts, or
  network endpoints are exposed through this new management action.
- Managed writes are limited to specific source/configuration paths inside
  `/config`, including `custom_components`, `www`, `packages`, `python_scripts`,
  `projects` and selected Viomi project folders. An existing parent directory is
  required; there is no recursive filesystem delete.
- `.storage`, `.ssh`, credentials, map archives, backups, tokens, private keys,
  bridge runtime files, and similar locations are excluded. Symlinks below
  `/config` and hard-linked targets are rejected.
- Remote sources must be pinned by **full Git commit SHA and file SHA-256**, and
  come only from the two explicitly allowed project repositories. Other URLs
  are not accepted; HTTP redirects are refused.
- All modifications are staged and checksum-checked before applying; YAML
  changes require a successful `ha core check`, otherwise the file changes are
  reverted. Python/JSON/JS syntax checks are performed when tooling is available.
- No automatic Home Assistant restart or integration reload follows file edits.
  These are separate operational decisions.
- All terminal side results are size and time bounded. Long jobs return a
  request ID and can be retrieved separately.

The `approval` field prevents accidental application of a different plan but
**does not replace explicit human permission**. ChatGPT must not perform an
`apply` or `rollback` without a clear, current authorization by the user.

## Upgrade from v2

Install with the exact source commit SHA in **Advanced SSH & Web Terminal**:

```sh
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/<PINNED_COMMIT>/home_assistant/maintenance_bridge/v3/install-v3.py" -o /tmp/install-ha-bridge-v3.py
python3 -I /tmp/install-ha-bridge-v3.py --self-test --apply --ref <PINNED_COMMIT>
```

The installer checks existing v2 module digests, makes private backups, checks
Home Assistant YAML, stops only the verified old runner, replaces the modules,
reloads `shell_command`, restarts the runner and performs *real* diagnostic and
management queue roundtrips. The SSH add-on's existing autostart hook is kept.
If the upgrade fails after stopping the runner, the installer attempts to
restore the original v2 modules and services from the local backup. No HA Core
restart is necessary.

### Tests (offline)

```sh
python3 -m unittest discover -s home_assistant/maintenance_bridge/v3 -p 'test_v3.py' -v
```

The tests use temporary directories, synthetic file changes, simulated failures
and a fake bridge queue. They do not connect to a real HA instance. Successful
offline tests do not alone establish that an installation on HA succeeded.
