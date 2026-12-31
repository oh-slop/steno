// ==UserScript==
// @name         Typey Type hints to Plover
// @namespace    plover-svg-visualizer
// @version      1.3
// @description  Mirrors Typey Type's stroke hint to Plover's SVG layout display, and lets you repeat the last word for practice
// @match        https://didoesdigital.com/typey-type*
// @grant        GM_xmlhttpRequest
// @connect      plover.localhost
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
