# HA Maintenance Bridge v4 — Python & terminal with per-job approval

Version 4 extends the working v3 MCP-to-Advanced-SSH queue. The read-only
diagnostic allowlist and v3 managed-file staging, apply, backup, and rollback
remain unchanged. Version 4 adds the **management** operations:

| Operation | Purpose | Runs a terminal command? |
|---|---|---|
| `prepare_exec` | Create an immutable plan for `python`, `argv`, or `shell` | No |
| `inspect_exec` | Review the full command, digest, source file hashes and risk | No |
| `run_exec` | Execute exactly one approved plan and record its result | **Yes** |

**A plan digest and `EXECUTE:` token protect against accidental plan mismatch
and replay. They do not prove that a human gave approval. ChatGPT must ask for
and obtain explicit permission in the conversation for each particular plan
before submitting `run_exec`. Consent to install the bridge is not standing
consent for future shell commands.**

Unlike v3's automatic diagnostic list, approved jobs can run **arbitrary** shell
commands or Python scripts under the permissions of Advanced SSH & Web Terminal
(typically root). This is **not a sandbox**: approved scripts can modify HA,
read protected local files, download data, or affect connected devices. Audit
scripts before approving. There is **no automatic rollback of arbitrary script
side effects**. Use v3's managed-file operations for reversible config changes.

## Transport

No additional host/service ports, credentials in chat, direct public SSH, or
changes to WireGuard. ChatGPT sends a JSON message (UTF-8 URL-safe Base64) to
the existing action `shell_command.maintenance_bridge_manage`, with field
`payload_b64`. The already installed
`shell_command.maintenance_bridge_result` (`request_id` field) retrieves long
jobs after the initial Home Assistant action returns `pending`.

A plan accepts:

- `kind: "python"`: `source` is UTF-8 Python as inline Base64 (max 8 KiB) or
  pinned GitHub source (`repo`, full 40-digit commit SHA, `path`, and the actual
  source SHA-256); optional `entry`, `modules: [{name,source}]` and `argv`.
  Dependencies are staged as sibling `.py` files and verified again at execution.
  The existing allowed repositories are `petec999/home-iot-telemetry` and
  `petec999/viomi-v8-local-map-manager`.
- `kind: "argv"`: `argv: ["python3","-c","print(42)"]` (direct `exec`, no shell).
- `kind: "shell"`: `command: "..."` (Bash login shell; **high privilege**).

Every request includes a human-readable `reason`. Optional fields are `timeout`
(1–300 seconds, default 60), `cwd` (`/config` by default, or under
`/config`, `/media`, `/share`, `/tmp`) and `ha_api_access` (false by default;
true passes an existing Supervisor token if available inside the addon, without
putting it in the command or chat). Scripts and plans are stored in the private
`/config/ha_maintenance_bridge/exec-plans` directory. Output is bounded to
32 KiB stdout + 8 KiB stderr. A timed-out job's normal subprocess group is
terminated. Jobs are serialized by the existing queue, are single-use, and
prepared plans expire after 24 hours. Some explicitly daemonized descendants
may outlive the timeout.

### Example plan (does NOT execute)

```json
{
  "op": "prepare_exec",
  "kind": "argv",
  "reason": "Check the status of the terminal",
  "argv": ["uptime"],
  "timeout": 15
}
```

The bridge returns an `id`, `digest`, and `approval_to_run` such as
`EXECUTE:<digest-prefix>`; ChatGPT should show the exact command and ask the
user whether to run **that specific command**. If the user clearly agrees,
submit once:

```json
{
  "op": "run_exec",
  "execution_id": "ACTUAL_PLAN_ID_FROM_PREPARE",
  "digest": "ACTUAL_FULL_PLAN_DIGEST",
  "approval": "ACTUAL_APPROVAL_TO_RUN"
}
```

Scripts are **not** automatically executed by `prepare_exec`. The execution
result contains return code, output, any truncation/timeout, and the final
state. `inspect_exec` can review an earlier plan by ID.

### Install from v3

Use an exact published commit and the same Advanced SSH & Web Terminal where
v3 was installed:

```sh
REF="FULL_PUBLISHED_V4_COMMIT_SHA"
curl -fsSL "https://raw.githubusercontent.com/petec999/home-iot-telemetry/$REF/home_assistant/maintenance_bridge/v4/install-v4.py" -o /tmp/install-ha-bridge-v4.py
python3 -I /tmp/install-ha-bridge-v4.py --self-test --apply --ref "$REF"
```

The installer checks all existing modules' SHA-256, downloads and verifies only
three new modules, backs up the old files, stops **only the verified bridge
runner**, replaces the modules and restarts the runner. It checks queue round
trips (preparation, inspection, a *documented harmless* Python `print(314159)`
smoke execution, replay refusal, and legacy v3 SHA-256 test). On a failure it
tries to restore the prior v3 modules and runner. It does **not** restart Core,
update Viomi or modify HA configuration. The harmless smoke execution is part
of the installation the user runs; it is not authorization for later scripts.

## Offline tests

From `home_assistant/maintenance_bridge/v4`:

```sh
python3 -m unittest discover -s . -p 'test_v4.py' -v
python3 -m unittest discover -s . -p 'test_install_v4.py' -v
```

The v3 regression tests should also pass with these updated `operations.py`
and `runner.py` files. Offline tests do not establish that the user's live
upgrade has been completed.
