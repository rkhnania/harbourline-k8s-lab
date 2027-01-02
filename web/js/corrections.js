"use strict";
/* Plimsoll Portal - corrections
   When the shelf and Plimsoll disagree: anyone reports it, a supervisor
   approves it, and only then does the figure change.
*/

const WRONG = { DAMAGED: "Damaged", MISSING: "Missing", FOUND: "Found more", MISCOUNT: "Counted wrong before", OTHER: "Something else" };
const CORRECTION = { WAITING: { label: "Waiting for approval", tone: "warn" }, APPROVED: { label: "Corrected", tone: "ok" }, REFUSED: { label: "Refused", tone: "slate" } };
const diffText = n => `${fmt(Math.abs(n))} ${n < 0 ? "fewer" : "more"}`;
const isMe = actor => { const u = auth.user(); return parseActor(actor).who === (u ? u.name : operator); };
const correctButton = (l, cls) => `<button type="button" class="${cls}" data-correct="${esc(l.sku)}" data-loc="${esc(l.location)}" data-qty="${l.qty}">${ic("edit")}Correct</button>`;

async function correctForm(sku, loc, shown) {
  if (!(await ensureOperator())) return;
  let stock, skus; delete cache.skus;
  try { [stock, skus] = await Promise.all([get(`/api/stock?sku=${encodeURIComponent(sku)}`), skuMap()]); }
  catch (e) { return toast("error", "Couldn't open the form", e.message); }
  const line = stock.lines.find(l => l.location === loc), said = line ? line.qty : shown, s = skus[sku] || {}, limit = s.second_from || 50;
  const now = mayCreate(), today = isoDay(new Date());
  // Small ones add up over a day; Core decides, this says it before you press.
  const used = ((viewData && viewData.corrections) || []).filter(c => c.sku === sku && c.status === "APPROVED" && isoDay(parseDate(c.decided_at)) === today).reduce((n, c) => n + Math.abs(c.diff), 0);
  const done = modal({
    title: "Correct stock", icon: "edit", tone: "warn", cls: "create product", confirm: "Send for approval",
    sub: "For when the shelf and Plimsoll don't agree.",
    body: `<div class="cr-line pr-dg co-what"><div class="pr-what"><b>${esc(loc)}</b><span>${esc(sku)} · ${esc(s.description || "")}</span></div>
        <div class="co-said"><span>Plimsoll says</span><b>${fmt(said)}</b></div></div>
      <div class="cr-top co-top"><label class="field"><span>Good ones you counted</span><input class="input" name="counted" type="number" inputmode="numeric" min="0" max="1000000" step="1" required aria-describedby="co-hint"></label>
        <label class="field"><span>What happened</span><select class="input" name="reason" required><option value="" disabled selected>Choose…</option>${Object.entries(WRONG).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label></div>
      <label class="field"><span>Note <i id="co-opt">optional</i></span><input class="input" name="note" maxlength="200" autocomplete="off" placeholder="Forklift hit the stack"></label>
      <p class="cr-hint co-hint" id="co-hint" aria-live="polite"></p>`,
    onSubmit: fd => creating.send("/api/corrections", { sku, location: loc, said, counted: Number(fd.counted), reason: fd.reason, note: fd.note.trim() || null, approve: $("#modal-ok").dataset.now === "1", actor: `portal/${operator || "anon"}` }),
  });
  creating.sent = null;
  const q = $("#modal [name=counted]"), why = $("#modal [name=reason]"), note = $("#modal [name=note]"), ok = $("#modal-ok"), out = $("#co-hint");
  const tell = () => {
    const n = q.value === "" ? null : Number(q.value), diff = n === null ? 0 : n - said, big = used + Math.abs(diff) >= limit, mine = now && !big;
    q.setCustomValidity(n !== null && !diff ? "That is what Plimsoll says already." : "");
    note.required = why.value === "OTHER"; $("#co-opt").textContent = note.required ? "needed" : "optional";
    ok.dataset.now = mine ? "1" : ""; ok.textContent = mine ? "Correct it now" : "Send for approval";
    out.innerHTML = n === null ? "" : !diff ? "That is what Plimsoll says already. Nothing to correct."
      : `<b>${diffText(diff)}.</b> ${big ? `${used ? `With the ${fmt(used)} corrected today that is ${fmt(used + Math.abs(diff))}. ` : ""}${fmt(limit)} or more of this product needs a second supervisor, so this goes for approval.` : mine ? "Under this product's limit, so you can approve it yourself." : "The figure changes when a supervisor approves it."}`;
    out.classList.toggle("warn", big);
  };
  [q, why].forEach(x => x.addEventListener("input", tell)); tell();
  const r = await done;
  if (r) { toast("success", r.status === "APPROVED" ? `${loc} corrected` : "Sent for approval", r.status === "APPROVED" ? `${sku}: ${fmt(r.was)} → ${fmt(r.now)}.` : `${sku} stays at ${fmt(said)} until a supervisor approves it.`);
    if (r.status !== "APPROVED") ui.stockTab = "corrections"; await afterChange(); }
}

