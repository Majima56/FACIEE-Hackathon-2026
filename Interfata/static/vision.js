/* Caretaker live view: polls the newest analysed frame id and its markers, loads
   exactly that frame, then draws the markers in an SVG layer over it. Nothing is
   stored in the browser; polling stops while paused or when the tab is hidden. */
(() => {
  "use strict";
  const root = document.querySelector("[data-vision]");
  if (!root) return;
  const text = root.dataset;
  const frameBox = root.querySelector("[data-feed-frame]");
  const svg = root.querySelector("[data-feed-overlay]");
  const placeholder = root.querySelector("[data-feed-placeholder]");
  const badge = root.querySelector("[data-feed-badge]");
  const ageNode = root.querySelector("[data-feed-age]");
  const pause = document.querySelector("[data-feed-pause]");
  let image = root.querySelector("[data-feed-image]");
  let shown = null;
  let timer;
  let busy = false;
  let paused = false;
  const NS = "http://www.w3.org/2000/svg";
  const STALE_AFTER = 3;
  const HAND_LINKS = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10], [10, 11],
    [11, 12], [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17]];
  const BODY_LINKS = [[11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [11, 23], [12, 24], [23, 24],
    [23, 25], [25, 27], [24, 26], [26, 28], [0, 11], [0, 12]];

  function setText(node, value) {
    if (node && node.textContent !== value) node.textContent = value;
  }

  function setState(state, label) {
    frameBox.dataset.state = state;
    setText(badge, label);
  }

  function showPlaceholder(message) {
    setText(placeholder.lastChild, message);
    placeholder.hidden = false;
  }

  function el(name, attrs, parent) {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (parent) parent.appendChild(node);
    return node;
  }

  function label(group, x, y, value, size, kind) {
    const tag = el("g", { class: `mark-label label-${kind}` }, group);
    const width = value.length * size * .58 + size * .8;
    const top = Math.max(0, y - size * 1.5);
    el("rect", { x, y: top, width, height: size * 1.45, rx: size * .3 }, tag);
    el("text", { x: x + size * .4, y: top + size * 1.08, "font-size": size }, tag).textContent = value;
  }

  function skeleton(group, points, links, w, h, radius) {
    for (const [a, b] of links) {
      if (points[a] && points[b]) {
        el("line", { x1: points[a][0] * w, y1: points[a][1] * h, x2: points[b][0] * w, y2: points[b][1] * h }, group);
      }
    }
    for (const point of points) {
      if (point) el("circle", { cx: point[0] * w, cy: point[1] * h, r: radius }, group);
    }
  }

  function box(group, b, w, h, extra = {}) {
    if (!b) return null;
    return el("rect", { x: b[0] * w, y: b[1] * h, width: (b[2] - b[0]) * w, height: (b[3] - b[1]) * h, ...extra }, group);
  }

  function draw(frame, w, h) {
    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    const size = Math.max(11, w / 54);
    const radius = Math.max(2, w / 200);
    const people = el("g", { class: "layer layer-people" }, svg);
    const falls = el("g", { class: "layer layer-fall" }, svg);
    const hands = el("g", { class: "layer layer-hands" }, svg);
    frame.people.forEach((person, index) => {
      skeleton(people, person.points, BODY_LINKS, w, h, radius);
      if (person.box) {
        box(people, person.box, w, h, { class: "person-box" });
        label(people, person.box[0] * w, person.box[1] * h, `${text.person} ${index + 1}`, size, "people");
      }
      if (person.fall === true && person.box) {
        box(falls, person.box, w, h, { class: "fall-box" });
        label(falls, person.box[0] * w, person.box[3] * h + size * 1.5, text.possibleFall, size, "fall");
      }
    });
    if (frame.fall === true && !frame.people.some(person => person.fall === true)) {
      label(falls, size * .6, size * 2, text.fallOffscreen, size, "fall");
    }
    for (const hand of frame.hands) {
      skeleton(hands, hand.points, HAND_LINKS, w, h, radius);
      if (hand.box) {
        const pad = .02;
        box(hands, [hand.box[0] - pad, hand.box[1] - pad, hand.box[2] + pad, hand.box[3] + pad], w, h, { class: "hand-box" });
        label(hands, (hand.box[0] - pad) * w, (hand.box[1] - pad) * h,
          `${hand.label} ${Math.round(hand.confidence * 100)}%`, size, "hands");
      }
    }
  }

  function renderCards(data) {
    for (const item of data.cards) {
      const card = document.querySelector(`[data-card="${item.id}"]`);
      if (!card) continue;
      card.dataset.status = item.status;
      card.classList.toggle("attention", Boolean(item.attention));
      for (const field of ["value", "unit", "detail", "status_label", "age"]) {
        setText(card.querySelector(`[data-field="${field}"]`), item[field]);
      }
    }
    setText(document.getElementById("vision-status"), data.vision_label);
    setText(document.getElementById("vision-source"), data.vision_source);
  }

  function showFrame(frame) {
    const next = new Image();
    next.className = image.className;
    next.alt = image.alt;
    next.dataset.feedImage = "";
    next.onload = () => {
      if (paused) return;
      image.replaceWith(next);
      image = next;
      shown = frame.sequence;
      placeholder.hidden = true;
      draw(frame, next.naturalWidth, next.naturalHeight);
      freshness(frame);
    };
    next.src = frame.url;
  }

  function freshness(frame) {
    const stale = frame.age_seconds > STALE_AFTER;
    setState(stale ? "stale" : "live", stale ? text.stale : text.live);
    setText(ageNode, text.age.replace("{seconds}", frame.age_seconds.toFixed(1)));
  }

  function schedule(delay) {
    clearTimeout(timer);
    if (!paused && !document.hidden) timer = setTimeout(poll, delay);
  }

  async function poll() {
    if (busy) return;
    busy = true;
    let delay = 350;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch(root.dataset.liveUrl, { cache: "no-store", signal: controller.signal });
      if (response.status === 401) {
        window.location.href = root.dataset.loginUrl;
        return;
      }
      if (!response.ok) throw new Error("live view unavailable");
      const data = await response.json();
      renderCards(data);
      if (!data.camera || !data.frame) {
        delay = 1000;
        if (shown === null) {
          showPlaceholder(data.camera ? text.waiting : text.noCamera);
          setState("waiting", data.camera ? text.waiting : text.noCamera);
        } else {
          setState("stale", text.stale);
        }
      } else if (data.frame.sequence !== shown) {
        showFrame(data.frame);
      } else {
        freshness(data.frame);
      }
    } catch (_) {
      delay = 2000;
      setState("offline", text.offline);
    } finally {
      clearTimeout(timeout);
      busy = false;
      schedule(delay);
    }
  }

  for (const toggle of document.querySelectorAll("[data-marker-toggle]")) {
    const apply = () => frameBox.classList.toggle(`hide-${toggle.dataset.markerToggle}`, !toggle.checked);
    toggle.addEventListener("change", apply);
    apply();
  }
  pause.addEventListener("click", () => {
    paused = !paused;
    pause.textContent = paused ? pause.dataset.resume : pause.dataset.pause;
    pause.setAttribute("aria-pressed", String(paused));
    if (paused) {
      clearTimeout(timer);
      setState("paused", text.paused);
    } else {
      poll();
    }
  });
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && !paused) poll();
  });
  poll();
})();
