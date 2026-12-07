#!/usr/bin/env python3
# Generated from archival-floor-advisory-ui.js (checked byte-for-byte in CI).
# Bundled .py because HA Maintenance Bridge v4 stages Python dependencies only.
# SPDX-License-Identifier: Apache-2.0
SOURCE_SHA256="bcf3f0a28de36bfb0efaa31c73ea98cee69d906cc29e5d6f2cdb3b2e679ca124"
FORMATTER_SOURCE=r"""/* Read-only Viomi archival floor advisory display formatter.
 *
 * Pure, framework-free helper. It CANNOT set Floor Control, navigate, restore,
 * issue device commands, fetch external services, or change any map. It only
 * formats a bounded and recent server-side report after strict validation.
 *
 * This is a future GUI building block, NOT an installed HA dashboard patch.
 */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else if (root) root.ViomiArchiveAdvisory = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const MAX_AGE_SECONDS = 180;
  const LABELS = Object.freeze({parter:"parter", pietro:"piętro"});
  const KEYS = ["same_map_id", "same_map_catalogue", "same_static_scheme_grid",
                "stable_scheme_sections_qualified"];

  function result(kind, title, detail) {
    return Object.freeze({
      kind, title, detail,
      archivalCandidate: kind === "candidate" ? title.replace("Archiwalny kandydat: ", "") : null,
      // Never ever derive device action eligibility from an archive observation.
      activeFloor: null, canNavigate: false, canRestore: false, canCleanRooms: false,
      activeFloorConfirmed: false, physicalFloorConfirmed: false,
    });
  }

  function unavailable(reason) {
    return result("unavailable", "Mapa niezatwierdzona",
                  reason || "Brak aktualnego, potwierdzonego odczytu archiwalnego.");
  }

  function validObject(x) {
    return x !== null && typeof x === "object" && !Array.isArray(x);
  }

  function format(report, nowSeconds) {
    // All rejection messages are constant: malformed source fields cannot
    // inject HTML, coordinates, names or strings into the rendered UI.
    if (!validObject(report) ||
        report.format !== "viomi-floor-archive-observation-v1" ||
        report.type !== "ARCHIVE_OBSERVATION_ONLY" ||
        report.outcome !== "completed" ||
        report.verified_archive_count !== 2 ||
        report.two_consistent_ssh_reads !== true ||
        report.private_raw_data_in_output !== false ||
        report.robot_commands !== 0 ||
        report.robot_file_writes !== 0 ||
        report.ha_config_writes !== 0 ||
        report.physical_floor_confirmed !== false ||
        report.active_floor_confirmation !== false ||
        report.navigation_authorized !== false ||
        report.restore_authorized !== false ||
        report.room_cleaning_authorized !== false) {
      return unavailable("Brak bezpiecznej weryfikacji archiwalnego kandydata.");
    }
    const when = report.observed_at_epoch;
    if (!Number.isSafeInteger(when) || !Number.isFinite(nowSeconds) ||
        nowSeconds < when || nowSeconds - when > MAX_AGE_SECONDS) {
      return unavailable("Archiwalna obserwacja jest nieaktualna. Wymaga nowego odczytu.");
    }
    const c = report.archive_content_candidate;
    const records = report.archived_floor_comparisons;
    const checkpoint = report.live_checkpoint;
    if ((c !== "parter" && c !== "pietro") ||
        !Array.isArray(records) || records.length !== 2 ||
        !validObject(checkpoint) ||
        checkpoint.checkpoint_qualified_for_navigation !== false ||
        !Number.isSafeInteger(checkpoint.scheme_vs_finished_changed_cells) ||
        checkpoint.scheme_vs_finished_changed_cells < 0 ||
        checkpoint.scheme_vs_finished_changed_cells > 2000000 ||
        (checkpoint.unfinished_pair_state !== "absent" &&
         checkpoint.unfinished_pair_state !== "complete_pair") ||
        !records.every(validObject) ||
        new Set(records.map(x=>x.floor)).size !== 2 ||
        !records.some(x=>x.floor === "parter") ||
        !records.some(x=>x.floor === "pietro")) {
      return unavailable("Brak jednoznacznego archiwalnego kandydata.");
    }
    const found = records.filter(x=>x.archive_content_candidate === true);
    if (found.length !== 1 || found[0].floor !== c ||
        KEYS.some(key=>found[0][key] !== true) ||
        records.some(x=>x.floor !== c &&
          (x.archive_content_candidate !== false ||
           KEYS.every(key=>x[key] === true)))) {
      return unavailable("Sprzeczny wynik porównania archiwów.");
    }
    const label = LABELS[c];
    const changed = checkpoint.scheme_vs_finished_changed_cells;
    const detail = changed > 0
      ? "Bieżąca mapa wymaga przeglądu: " +
        changed.toLocaleString("pl-PL") +
        " różniących się komórek SLAM. Sprzątanie pokoi nadal zablokowane."
      : "Zgodność bieżącej siatki nie jest zgodą na jazdę. Sprzątanie pokoi nadal zablokowane.";
    const output = result("candidate", "Archiwalny kandydat: " + label, detail);
    return Object.freeze({...output, archivalCandidate:c});
  }

  return Object.freeze({format, MAX_AGE_SECONDS});
});
"""
