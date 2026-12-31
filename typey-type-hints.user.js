// ==UserScript==
// @name         Typey Type hints to Plover
// @namespace    plover-svg-visualizer
// @version      1.4
// @description  Mirrors Typey Type's stroke hint to Plover's SVG layout display, lets you repeat the last word for practice, and loads Lapwing's practice lessons
// @match        https://didoesdigital.com/typey-type*
// @grant        GM_xmlhttpRequest
// @connect      plover.localhost
// @inject-into  page
// @downloadURL  http://plover.localhost:7537/typey-type-hints.user.js
// @updateURL    http://plover.localhost:7537/typey-type-hints.user.js
// @noframes
// ==/UserScript==

const resendHint = (function () {
  "use strict";

  const HINT_URL = "http://plover.localhost:7537/hint";

  // The outline hinted on the page, like TAL/PUG, or "" if there's no hint.
  function currentHint() {
    // Lessons. While hidden, .stroke-tip has no aria-live, only "2 strokes
    // (hint?)". The list of other outlines is a .stroke-tip without it too.
    // Games always render the outline, and mark it aria-hidden until asked.
    const tip = document.querySelector(
      '.stroke-tip[aria-live], #hint pre[aria-hidden="false"]'
    );
    if (!tip) return "";
    // Diagrams: one per stroke. A stroke the layout can't draw has no name,
    // which leaves an empty stroke that Plover rejects.
    const boards = [...tip.querySelectorAll('svg g[id^="stenoboard-"]')];
    if (boards.length) {
      return boards.map((g) => g.id.slice("stenoboard-".length)).join("/");
    }
    const outline = tip.querySelector(".steno-stroke")?.textContent ?? "";
    return outline.trim().replaceAll(" ", "/");
  }

  let sent = ""; // what Plover shows, as far as we know; null if unsure
  let busy = false;
  let again = false; // send the hint even if Plover has it

  function post(hint, done) {
    GM_xmlhttpRequest({
      method: "POST",
      url: hint ? `${HINT_URL}?${encodeURIComponent(hint)}` : HINT_URL,
      anonymous: true,
      timeout: 5000,
      onload: (response) => done(response.status),
      onerror: () => done(0),
      ontimeout: () => done(0),
    });
  }

  // One request at a time, so that they can't arrive out of order.
  function sync() {
    if (busy) return;
    const hint = currentHint();
    const due = hint !== sent || (again && hint);
    again = false;
    if (!due) return;
    busy = true;
    post(hint, (status) => {
      if (status === 400 && hint) {
        // Not an outline in Plover's current system: don't leave the old hint up.
        console.warn(`Typey Type hints: Plover can't show ${hint}`);
        post("", () => settle(hint));
      } else {
        // After any other failure (display closed, Show Hints off), try again
        // when the page next changes, not in a loop.
        settle(status === 204 ? hint : null);
      }
    });
    function settle(value) {
      sent = value;
      busy = false;
      if (value !== null || again || currentHint() !== hint) sync();
    }
  }

  new MutationObserver(sync).observe(document.body, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["id", "aria-hidden", "aria-live"],
  });
  sync();

  // Leaving the site hides the hint too; coming back may restore the page.
  addEventListener("pagehide", () => {
    if (sent === "" && !busy) return;
    sent = null;
    post("", () => {});
  });
  addEventListener("pageshow", sync);

  // Start the outline over in Plover, forgetting the strokes since it was sent.
  return function () {
    again = true;
    sync();
  };
})();

