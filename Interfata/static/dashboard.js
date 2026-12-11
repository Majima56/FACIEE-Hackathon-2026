/* Live views read cached state only. Hidden tabs stop polling. */
(() => {
  "use strict";
  const toggle = document.getElementById("auto-update");
  const refresh = document.querySelector("[data-live-refresh]");
  const message = document.getElementById("transport-message");
  const cadence = document.getElementById("update-cadence");
  if (!refresh || !message) return;

  const readiness = document.querySelector("[data-system-readiness]");
  const checkButton = document.querySelector("[data-check-submit]");
  const enrollButton = document.querySelector("[data-enrollment-start]");
  const link = document.getElementById("link-status");
  let timer;
  let busy = false;

  function setText(selector, text, area = document) {
    const node = area.querySelector(selector);
    if (node && node.textContent !== text) node.textContent = text;
  }

  function showText(node, text) {
    if (!node) return;
    if (node.textContent !== text) node.textContent = text;
    node.hidden = !text;
  }

  function updateReadiness(stage, title, detail) {
    if (!readiness) return;
    readiness.dataset.stage = stage;
    setText("[data-readiness-title]", title, readiness);
    setText("[data-readiness-detail]", detail, readiness);
  }

  function markSnapshot(label) {
    for (const card of document.querySelectorAll("[data-card]")) {
      card.dataset.status = "stale";
      card.classList.remove("attention");
      setText('[data-field="status_label"]', label, card);
    }
  }

  function renderDeviceCheck(check) {
    if (!checkButton || !check) return;
    checkButton.disabled = !check.can_check;
    document.querySelector("[data-check-pending]").hidden = !check.pending;
    setText("[data-check-firmware]", check.firmware);
    setText("[data-check-operation]", check.operation);
    setText("[data-check-outcome]", check.outcome);
  }

  function renderEnrollment(enrollment) {
    if (!enrollButton || !enrollment) return;
    enrollButton.disabled = !enrollment.can_start;
    document.querySelector("[data-enrollment-cancel]").disabled = !enrollment.active;
    document.querySelector("[data-enrollment-hint]").hidden = enrollment.active || enrollment.can_start;
    const status = document.querySelector("[data-enrollment-status]");
    status.dataset.phase = enrollment.phase || "";
    setText("[data-enrollment-status]", enrollment.message);

    // Keep form drafts intact. The operator decides when to open the saved row.
    const card = document.querySelector("[data-enrollment-card]");
    const url = new URL(card.href);
    if (enrollment.card_id === null) {
      url.searchParams.delete("card");
      url.hash = "";
    } else {
      url.searchParams.set("card", enrollment.card_id);
      url.hash = `card-${enrollment.card_id}`;
    }
    card.href = url;
    card.hidden = enrollment.card_id === null;
  }

  function render(data) {
    const view = data.presentation;
    const system = data.system;
    updateReadiness(system.stage, system.title, system.detail);
    showText(document.querySelector("[data-packet-age]"), system.packet_age_label);
    for (const step of system.steps) {
      const row = document.querySelector(`[data-system-step="${step.id}"]`);
      if (row) {
        setText("[data-step-status]", step.status, row);
        setText("[data-step-detail]", step.detail, row);
      }
    }
    const firmwareHint = document.querySelector("[data-diagnostic-firmware]");
    if (firmwareHint) firmwareHint.hidden = !system.diagnostic_firmware;
    renderDeviceCheck(data.device_check);
    if (data.device_check) renderEnrollment(data.device_check.enrollment);

    for (const item of [...view.sensor_cards, ...view.vision_cards, ...(view.derived_cards || []),
                       ...(view.household_cards || [])]) {
      const card = document.querySelector(`[data-card="${item.id}"]`);
      if (!card) continue;
      card.dataset.status = item.status;
      card.classList.toggle("attention", Boolean(item.attention));
      for (const field of ["value", "unit", "detail", "status_label", "age"]) {
        setText(`[data-field="${field}"]`, item[field], card);
      }
    }
    if (link) {
      setText("#link-status", view.link_label);
      link.dataset.status = view.link_status;
    }
    showText(document.getElementById("sensor-message"), view.link_message || "");
    setText("#vision-status", view.vision_label);
    setText("#vision-source", view.vision_source);
    const time = document.getElementById("snapshot-time");
    if (time) {
      time.dateTime = view.generated_at;
      time.textContent = new Date(view.generated_at).toLocaleString(document.documentElement.lang);
    }
  }

  function schedule() {
    clearTimeout(timer);
    if ((!toggle || toggle.checked) && !document.hidden) timer = setTimeout(update, 1000);
  }

  async function update() {
    if (busy) return;
    clearTimeout(timer);
    busy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const language = document.documentElement.lang;
      const response = await fetch(`/api/state?lang=${language}`, { cache: "no-store", signal: controller.signal });
      if (response.status === 401) {
        window.location.href = `/login?lang=${language}`;
        return;
      }
      if (!response.ok) throw new Error("Dashboard unavailable");
      render(await response.json());
      showText(message, toggle && !toggle.checked ? message.dataset.paused : "");
    } catch (_) {
      markSnapshot(message.dataset.unavailable);
      updateReadiness("snapshot", message.dataset.offlineTitle, message.dataset.offlineDetail);
      setText("#link-status", message.dataset.unverified);
      if (link) link.dataset.status = "stale";
      setText("#vision-status", message.dataset.unverified);
      for (const row of document.querySelectorAll("[data-system-step]:not([data-system-step=caretaker])")) {
        setText("[data-step-status]", message.dataset.unverified, row);
      }
      showText(document.querySelector("[data-packet-age]"), "");
      if (checkButton) {
        checkButton.disabled = true;
        document.querySelector("[data-check-pending]").hidden = true;
        setText("[data-check-firmware]", message.dataset.unverified);
        setText("[data-check-operation]", message.dataset.unavailable);
        setText("[data-check-outcome]", "");
      }
      if (enrollButton) {
        enrollButton.disabled = true;
        document.querySelector("[data-enrollment-status]").dataset.phase = "";
        setText("[data-enrollment-status]", message.dataset.unverified);
      }
      showText(message, message.dataset.offline);
    } finally {
      clearTimeout(timeout);
      busy = false;
      schedule();
    }
  }

  refresh.addEventListener("click", event => {
    event.preventDefault();
    update();
  });
  if (toggle) {
    toggle.addEventListener("change", () => {
      cadence.textContent = toggle.checked ? message.dataset.automatic : message.dataset.manual;
      if (toggle.checked) update();
      else {
        clearTimeout(timer);
        markSnapshot(message.dataset.snapshot);
        showText(message, message.dataset.paused);
      }
    });
  }
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && (!toggle || toggle.checked)) update();
  });
  schedule();
})();
