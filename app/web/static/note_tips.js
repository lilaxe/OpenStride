// Explanatory sentences moved out of the page into an info bubble (ⓘ): the note element stays the one the
// tab scripts write to, hidden, and its text is mirrored into the bubble at each change.
// Anchor = an existing .info-bubble: the text is added as a section of that bubble (no second ⓘ).

const NOTE_TIPS = [
  // note id, element after which the ⓘ goes, bubble title, passage of the Help
  ["plan-setup-hint", "#plan-setup .plan-setup-head .section-label", "New plan", "pp-start"],
  ["vo2-sources", "#vo2-title-bubble", "Sources"],
  ["wk-basis-note", "#wk-basis", "Pace basis in use", "help-workouts-basis"],
  ["records-note", "#records-card .section-label", "Best times", "help-road-records"],
];

function noteTipInit([noteId, anchorSel, title, help]) {
  const note = document.getElementById(noteId);
  const anchor = document.querySelector(anchorSel);
  if (!note || !anchor) return;
  note.hidden = true;
  if (anchor.matches(".info-bubble")) {
    const sec = el("span", "ib-sec", title);
    const row = el("span", "ib-row");
    sec.dataset.ibKeep = row.dataset.ibKeep = ""; // your own values: shown on hover (tooltip.js ibSplit)
    anchor.append(sec, row);
    const syncSection = () => {
      const text = note.textContent.trim();
      row.textContent = text;
      sec.hidden = row.hidden = !text;
    };
    new MutationObserver(syncSection).observe(note, { childList: true, characterData: true, subtree: true });
    syncSection();
    return;
  }
  const info = el("span", "info note-tip", "ⓘ");
  info.tabIndex = 0;
  info.dataset.help = help;
  const bubble = el("span", "info-bubble");
  info.appendChild(bubble);
  if (anchor.matches("h2, h3, .section-label")) anchor.appendChild(info);
  else anchor.after(info);
  const sync = () => {
    const text = note.textContent.trim();
    bubble.replaceChildren(el("span", "ib-title", title), el("span", "ib-row", text));
    info.hidden = !text;
  };
  new MutationObserver(sync).observe(note, { childList: true, characterData: true, subtree: true });
  sync();
}

NOTE_TIPS.forEach(noteTipInit);

// labelled info chips ("ⓘ ACWR"): keep the pill frame (style.css .info-chip)
document.querySelectorAll(".info").forEach((i) => {
  const own = [...i.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent).join("").trim();
  if (own.length > 1) i.classList.add("info-chip");
});
