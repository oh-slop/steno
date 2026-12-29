// ==UserScript==
// @name         Typey Type hints to Plover
// @namespace    plover-georgi-incremental
// @version      1.1
// @description  Mirrors Typey Type's stroke hint to Plover's SVG layout display
// @match        https://didoesdigital.com/typey-type*
// @grant        GM_xmlhttpRequest
// @connect      plover.localhost
// @noframes
// ==/UserScript==

(function () {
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
    const hint = currentHint();
    if (busy || hint === sent) return;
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
      if (value !== null || currentHint() !== hint) sync();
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
})();
