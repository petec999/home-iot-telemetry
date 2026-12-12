/* Candidate: native HA language selector inside the existing Viomi volume panel.
 * Not installed. Never sends robot commands or calls HA services itself.
 * Requires reviewed integration into the existing card's hass setter,
 * retaining all current map/navigation logic.
 * Verified installed V4 baseline SHA-256:
 * d55bcc0a5544ceed57aac2a3b722a165329aa27eb177fcfb518a3c031b76a198
 * Public source identifies .volume > .controls > .voiceTest.
 * Preserve the old standalone selector until real browser verification.
 */

function viomiVoicePanelStatus(hass, now = Date.now()) {
  const states = hass?.states || {};
  const sensor = states["sensor.viomi_v8_local_voice_language"];
  const selector = states["select.viomi_v8_local_voice_language"];
  const script = states["script.viomi_voice_language_change"];
  const a = sensor?.attributes || {};
  const names = {pl:"Polski",en:"Angielski",zh:"Chiński",de:"Niemiecki",es:"Hiszpański",it:"Włoski",fr:"Francuski",ru:"Rosyjski",ko:"Koreański",th:"Tajski",zh_hk:"Kantoński"};
  const at = Date.parse(a.voice_sampled_at);
  const started = Date.parse(script?.attributes?.last_triggered);
  const fresh = Number.isFinite(at) && now >= at && now-at <= 360000 && typeof sensor?.state === "string" && !["unknown","unavailable",""].includes(sensor.state);
  const current = fresh ? "Aktualny język: " + (names[sensor.state] || sensor.state) + "." : "Brak świeżego odczytu języka.";
  if (script?.state === "on") {
    const newSample = fresh && Number.isFinite(started) && at >= started;
    const p = a.download_progress;
    const detail = newSample && a.voice_operation === "downloading" && Number.isInteger(p) && p >= 0 && p <= 100
      ? " Pobieranie: " + p + "%."
      : newSample && a.voice_operation === "installing" ? " Instalacja pakietu." : " Oczekiwanie na potwierdzenie robota.";
    return "Trwa zmiana języka…" + detail + " " + current;
  }
  if (fresh && ["downloading","installing"].includes(a.voice_operation)) return "Robot zmienia język. " + current;
  if (!selector || ["unknown","unavailable"].includes(selector.state)) return "Zmiana języka chwilowo niedostępna. " + current;
  return current;
}

async function viomiSyncVoicePanel(card, hass, getHelpers = () => window.loadCardHelpers()) {
  if (card?.cfg?.entity !== "vacuum.viomi_v8_local" || !card.shadowRoot) return;
  const root = card.shadowRoot;
  const button = root.querySelector(".volume .voiceTest");
  const controls = button?.closest(".controls");
  const section = button?.closest(".volume");
  if (!controls || !section || controls.parentElement !== section) return;
  let slot = section.querySelector(".viomiVoiceLanguageV1");
  if (!slot) {
    slot = document.createElement("div");
    slot.className = "viomiVoiceLanguageV1";
    const host = document.createElement("div");
    const status = document.createElement("div");
    status.className = "msg";
    status.setAttribute("role","status");
    slot.append(host,status);
    slot.__viomiVoicePanel = {host,status,pending:false,failed:false,child:null,hass:null};
    controls.insertAdjacentElement("afterend",slot);
  }
  const state = slot.__viomiVoicePanel;
  if (!state) return;
  state.hass = hass;
  const updateStatus = () => {
    state.status.textContent = viomiVoicePanelStatus(state.hass) +
      (state.failed ? " Nie udało się załadować listy. Użyj dotychczasowej karty języka." : "");
  };
  updateStatus();
  if (state.child) {
    state.child.hass = hass;
    return;
  }
  if (state.pending || state.failed || !hass?.states?.["select.viomi_v8_local_voice_language"]) return;
  state.pending = true;
  try {
    const helpers = await getHelpers();
    if (slot.parentElement !== section || !root.contains(slot)) return;
    const child = await helpers.createCardElement({
      type:"entities",
      show_header_toggle:false,
      entities:[{entity:"select.viomi_v8_local_voice_language",name:"Język komunikatów"}],
    });
    if (slot.parentElement !== section || !root.contains(slot)) return;
    child.hass = state.hass;
    state.host.append(child);
    state.child = child;
  } catch {
    state.failed = true;
    updateStatus();
  } finally {
    state.pending = false;
  }
}