const correctionsTab = d => {
  const waiting = d.corrections.filter(c => c.status === "WAITING"), past = d.corrections.filter(c => c.status !== "WAITING");
  const card = c => {
    const s = d.skus[c.sku] || {}, now = (d.stock.lines.find(l => l.sku === c.sku && l.location === c.location) || { qty: 0 }).qty, mine = isMe(c.reported_by);
    const may = mayCreate() && !(c.needs_second && mine);
    const who = c.needs_second ? (mine ? "You reported it and it is a big one, so another supervisor has to approve it." : "A big one: whoever reported it can't approve it.") : "Any supervisor can approve it.";
    return `<article class="card doc-v3 co-card ${c.status === "WAITING" ? "st-low" : "doc-off"}" data-doc="${esc(c.id)}">
      <div class="doc-head"><div class="doc-id"><div class="doc-ico t-${c.status === "WAITING" ? "warn" : c.status === "APPROVED" ? "ok" : "slate"}">${ic(c.status === "REFUSED" ? "x" : c.status === "APPROVED" ? "check" : "edit")}</div>
        <div><div class="doc-title"><span class="id">${esc(c.location)}</span>${pill(CORRECTION[c.status])}</div>
        <div class="doc-meta">${esc(c.sku)} · ${esc(s.description || "")}</div></div></div>
        <div class="co-fig"><span>${WRONG[c.reason]}</span><b>${c.status === "WAITING" ? `${fmt(now)} → ${fmt(now + c.diff)}` : c.status === "APPROVED" ? `${fmt(c.was)} → ${fmt(c.now)}` : `stays ${fmt(c.said)}`}</b><em>${diffText(c.diff)}</em></div></div>
      <div class="co-by"><span>Reported by <b>${esc(parseActor(c.reported_by).who)}</b> ${timeTag(c.reported_at)}${c.note ? ` · ${esc(c.note)}` : ""}</span>
        ${c.decided_by ? `<span>${c.status === "APPROVED" ? "Approved" : "Refused"} by <b>${esc(parseActor(c.decided_by).who)}</b> ${timeTag(c.decided_at)}${c.decide_why ? ` · ${esc(c.decide_why)}` : ""}</span>` : ""}</div>
      ${c.status === "WAITING" ? `<div class="doc-foot"><span class="hint">${ic(c.needs_second ? "user" : "clock")}${who}</span>${mayCreate() ? `<button type="button" class="btn btn-secondary doc-cancel" data-decide="refuse" data-id="${esc(c.id)}">${ic("x")}Refuse</button>
        <button type="button" class="btn btn-primary" data-decide="approve" data-id="${esc(c.id)}" ${may ? "" : "disabled"}>${ic("check")}Approve</button>` : ""}</div>` : ""}</article>`; };
  return (waiting.length ? waiting.map(card).join("") : `<section class="card">${emptyState("check", "ok", "Nothing waiting", "If a shelf and Plimsoll don't agree, press Correct on that bay, under On hand.")}</section>`)
    + (past.length ? `<h3 class="co-past">Done</h3>${past.map(card).join("")}` : "");
};

async function decide(btn) {
  if (!(await ensureOperator())) return;
  const { id } = btn.dataset, c = viewData.corrections.find(x => x.id === id), url = `/api/corrections/${encodeURIComponent(id)}/`;
  if (btn.dataset.decide === "approve") {
    busy(btn, true);
    try { const r = await post(`${url}approve`, {}); toast("success", `${c.location} corrected`, `${c.sku}: ${fmt(r.was)} → ${fmt(r.now)}.`); }
    catch (e) { toast("error", "Not approved", e.message); }
    return void await afterChange();
  }
  const r = await modal({
    title: "Refuse this correction?", icon: "x", tone: "bad", cls: "create product", confirm: "Refuse it", confirmClass: "btn-danger", dismiss: "Keep it waiting",
    sub: "The stock figure stays as it is.",
    body: `<div class="cr-line pr-dg"><div class="pr-what"><b>${esc(c.location)}</b><span>${esc(c.sku)}, ${diffText(c.diff)}: ${WRONG[c.reason].toLowerCase()}</span></div></div>
      <label class="field"><span>Why <i>optional</i></span><input class="input" name="why" maxlength="120" autocomplete="off" placeholder="Count it again"></label>`,
    onSubmit: fd => post(`${url}refuse`, { why: fd.why.trim() || null }),
  });
  if (r) { toast("success", "Correction refused", `${c.sku} in ${c.location} stays as it is.`); await afterChange(); }
}

document.addEventListener("click", e => {
  const d = e.target.closest("[data-decide]"); if (d) return void decide(d);
  const go = e.target.closest("[data-go-tab]"); if (go) ui.stockTab = go.dataset.goTab;   // the link itself opens Stock
  const c = e.target.closest("[data-correct]"); if (c) { if (c.closest("#drawer")) $("#drawer").close(); return void correctForm(c.dataset.correct, c.dataset.loc, Number(c.dataset.qty)); }
});
