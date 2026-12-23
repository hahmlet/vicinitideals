// Stand-in for Factory-Sim's viewer, for tests of the page round it: fetches the home as the real
// one does and writes a line of plain text about it. On a page that says where notes go it also has
// a small feedback box, with the real one's words on its buttons and its way of sending.
document.querySelectorAll("[data-hv-data]").forEach(async (box) => {
  const answer = await fetch(box.dataset.hvData, { headers: { Accept: "application/json" }, cache: "no-cache" });
  const home = answer.ok ? await answer.json() : null;
  box.textContent = home ? `Stand-in viewer: ${home.scene.parts.length} parts, ${home.sizes.length} size(s)` : `Stand-in viewer: ${answer.status}`;
  if (home && box.dataset.hvSend) feedback(box, home);
});

function feedback(box, home) {
  const add = (tag, words, parent) => {
    const el = document.createElement(tag);
    el.textContent = words;
    parent.append(el);
    return el;
  };
  const open = add("button", "Feedback", box), form = add("div", "", box);
  form.hidden = true;
  open.onclick = () => { form.hidden = false; };
  const words = add("textarea", "", form), snap = add("button", "Take screenshot", form), send = add("button", "Send", form);
  const thumbs = add("div", "", form), said = add("p", "", form), pictures = [];
  words.setAttribute("aria-label", "Your feedback");

  snap.onclick = async () => {
    const page = Object.assign(document.createElement("canvas"), { width: 640, height: 400 }), pen = page.getContext("2d");
    pen.fillStyle = "#e8eef4";
    pen.fillRect(0, 0, 640, 400);
    home.scene.parts.slice(0, 40).forEach((_, i) => {
      pen.fillStyle = `hsl(${i * 9} 60% 45%)`;
      pen.fillRect(20 + (i % 10) * 60, 40 + Math.floor(i / 10) * 85, 50, 70);
    });
    const data = page.toDataURL("image/jpeg", 0.9).split(",")[1];
    const raw = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
    pictures.push({ type: "image/jpeg", width: 640, height: 400, bytes: raw.length, data, settings: settings(home) });
    // drawn as the real box draws it, with no blob: or data: address for the page's policy to stop
    const small = add("canvas", "", thumbs), bits = await createImageBitmap(new Blob([raw], { type: "image/jpeg" }));
    Object.assign(small, { width: 96, height: 60 }).getContext("2d").drawImage(bits, 0, 0, 96, 60);
    small.setAttribute("role", "img");
    small.setAttribute("aria-label", `Screenshot, ${Math.ceil(raw.length / 1000)} KB`);
    said.textContent = "Screenshot added.";
  };

  send.onclick = async () => {
    const id = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
    const answer = await fetch(box.dataset.hvSend, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF-Token": box.dataset.hvToken },
      body: JSON.stringify({ format: 1, kind: "home-viewer-note", id, text: words.value, settings: settings(home), pictures }),
    });
    const reply = await answer.json();
    said.textContent = answer.ok && reply.ok === true ? "Sent." : `Not sent. ${reply.why || answer.status}`;
  };
}

function settings(home) {
  const { homes, width, depth, own } = home.scene.outside;
  return {
    design_key: home.design_key, source_commit: home.source_commit, data_date: home.date, size: home.size,
    outside: { homes, width, depth, own }, framing: { width: home.scene.width, depth: home.scene.depth },
    home: "middle", view: "whole", lens: "depth",
    camera: { at: [0, 0, 500], to: [0, 0, 0], direction: [0, 0, -1], distance: 500, tall: 300, angle: 38 },
    walk: null, look: null, layers: Object.fromEntries(home.common.layers.map((l) => [l.key, true])),
    names: true, theme: "light", part: null, card: null, measure: { on: false, points: [] },
    window: { width: innerWidth, height: innerHeight, stage_width: innerWidth, stage_height: innerHeight, pixel_ratio: devicePixelRatio },
    time: new Date().toISOString(),
  };
}
