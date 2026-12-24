// Confirmation and message windows in the application style (.app-dialog, style.css), instead of the
// browser / system ones (confirm, alert). One <dialog> built on first use, reused afterwards.
//   if (!(await appConfirm("Delete this plan?", { title: "Delete", ok: "Delete", danger: true }))) return;
//   appAlert("Export not possible");

let appDialogBox = null;

function appDialogEnsure() {
  if (appDialogBox) return appDialogBox;
  const dialog = document.createElement("dialog");
  dialog.className = "app-dialog";
  const form = document.createElement("form");
  form.method = "dialog";
  const title = document.createElement("h3");
  const text = document.createElement("p");
  const actions = document.createElement("div");
  actions.className = "app-dialog-actions";
  const cancel = document.createElement("button");
  cancel.type = "submit";
  cancel.value = "cancel";
  cancel.className = "btn-ghost";
  const ok = document.createElement("button");
  ok.type = "submit";
  ok.value = "ok";
  const other = document.createElement("button");
  other.type = "submit";
  other.value = "other";
  other.className = "wk-danger";
  actions.append(cancel, other, ok);
  form.append(title, text, actions);
  dialog.appendChild(form);
  document.body.appendChild(dialog);
  appDialogBox = { dialog, title, text, cancel, other, ok };
  return appDialogBox;
}

// Resolves true on the confirm button, false on Cancel, Escape or a click outside the window; `other`: label of a
// second choice, resolves "other". One question at a time: another one (double click) is dropped, answered false.
function appDialogOpen(message, { title = "", ok = "OK", cancel = "Cancel", other = "", danger = false, alertOnly = false } = {}) {
  const box = appDialogEnsure();
  if (box.dialog.open) return Promise.resolve(false);
  box.title.textContent = title;
  box.title.hidden = !title;
  box.text.textContent = message;
  box.ok.textContent = ok;
  box.ok.classList.toggle("wk-danger", danger);
  box.cancel.textContent = cancel;
  box.cancel.hidden = alertOnly;
  box.other.textContent = other;
  box.other.hidden = !other;
  box.dialog.returnValue = "";
  return new Promise((resolve) => {
    box.dialog.addEventListener("close", () => resolve(box.dialog.returnValue === "other" ? "other" : box.dialog.returnValue === "ok"), { once: true });
    box.dialog.showModal();
    box.ok.focus();
  });
}

function appConfirm(message, options = {}) {
  return appDialogOpen(message, { ok: "Confirm", ...options });
}

function appAlert(message, options = {}) {
  return appDialogOpen(message, { ...options, alertOnly: true });
}

// click on the backdrop (outside the window): same as Cancel, except the second click of a double click on the button
// that opened the window
document.addEventListener("click", (e) => {
  if (!appDialogBox || e.target !== appDialogBox.dialog || e.detail > 1) return;
  const r = appDialogBox.dialog.getBoundingClientRect(); // the window's own padding is not outside
  const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  if (!inside) appDialogBox.dialog.close("cancel");
});
