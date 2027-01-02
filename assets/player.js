(() => {
  "use strict";
  // Chapter player: the voice of the chapter with the planned pictures under it, in script order.
  const root = document.querySelector("[data-chapter-player]");
  const source = document.getElementById("chapter-player-data");
  if (!root || !source) return;
  const all = JSON.parse(source.textContent);
  const find = (name) => root.querySelector(`[data-player-${name}]`);
  const stage = find("stage"), card = find("card"), voice = find("voice"), play = find("play");
  const line = find("line"), why = find("why"), grade = find("grade"), options = find("options"), strip = find("strip");
  const chapter = find("chapter"), clock = find("clock"), summary = find("summary");
  const screens = [...stage.querySelectorAll("video")];
  const shown = new Map(); // Place id -> the option on screen; the choice itself lives in the decisions.
  let places = [], current = 0, playing = false, second = 0, last = 0, front = 0;

  const choice = () => window.GETBROLLS_CHOICE;
  const chosen = (place) => place.options.findIndex((o) => choice()?.isChosen(o.index));
  const option = (place) => {
    const picked = shown.get(place.id) ?? Math.max(0, chosen(place));
    return place.options[picked] ? picked : 0;
  };
  const picture = (place) => {
    if (!place) return null;
    // A scene shows a quotation at its source; its options stay one click away.
    if (place.graphic && !shown.has(place.id)) return { src: place.graphic, from: place.graphic_from, sound: place.graphic_sound };
    if (place.kind === "graphics") return null;
    const found = place.options[option(place)];
    return found?.src ? { src: found.src, from: 0 } : null;
  };
  const time = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  function load(screen, wanted) {
    if (screen.dataset.src !== wanted.src) {
      screen.dataset.src = wanted.src;
      screen.src = wanted.src;
    }
  }
  function showPicture() {
    const place = places[current], wanted = picture(place), next = picture(places[current + 1]);
    card.hidden = !!wanted;
    card.dataset.kind = place.kind;
    const empty = { graphics: "Graphic to be made", document: "Original page to be shown" };
    card.querySelector("strong").textContent = empty[place.kind] || "No picture yet";
    card.querySelector("span").textContent = place.why;
    if (wanted) {
      if (screens[front].dataset.src !== wanted.src) front = 1 - front;
      load(screens[front], wanted);
    }
    screens.forEach((screen, i) => {
      screen.hidden = !wanted || i !== front;
      screen.muted = screen.hidden || !wanted.sound;
      if (screen.hidden) screen.pause();
    });
    if (next && next.src !== wanted?.src) load(screens[1 - front], next);
    follow(true);
  }
  // Keep the picture on the same second as the voice.
  function follow(force) {
    const place = places[current], wanted = picture(place), screen = screens[front];
    if (!wanted) return;
    const target = second - place.start + wanted.from;
    if (force || Math.abs(screen.currentTime - target) > 0.35) {
      if (!(screen.ended && target > screen.duration)) screen.currentTime = Math.max(0, target);
    }
    if (playing && screen.paused && !screen.ended) screen.play().catch(() => {});
    if (!playing) screen.pause();
  }
  function facts(o) {
    const parts = [`${o.seconds.toFixed(1)} s`];
    if (o.short) parts.push("shorter than the line");
    if (o.text_over) parts.push("text on picture");
    if (!o.filmed) parts.push("computer animation");
    if (o.fits === "weak") parts.push("only related");
    parts.push(o.source || "unknown publisher", o.free ? "free licence" : "no free licence");
    if (o.height) parts.push(`${o.height}p`);
    return parts.join(" · ");
  }
  function paintOptions() {
    const place = places[current], picked = option(place), decided = chosen(place);
    options.replaceChildren(
      ...place.options.map((o, i) => {
        const tile = document.createElement("div");
        tile.className = "player-option";
        tile.setAttribute("aria-current", String(i === picked));
        const look = document.createElement("button");
        look.type = "button";
        look.className = "player-look";
        look.title = `Show option ${i + 1} in the player (key ${i + 1})`;
        const image = document.createElement("img");
        if (o.poster) image.src = o.poster;
        image.alt = "";
        look.append(image);
        const title = document.createElement("strong");
        title.textContent = `${i + 1}. ${o.title}`;
        const words = document.createElement("span");
        const note = document.createElement("span");
        note.textContent = o.note;
        const small = document.createElement("span");
        small.textContent = facts(o);
        words.append(title, note, small);
        look.append(words);
        look.onclick = () => show(i);
        const actions = document.createElement("div");
        const take = document.createElement("button");
        take.type = "button";
        take.className = "approve";
        take.setAttribute("aria-pressed", String(i === decided));
        take.textContent = i === decided ? "Chosen" : "Choose";
        take.disabled = !choice();
        take.onclick = () => {
          show(i);
          choice().choose(o.index);
        };
        const open = document.createElement("button");
        open.type = "button";
        open.textContent = "Details";
        open.onclick = () => {
          pause();
          document.querySelector(`.shot[data-index="${o.index}"], .more-row[data-index="${o.index}"]`)?.click();
        };
        actions.append(take, open);
        tile.append(look, actions);
        return tile;
      }),
    );
  }
  function paintStrip() {
    [...strip.children].forEach((mark, i) => {
      const place = places[i];
      mark.setAttribute("aria-current", String(i === current));
      mark.dataset.grade = place.grade;
      mark.dataset.state = place.options.length ? (chosen(place) >= 0 ? "chosen" : "open") : place.graphic ? "chosen" : "none";
    });
    const footage = places.filter((p) => p.options.length);
    const done = footage.filter((p) => chosen(p) >= 0).length;
    const graphics = places.filter((p) => p.kind === "graphics").length;
    const documents = places.filter((p) => p.kind === "document").length;
    const gaps = places.filter((p) => p.kind === "gap").length;
    const standIns = places.filter((p) => p.grade === "stand_in").length;
    summary.textContent = `${done} of ${footage.length} footage places chosen · ${graphics} graphics · ${documents} original pages · ${standIns} stand-ins · ${gaps} without a picture`;
  }
  function paint() {
    const place = places[current];
    line.textContent = place.line;
    // The picture was wished for before the search, so the page can say how close the found one comes.
    const standIn = place.grade === "stand_in";
    grade.hidden = !standIn && place.kind !== "gap";
    grade.textContent = standIn ? `Stand-in: ${place.why}` : "Nothing fitting was found";
    why.textContent = [
      `${place.kind === "graphics" && !standIn ? "The graphic shows" : "Wanted"}: ${place.shows}`,
      place.purpose && `Why here: ${place.purpose}`,
      place.missing && `Missing: ${place.missing}`,
    ]
      .filter(Boolean)
      .join(" · ");
    clock.textContent = `${current + 1} / ${places.length} · ${time(place.at)}`;
    paintOptions();
    paintStrip();
  }
  function show(i) {
    shown.set(places[current].id, i);
    paintOptions();
    showPicture();
  }
  function go(to, { restart = true } = {}) {
    const before = places[current];
    current = Math.min(places.length - 1, Math.max(0, to));
    const place = places[current];
    if (restart || before.beat !== place.beat) {
      second = place.start;
      if (place.audio) {
        if (voice.dataset.src !== place.audio) {
          voice.dataset.src = place.audio;
          voice.src = place.audio;
        }
        voice.currentTime = second;
      } else voice.pause();
    }
    if (playing && place.audio && voice.paused) voice.play().catch(pause);
    last = performance.now();
    paint();
    showPicture();
  }
  function tick(now) {
    if (!playing) return;
    const place = places[current];
    if (place.audio) {
      if (!voice.seeking) second = voice.ended ? place.start + place.seconds : voice.currentTime;
    } else second += (now - last) / 1000;
    last = now;
    if (second >= place.start + place.seconds - 0.02) {
      const next = places[current + 1];
      if (!next) return pause();
      // Inside a beat the voice runs on; a new beat has its own recording, played to its end first.
      if (next.beat === place.beat) go(current + 1, { restart: false });
      else if (!place.audio || voice.ended) go(current + 1);
    } else follow(false);
    requestAnimationFrame(tick);
  }
  function pause() {
    playing = false;
    voice.pause();
    screens.forEach((screen) => screen.pause());
    play.textContent = "Play";
  }
  function start() {
    playing = true;
    play.textContent = "Pause";
    last = performance.now();
    if (places[current].audio) voice.play().catch(pause);
    follow(false);
    requestAnimationFrame(tick);
  }
  function openChapter() {
    pause();
    places = all.filter((p) => p.chapter === chapter.value);
    let at = 0;
    for (const place of places) {
      place.at = at;
      at += place.seconds;
    }
    strip.replaceChildren(
      ...places.map((place, i) => {
        const mark = document.createElement("button");
        mark.type = "button";
        mark.dataset.kind = place.kind;
        mark.style.flexGrow = place.seconds;
        mark.title = place.line;
        const label = `Place ${i + 1}${place.grade === "stand_in" ? ", stand-in" : ""}`;
        mark.setAttribute("aria-label", `${label}: ${place.line}`);
        mark.onclick = () => go(i);
        return mark;
      }),
    );
    current = 0;
    go(0);
  }

  for (const name of new Set(all.map((p) => p.chapter))) chapter.append(new Option(name || "Script", name));
  chapter.onchange = openChapter;
  play.onclick = () => (playing ? pause() : start());
  find("back").onclick = () => go(current - 1);
  find("forward").onclick = () => go(current + 1);
  find("open").onclick = () => {
    const wanted = places.findIndex((p, i) => i > current && p.options.length && chosen(p) < 0);
    const first = places.findIndex((p) => p.options.length && chosen(p) < 0);
    if (wanted >= 0 || first >= 0) go(wanted >= 0 ? wanted : first);
  };
  root.addEventListener("keydown", (event) => {
    if (event.target.closest("select") || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === "ArrowLeft") go(current - 1);
    else if (event.key === "ArrowRight") go(current + 1);
    else if (event.key === " " && !event.target.closest("button")) play.click();
    else if (places[current].options[Number(event.key) - 1]) show(Number(event.key) - 1);
    else return;
    event.preventDefault();
  });
  if (choice())
    choice().changed = () => {
      paintOptions();
      paintStrip();
    };
  openChapter();
})();