// Practice: writing the word you just finished again, any number of times,
// doesn't get in the way of the next one. Typey Type never sees clean repeats.
(function () {
  "use strict";

  // Plover types a stroke one character at a time: wait this long (ms) for the
  // rest before deciding what it was.
  const SETTLE = 50;

  let held = null; // { box, value }: typed, but not shown to Typey Type yet
  let timer = 0;
  let passing = false;

  const isBox = (element) => element?.id === "your-typed-text";
  const low = (text) => text.toLowerCase();

  // The last word as it was typed, and the next one, with any spaces.
  const lastWord = () =>
    low(document.querySelector(".successfully-typed-text")?.textContent ?? "");
  const nextWord = () =>
    low(document.querySelector(".matched.steno-material")?.parentElement.textContent ?? "");

  // Past Typey Type's own (React's) value property, so it notices the change.
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
  const setValue = (box, value) => setter.call(box, value);

  // `text` without one repeat of the last word at its start, or null.
  function withoutRepeat(text) {
    const last = lastWord();
    const word = last.trim();
    const start = text.trimStart();
    if (!word || !low(start).startsWith(word)) return null;
    const rest = start.slice(word.length);
    if (last.endsWith(" ")) return rest.startsWith(" ") ? rest.slice(1) : null;
    return rest === "" || rest.startsWith(" ") ? rest : null;
  }

  function mayBeRepeat(text) {
    if (!text || !lastWord().trim() || low(text) === nextWord()) return false;
    return lastWord().trim().startsWith(low(text).trim()) || withoutRepeat(text) !== null;
  }

  const startsNext = (text) =>
    nextWord().startsWith(low(text)) || nextWord().startsWith(low(text).trimStart());

  function settle() {
    const { box, value } = held;
    held = null;
    if (!box.isConnected) return;
    let text = value;
    while (text && !startsNext(text)) {
      const rest = withoutRepeat(text);
      if (rest === null) break;
      text = rest;
    }
    if (box.value !== text) setValue(box, text);
    passing = true;
    box.dispatchEvent(new Event("input", { bubbles: true }));
    passing = false;
    // Plover took the repeat for a misstroke, and hints * to undo it.
    if (text !== value) resendHint();
  }

  // Typey Type may redraw the box without the held text: put it back.
  addEventListener("beforeinput", (event) => {
    if (held && event.target === held.box && held.box.value !== held.value) {
      setValue(held.box, held.value);
    }
  }, true);

  addEventListener("input", (event) => {
    if (passing || !isBox(event.target)) return;
    clearTimeout(timer);
    held = null;
    const value = event.target.value;
    if (!mayBeRepeat(value)) return;
    event.stopImmediatePropagation();
    held = { box: event.target, value };
    timer = setTimeout(settle, SETTLE);
  }, true);
})();

