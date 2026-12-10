/* Read cached state only. One in-flight request; hidden tabs stop polling. */
(() => {
  "use strict";
  const toggle = document.getElementById("auto-update");
  const refresh = document.getElementById("refresh");
  const message = document.getElementById("transport-message");
  const cadence = document.getElementById("update-cadence");
  let timer;
  let busy = false;

  function notice(text) {
    if (message.textContent !== text) message.textContent = text;
    message.hidden = !text;
  }

  function markSnapshot(label) {
    document.querySelectorAll("[data-card]").forEach(card => {
      card.dataset.status = "stale";
      card.classList.remove("attention");
      card.querySelector('[data-field="status_label"]').textContent = label;
    });
  }

  function render(view, system) {
    const readiness = document.querySelector('[data-system-readiness]');
    if (readiness && system) {
      readiness.dataset.stage = system.stage;
      readiness.querySelector('[data-readiness-title]').textContent = system.title;
      readiness.querySelector('[data-readiness-detail]').textContent = system.detail;
    }
    for (const item of [...view.sensor_cards, ...view.vision_cards, ...(view.derived_cards || [])]) {
      const card = document.querySelector(`[data-card="${item.id}"]`);
      if (!card) continue;
      card.dataset.status = item.status;
      card.classList.toggle("attention", Boolean(item.attention));
      for (const field of ["value", "detail", "status_label", "age"]) {
        card.querySelector(`[data-field="${field}"]`).textContent = item[field];
      }
    }
    const link = document.getElementById("link-status");
    link.textContent = view.link_label;
    link.dataset.status = view.link_status;
    const sensorMessage = document.getElementById('sensor-message');
    sensorMessage.textContent = view.link_message || '';
    sensorMessage.hidden = !view.link_message;
    document.getElementById("vision-status").textContent = view.vision_label;
    document.getElementById("vision-source").textContent = view.vision_source;
    const time = document.getElementById("snapshot-time");
    time.dateTime = view.generated_at;
    time.textContent = new Date(view.generated_at).toLocaleString();
  }

  function schedule() {
    clearTimeout(timer);
    if (toggle.checked && !document.hidden) timer = setTimeout(update, 1000);
  }

  async function update() {
    if (busy) return;
    clearTimeout(timer);
    busy = true;
    refresh.disabled = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch("/api/state", { cache: "no-store", signal: controller.signal });
      if (response.status === 401) { window.location.href = "/login"; return; }
      if (!response.ok) throw new Error("Dashboard unavailable");
      const data = await response.json();
      render(data.presentation, data.system);
      notice(toggle.checked ? "" : "Updates paused. Readings are a snapshot; use Refresh now to update.");
    } catch (_) {
      markSnapshot("Update unavailable");
      const readiness = document.querySelector('[data-system-readiness]');
      if (readiness) {
        readiness.dataset.stage = 'snapshot';
        readiness.querySelector('[data-readiness-title]').textContent = 'Dashboard updates are unavailable';
        readiness.querySelector('[data-readiness-detail]').textContent = 'Displayed values are an older snapshot. Their current state is unknown.';
      }
      document.getElementById("link-status").textContent = "Unverified";
      document.getElementById("link-status").dataset.status = "stale";
      document.getElementById("vision-status").textContent = "Unverified";
      notice("Cannot reach the dashboard. Displayed values are an older snapshot; their current state is unknown.");
    } finally {
      clearTimeout(timeout);
      busy = false;
      refresh.disabled = false;
      schedule();
    }
  }

  refresh.addEventListener("click", update);
  toggle.addEventListener("change", () => {
    cadence.textContent = toggle.checked ? "About every second" : "Manual refresh";
    if (toggle.checked) update();
    else {
      clearTimeout(timer);
      markSnapshot("Snapshot");
      notice("Updates paused. Readings are a snapshot; use Refresh now to update.");
    }
  });
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && toggle.checked) update();
  });
  schedule();
})();
