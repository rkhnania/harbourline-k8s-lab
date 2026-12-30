"use strict";
/* Plimsoll Portal - ui
   Toasts, the shared dialog, and who is operating.
*/

// ----------------------------------------------------------------- feedback
function toast(type, title, msg) {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.setAttribute("role", type === "error" ? "alert" : "status");
  el.innerHTML = `<div class="t-ico">${ic(type === "error" ? "alert" : "check")}</div>
    <div><div class="t-title">${esc(title)}</div>${msg ? `<div class="t-msg">${esc(msg)}</div>` : ""}</div>
    <button class="x" type="button" aria-label="Dismiss">${ic("x")}</button>`;
  const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 200); };
  el.querySelector(".x").addEventListener("click", close);
  // Newest nearest the corner, where the eye already is. At most three at
  // once: receive, move and pick in quick succession otherwise builds a wall
  // of notices over the page.
  const box = $("#toasts"); box.append(el);
  [...box.children].slice(0, -3).forEach(t => t.remove());
  setTimeout(close, type === "error" ? 9000 : 5500);
}
function busy(btn, on) { if (!btn) return; btn.disabled = on; btn.classList.toggle("is-busy", on); }

// One dialog element, filled per use. Native <dialog> gives a real focus trap,
// Escape to close and an inert background without a library.
function modal({ title, sub, icon = "sparkle", tone = "teal", body, confirm = "Confirm", confirmClass = "btn-primary", cls = "", dismiss = "Cancel", onSubmit }) {
  const dlg = $("#modal"); dlg.className = cls;
  dlg.innerHTML = `<form method="dialog" class="modal-card" novalidate>
      <header>
        <div class="m-ico t-${tone}">${ic(icon)}</div>
        <div><h2 id="modal-title">${esc(title)}</h2>${sub ? `<p>${esc(sub)}</p>` : ""}</div>
      </header>
      <div class="modal-body">${body}<div class="callout bad modal-error" role="alert" hidden></div></div>
      <footer>
        <button type="button" class="btn btn-ghost" data-cancel>${esc(dismiss)}</button>
        <button type="submit" value="ok" class="btn ${confirmClass}" id="modal-ok">${esc(confirm)}</button>
      </footer>
    </form>`;
  return new Promise(resolve => {
    const form = dlg.querySelector("form");
    const err = dlg.querySelector(".modal-error");
    form.addEventListener("submit", async e => {
      e.preventDefault();
      if (!form.reportValidity()) return;
      const ok = $("#modal-ok"); busy(ok, true); err.hidden = true;
      try {
        const result = await onSubmit(Object.fromEntries(new FormData(form)));
        dlg.close(); resolve(result);
      } catch (ex) {
        err.innerHTML = `${ic("alert")}<span>${esc(ex.message)}</span>`; err.hidden = false; busy(ok, false);
      }
    });
    // A plain button: as a submit button it was the first one, so Enter in any
    // field pressed Cancel and threw away what was typed.
    dlg.querySelector("[data-cancel]").addEventListener("click", () => dlg.close());
    dlg.addEventListener("close", () => resolve(null), { once: true });
    dlg.showModal();
    const first = dlg.querySelector("select, input:not([type=hidden])");
    if (first) { first.focus(); if (first.select) first.select(); }
  });
}

// ----------------------------------------------------------------- operator
function renderOperator() {
  const b = $("#operator"), u = auth.user();
  $("#signin").hidden = !OIDC || !!u;
  b.classList.toggle("signed", !!u);
  if (u) {
    b.classList.remove("unset");
    b.innerHTML = `<span class="avatar">${esc(initials(u.name))}</span><span class="meta"><span class="who">${esc(u.name)}</span><span class="role">${esc(cap(u.role))} · signed in</span></span>`;
    b.title = `Signed in with Keycloak - movements are recorded as user/${u.name}`;
    b.setAttribute("aria-label", `Signed in as ${u.name}. Account`);
    return;
  }
  b.setAttribute("aria-label", "Change operator");
  b.classList.toggle("unset", !operator);
  b.innerHTML = operator
    ? `<span class="avatar">${esc(initials(operator))}</span><span class="meta"><span class="who">${esc(operator)}</span><span class="role">Operator</span></span>`
    : `<span class="avatar unset">${ic("user")}</span><span class="meta"><span class="who">Set operator</span><span class="role">Needed to move stock</span></span>`;
  b.title = operator ? `Movements are recorded as portal/${operator}` : "Set who is operating this portal";
}
async function editOperator(required) {
  const name = await modal({
    title: required ? "Who's operating?" : "Operator",
    sub: "Every movement is written to the ledger against this name.",
    icon: "user",
    body: `<label class="field"><span>Operator name</span>
        <input class="input" name="name" required maxlength="32" pattern="[A-Za-z0-9 ._\\-]+" autocomplete="name"
               placeholder="e.g. Ramsin" value="${esc(operator)}">
        <small>Recorded as <code>portal/&lt;name&gt;</code>. Remembered on this device.</small></label>`,
    confirm: "Save operator",
    onSubmit: async fd => {
      const n = String(fd.name || "").trim();
      if (!n) throw new Error("Enter a name so movements can be attributed.");
      operator = n; store.set("plimsoll.operator", n); renderOperator(); return n;
    },
  });
  if (name) toast("success", `Operating as ${name}`, `Movements will be recorded as portal/${name}.`);
  return name;
}
// With Keycloak the actor is the verified user, never a typed name: Core
// takes it from the token. The typed operator remains only for a Portal with
// no identity provider beside it (another host, the UI tests).
const ensureOperator = async () => OIDC ? !!auth.user() : (!!operator || !!(await editOperator(true)));

async function accountMenu() {
  const u = auth.user();
  const out = await modal({
    title: u.name, sub: `${cap(u.role)} · signed in with Keycloak`, icon: "user",
    body: `<p class="muted" style="margin:0">Every movement you make is written to the ledger as
      <code>user/${esc(u.name)}</code>, taken from your verified sign-in rather than typed in.</p>`,
    confirm: "Sign out", confirmClass: "btn-ghost",
    onSubmit: async () => true,
  });
  if (out) auth.logout();
}
