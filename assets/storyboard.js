(() => {
  // Beat board: "Review" on a beat's graphic or AI still jumps to its card in the boards below.
  document.querySelectorAll("[data-graphics-open]").forEach((button) =>
    button.addEventListener("click", () => {
      const cards = [...document.querySelectorAll(".graphics-card")];
      const index = cards.findIndex((card) => card.dataset.occurrence === button.dataset.graphicsOpen);
      const piece = document.querySelector("[data-graphics-piece]");
      if (piece && index >= 0) {
        piece.value = String(index);
        piece.dispatchEvent(new Event("change"));
      }
      (cards[index] || document.querySelector(".graphics-board"))?.scrollIntoView({ block: "start" });
    }),
  );
  // Beat graphics preview silently on hover; "Review" opens the full card with sound and versions.
  document.querySelectorAll("video[data-hover-play]").forEach((video) => {
    const tile = video.closest("figure") || video;
    tile.addEventListener("pointerenter", () => video.play().catch(() => {}));
    tile.addEventListener("pointerleave", () => video.pause());
  });
  document.querySelectorAll("[data-ai-open]").forEach((button) =>
    button.addEventListener("click", () => document.querySelector(".ai-board")?.scrollIntoView({ block: "start" })),
  );
  const templates = [...document.querySelectorAll("template[data-shot]")];
  const select = document.getElementById("select"),
    viewer = document.getElementById("viewer"),
    previousButton = document.getElementById("prev"),
    nextButton = document.getElementById("next"),
    dialog = document.getElementById("shot-dialog");
  if (!templates.length) return;
  dialog?.querySelector("[data-close-dialog]")?.addEventListener("click", () => dialog.close());
  dialog?.addEventListener("close", () =>
    dialog.querySelectorAll("video, audio").forEach((media) => media.pause()),
  );
  // Open on the first frame that has a real preview (issue #16, finding 3).
  const firstPreview = templates.findIndex((t) => t.dataset.preview === "1");
  let index = firstPreview >= 0 ? firstPreview : 0,
    mode = "side";
  // Inline icons: the page is one offline file, so there is no sprite or icon font.
  const icon = (path) => '<svg class="icon" aria-hidden="true" viewBox="0 0 16 16"><path d="' + path + '" fill="currentColor"/></svg>';
  const PLAY_LABEL = icon("M5 3.5v9l7.5-4.5z") + " Play clip",
    STOP_LABEL = icon("M4 4h8v8H4z") + " Stop clip";
  function stop() {}
  function wire() {
    viewer.querySelectorAll("[data-gif]").forEach((button) =>
      button.addEventListener("click", () => {
        const playing = button.getAttribute("aria-pressed") === "true";
        button.querySelector("img").src = playing
          ? button.dataset.poster
          : button.dataset.gif;
        button.setAttribute("aria-pressed", String(!playing));
        const label = button.querySelector("span");
        if (label) label.innerHTML = playing ? PLAY_LABEL : STOP_LABEL;
      }),
    );
  }
  function render() {
    stop();
    const t = templates[index];
    viewer.replaceChildren(t.content.cloneNode(true));
    viewer.querySelector(".presenter").hidden = mode === "material";
    viewer.classList.toggle("single", mode === "material");
    const caption = viewer.querySelector(":scope > .caption-content");
    const captionBox = document.getElementById("caption");
    if (caption) {
      const material = viewer.querySelector(".material");
      if (document.body.classList.contains("film-board") || viewer.querySelector(".review-panel"))
        material.insertBefore(caption, viewer.querySelector(".review-panel"));
      else captionBox.replaceChildren(caption);
    } else captionBox.replaceChildren();
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches)
      viewer.querySelectorAll("[data-gif]").forEach((button) => {
        const img = button.querySelector("img");
        img.loading = "eager";
        img.src = button.dataset.gif;
        button.setAttribute("aria-pressed", "true");
        const label = button.querySelector("span");
        if (label) label.innerHTML = STOP_LABEL;
      });
    select.value = String(index);
    // Review remounts this same toolbar after replacing the viewer's children.
    previousButton.disabled = index === 0;
    nextButton.disabled = index === templates.length - 1;
    document.getElementById("position").textContent =
      `${String(index + 1).padStart(2, "0")} / ${String(templates.length).padStart(2, "0")}`;
    document
      .querySelectorAll("[data-index]")
      .forEach((b) =>
        b.setAttribute(
          "aria-current",
          String(Number(b.dataset.index) === index),
        ),
      );
    wire();
  }
  function go(next) {
    index = Math.max(0, Math.min(templates.length - 1, next));
    render();
    if (dialog && !dialog.open) dialog.showModal();
    window.dispatchEvent(new CustomEvent("getbrolls:navigate", { detail: { index } }));
  }
  window.getbrollsGo = go;
  select.addEventListener("change", () => go(Number(select.value)));
  previousButton.onclick = () => go(index - 1);
  nextButton.onclick = () => go(index + 1);
  document.querySelectorAll("[data-index]").forEach(
    (b) =>
      (b.onclick = () => {
        go(Number(b.dataset.index));
        if (!dialog) document.getElementById("viewer").scrollIntoView({ block: "start" });
        select.focus({ preventScroll: true });
      }),
  );
  document.querySelectorAll("[data-mode]").forEach(
    (b) =>
      (b.onclick = () => {
        mode = b.dataset.mode;
        document
          .querySelectorAll("[data-mode]")
          .forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        render();
      }),
  );
  document.addEventListener("keydown", (e) => {
    if (
      /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) ||
      e.altKey ||
      e.ctrlKey ||
      e.metaKey ||
      (dialog && !dialog.open)
    )
      return;
    if (e.key === "ArrowRight") {
      e.preventDefault();
      go(index + 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      go(index - 1);
    }
  });
  window.addEventListener("pagehide", stop);
  render();
})();
