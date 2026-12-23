// Stand-in for Factory-Sim's viewer, for tests of the page round it: fetches the home as the real
// one does and writes a line of plain text about it.
document.querySelectorAll("[data-hv-data]").forEach(async (box) => {
  const answer = await fetch(box.dataset.hvData, { headers: { Accept: "application/json" }, cache: "no-cache" });
  const home = answer.ok ? await answer.json() : null;
  box.textContent = home ? `Stand-in viewer: ${home.scene.parts.length} parts, ${home.sizes.length} size(s)` : `Stand-in viewer: ${answer.status}`;
});