// Lapwing for Beginners' practice lessons, as custom lessons:
//   /lessons/custom#lapwing=6-test    loads practice/6-test.txt
//   ...#lapwing=5-cvc&alternate=TPKW,PLBG    only the words with these
//       consonants; "Sort: Random" makes the hands take turns changing them
const lapwing = (function () {
  "use strict";

  const ZIP_URL = "http://plover.localhost:7537/lapwing-practice.zip";
  const GAP = 8; // words before the same one may come back, if possible
  const MAX_CHANGES = 4; // words to add or remove for a valid order

  // { name: text } of the files in a zip.
  async function unzip(buffer) {
    const view = new DataView(buffer);
    const u16 = (at) => view.getUint16(at, true);
    const u32 = (at) => view.getUint32(at, true);
    const end = buffer.byteLength - 22; // of a zip without a comment
    if (end < 0 || u32(end) !== 0x06054b50) throw new Error("not a zip");
    const files = {};
    for (let i = u16(end + 10), at = u32(end + 16); i > 0; i--) {
      const name = new TextDecoder().decode(new Uint8Array(buffer, at + 46, u16(at + 28)));
      const local = u32(at + 42);
      const start = local + 30 + u16(local + 26) + u16(local + 28);
      let data = new Blob([new Uint8Array(buffer, start, u32(at + 20))]).stream();
      if (u16(at + 10) === 8) data = data.pipeThrough(new DecompressionStream("deflate-raw"));
      files[name] = await new Response(data).text();
      at += 46 + u16(at + 28) + u16(at + 30) + u16(at + 32);
    }
    return files;
  }

  const random = (list) => list[Math.floor(Math.random() * list.length)];
  function shuffled(list) {
    list = [...list];
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [list[i], list[j]] = [list[j], list[i]];
    }
    return list;
  }

  // "TPKW,PLBG" as a pattern for strokes: left consonants, vowels, right ones.
  function pattern(letters) {
    const sides = /^([#STKPWHR]+),([FRPBLGTSDZ]+)$/.exec(letters.toUpperCase());
    if (!sides) throw new Error(`alternate=${letters} isn't like TPKW,PLBG`);
    return new RegExp(`^([${sides[1]}]+)[AOEU]+([${sides[2]}]+)$`);
  }

  // Puts [{ left, right, ... }] in an order where the hands take turns: counting
  // from 0, odd words keep the left consonants and change the right, even ones
  // the other way round. Each word comes `times` times, or for as few words as
  // possible, once more or less. Returns null if there's no such order.
  //
  // Each word is an edge joining its left consonants to its right ones. An
  // order is then a path using every edge once, starting on the right side.
  function alternate(words, times) {
    let n = 0;
    while (!changesFor(words, times, n)) if (n++ >= MAX_CHANGES) return null;
    if (unpaired(words, times) > 2 + 2 * n) return null;
    // Few walks keep the whole gap, but they're quick. Short lists need less.
    for (let gap = GAP; gap >= 0; gap--) {
      for (let tries = 0; tries < 1000; tries++) {
        const { changes, starts } = changesFor(words, times, n);
        const all = words.flatMap((word) => Array(times).fill(word));
        for (const word of changes) {
          if (times > 1 && Math.random() < 0.5) all.splice(all.indexOf(word), 1);
          else all.push(word);
        }
        const order = walk(all, random(starts), gap);
        if (order) return order;
      }
    }
    return null;
  }

  // Within a path, each consonant's words come in pairs with different partners.
  // How many words are left over at least; the path has two ends for them, and
  // a word added or removed can settle two more.
  function unpaired(words, times) {
    let total = 0;
    for (const [side, other] of [["left", "right"], ["right", "left"]]) {
      for (const node of new Set(words.map((word) => word[side]))) {
        const partners = words.filter((word) => word[side] === node).map((word) => word[other]);
        const most = Math.max(...partners.map((p) => partners.filter((q) => q === p).length));
        total += Math.max(0, 2 * most - partners.length) * times;
      }
    }
    return total;
  }

  // `n` random words to add or remove (parity doesn't care which) so that a
  // path exists, and the right-hand consonants it could start from; or null.
  function changesFor(words, times, n) {
    const odd = new Set(); // consonants on an odd number of words
    const toggle = (word) => {
      for (const node of ["L" + word.left, "R" + word.right]) {
        if (!odd.delete(node)) odd.add(node);
      }
    };
    if (times % 2) words.forEach(toggle);
    const changes = new Set();
    // Only the path's ends may stay odd: lead each other one to another.
    function search(ends, left) {
      if (odd.size - 2 > 2 * left) return null;
      if (left === 0) {
        if (odd.size === 0) return [...new Set(words.map((word) => word.right))];
        const rights = [...odd].filter((node) => node[0] === "R");
        return odd.size === 2 && rights.length ? rights.map((node) => node.slice(1)) : null;
      }
      const node = shuffled(odd).find((node) => !ends.includes(node));
      if (!node) return null;
      for (const word of shuffled(words)) {
        if (changes.has(word) || ("L" + word.left !== node && "R" + word.right !== node)) continue;
        changes.add(word);
        toggle(word);
        const starts = search(ends, left - 1);
        if (starts) return starts;
        toggle(word);
        changes.delete(word);
      }
      return ends.length < 2 ? search([...ends, node], left) : null;
    }
    const starts = search([], n);
    return starts && { changes: [...changes], starts };
  }

  // One random walk; null if it gets stuck.
  function walk(words, right, gap) {
    const pools = new Map(); // left -> right -> words
    for (const word of shuffled(words)) {
      if (!pools.has(word.left)) pools.set(word.left, new Map());
      const row = pools.get(word.left);
      if (!row.has(word.right)) row.set(word.right, []);
      row.get(word.right).push(word);
    }
    const count = (pool, word) => pool.filter((other) => other === word).length;
    let left = null;
    const order = [];
    while (order.length < words.length) {
      const recent = gap ? order.slice(-gap) : [];
      const choices = []; // a pool as often as it has words
      const consider = (pool) => {
        if (pool?.some((word) => !recent.includes(word))) pool.forEach(() => choices.push(pool));
      };
      if (order.length % 2) {
        for (const [other, pool] of pools.get(left)) if (other !== right) consider(pool);
      } else {
        for (const [other, row] of pools) if (other !== left) consider(row.get(right));
      }
      if (!choices.length) return null;
      const pool = random(choices);
      // The word with most copies left, so that its repeats spread out.
      const word = pool.filter((word) => !recent.includes(word))
        .reduce((best, word) => (count(pool, word) > count(pool, best) ? word : best));
      pool.splice(pool.indexOf(word), 1);
      ({ left, right } = word);
      order.push(word);
    }
    return order;
  }

  // The lesson in the address, as { lesson, letters }, or null.
  function wanted() {
    const params = new URLSearchParams(location.hash.slice(1));
    const lesson = params.get("lapwing");
    return lesson && { lesson, letters: params.get("alternate") };
  }

  // Typey Type's App component, which keeps the lesson; nothing on the page or
  // in storage does.
  function findApp() {
    const root = document.getElementById("root") ?? {};
    const key = Object.keys(root).find((key) => key.startsWith("__reactContainer$"));
    const queue = [root[key]?.stateNode?.current];
    for (const fiber of queue) {
      if (!fiber) continue;
      if (fiber.stateNode?.createCustomLesson) return hook(fiber.stateNode);
      queue.push(fiber.child, fiber.sibling);
    }
    throw new Error("Typey Type has changed: can't load lessons into it");
  }

  // Lets us reorder the lesson whenever Typey Type starts it over.
  const hooked = new WeakSet();
  function hook(app) {
    if (hooked.has(app)) return app;
    hooked.add(app);
    const { setupLesson, setState } = app;
    app.setupLesson = function (props) {
      app.setState = function (state, ...rest) {
        const revising = props?.revisionMode ?? app.props.revisionMode;
        if (state?.lesson && !revising) reorder(state, app.props.userSettings);
        return setState.call(app, state, ...rest);
      };
      try {
        return setupLesson.call(app, props);
      } finally {
        delete app.setState;
      }
    };
    return app;
  }

  // Typey Type has chosen the words, put them in random order, and repeated
  // them all: do the last two our way.
  function reorder({ lesson }, { sortOrder, repetitions }) {
    const letters = wanted()?.letters;
    if (!letters || sortOrder !== "sortRandom" || !isCustom(lesson)) return;
    const times = Math.min(Math.max(repetitions, 1), 30); // as Typey Type does
    const unique = lesson.presentedMaterial.slice(0, lesson.presentedMaterial.length / times);
    try {
      const strokes = pattern(letters);
      const words = unique.map((item) => {
        const [, left, right] = strokes.exec(item.stroke) ?? [];
        return { item, left, right };
      });
      if (!words.length || !words.every((word) => word.left)) return; // not our lesson
      const order = alternate(words, times);
      if (!order) throw new Error("these words can't alternate: their order is only random");
      lesson.presentedMaterial = order.map((word) => ({ ...word.item }));
      const { constructor: Zipper } = lesson.newPresentedMaterial;
      lesson.newPresentedMaterial = new Zipper(lesson.presentedMaterial.slice());
      say("");
    } catch (error) {
      say(error.message);
    }
  }

  const isCustom = (lesson) => /\/lessons\/custom$/.test(lesson?.path);

  let lessons = null; // a promise of { name: text }
  function fetchLessons() {
    lessons ??= new Promise((done, failed) => {
      const unreachable = () => failed(new Error("Open Plover's stroke display to get the lessons."));
      GM_xmlhttpRequest({
        method: "GET",
        url: ZIP_URL,
        responseType: "arraybuffer",
        anonymous: true,
        timeout: 5000,
        onload: ({ status, response }) =>
          status === 200 ? done(unzip(response))
            : failed(new Error(`Plover has no lessons to send (${status}).`)),
        onerror: unreachable,
        ontimeout: unreachable,
      });
    }).then((files) => Object.fromEntries(
      Object.entries(files).map(([name, text]) => [name.replace(/\.txt$/, ""), text])
    ));
    lessons.catch(() => (lessons = null)); // try again next time
    return lessons;
  }

  let loadedLetters = null;
  async function load() {
    const want = wanted();
    const all = await fetchLessons();
    list(Object.keys(all));
    // When the page has just opened, Typey Type is yet to start its own lesson.
    await new Promise((done) => setTimeout(done, 50));
    if (!want || !link() || JSON.stringify(want) !== JSON.stringify(wanted())) return;
    let text = Object.hasOwn(all, want.lesson) ? all[want.lesson] : null;
    if (text === null) throw new Error(`There's no lesson ${want.lesson}.`);
    if (want.letters) {
      const strokes = pattern(want.letters);
      text = text.split("\n").filter((line) => strokes.test(line.split("\t")[1])).join("\n");
      if (!text) throw new Error(`${want.lesson} has no words for ${want.letters}.`);
    }
    const app = findApp();
    if (app.state.customLessonMaterial === text && isCustom(app.state.lesson) &&
        loadedLetters === want.letters) return;
    loadedLetters = want.letters;
    say("");
    app.createCustomLesson({ target: { value: text } }); // as if typed in the setup page
    details.open = false;
    setTimeout(() => document.getElementById("your-typed-text")?.focus());
  }
  const update = () => load().catch((error) => say(error.message));

  // The menu next to "Edit custom lesson".
  const link = () =>
    [...document.querySelectorAll('a[href$="/lessons/custom/setup"]')]
      .find((a) => a.textContent.trim() === "Edit custom lesson");
  const details = document.createElement("details");
  details.id = "lapwing-lessons";
  details.className = "mr1";
  details.innerHTML = `
    <style>
      #lapwing-lessons { position: relative; }
      #lapwing-lessons summary { cursor: pointer; display: list-item; }
      #lapwing-lessons > div {
        position: absolute; z-index: 10; top: 100%; right: 0; margin-top: 4px;
        width: min(36rem, 90vw); max-height: 70vh; overflow: auto; padding: 12px;
        background: #fff; color: #222; border-radius: 4px; box-shadow: 0 2px 12px #0006;
      }
      #lapwing-lessons ul { list-style: none; margin: 0; padding: 0; }
      #lapwing-lessons li { display: flex; flex-wrap: wrap; gap: 4px; margin: 0 0 6px; }
      #lapwing-lessons li a {
        padding: 2px 8px; border: 1px solid #8a7fa8; border-radius: 4px;
        background: #f4f1fa; color: #3a2a63; text-decoration: none; line-height: 1.6;
      }
      #lapwing-lessons li a:hover, #lapwing-lessons li a:focus { background: #ddd3f2; }
      #lapwing-lessons li a[aria-current] { background: #3a2a63; color: #fff; }
      #lapwing-lessons p { margin: 0; } #lapwing-lessons p:empty { display: none; }
    </style>
    <summary class="link-button link-button-ghost">Lapwing lessons</summary>
    <div><p role="status"></p><ul></ul></div>`;
  const status = details.querySelector("p");
  const menu = details.querySelector("ul");

  function say(message) {
    status.textContent = message;
    if (message) details.open = true;
  }

  // A row of buttons for each chapter, its test last.
  function list(names) {
    const rows = new Map();
    const isTest = (name) => /-test$/.test(name);
    names.sort((a, b) => parseInt(a) - parseInt(b) || isTest(a) - isTest(b) || a.localeCompare(b));
    for (const name of names) {
      const chapter = parseInt(name);
      if (!rows.has(chapter)) rows.set(chapter, document.createElement("li"));
      const button = document.createElement("a");
      button.href = "#lapwing=" + encodeURIComponent(name);
      button.textContent = name;
      if (name === wanted()?.lesson) button.setAttribute("aria-current", "true");
      rows.get(chapter).append(button);
    }
    menu.replaceChildren(...rows.values());
  }

  details.addEventListener("toggle", () => {
    if (details.open && !lessons) update();
  });
  addEventListener("hashchange", () => {
    if (link()) update();
  });

  // Typey Type redraws the bar when a lesson ends or the page opens.
  function place() {
    const edit = link();
    if (!edit || edit.nextSibling === details) return;
    edit.after(details);
    if (wanted()) update();
  }
  new MutationObserver(place).observe(document.body, { subtree: true, childList: true });
  place();

  return { alternate, pattern, unzip };
})();
