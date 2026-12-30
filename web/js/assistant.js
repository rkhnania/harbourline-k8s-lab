"use strict";
/* Plimsoll Portal - Plim, the Assistant
   The question box on the Overview, and the panel with the conversation.

   Optional by design: start() asks /assist/status once after sign-in, and until
   that answers, nothing here shows and every page is as it was without it.

   Everything an answer contains - the AI's words, item codes, customer names -
   is text and goes through esc(). The AI cannot put markup, a link or a button
   on this page. */
const AS_CODE = /\b[A-Z]{1,6}\d*(?:-[A-Z0-9]+)+\b/g;
const AS_ROWS = 6;                                 // of a table, until "Show all"
const asTime = new Intl.DateTimeFormat("en-AU", { timeStyle: "short" });
const asDay = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short" });

const assistant = {
  ready: false, demo: false, prompts: [], max: 500,
  draft: "",                                       // survives the Overview being repainted
  turns: [], conversation: null, waiting: false, past: null, sure: null, open_: new Set(), seq: 0,

  async start() {
    try {
      const s = await get("/assist/status");
      if (!s || !s.available) return;
      Object.assign(this, { ready: true, demo: s.demo, prompts: s.prompts || [], max: s.max_question || 500 });
    } catch { return; }                            // not there, or not for this role
    $(".find-bar span").textContent = "Find a SKU, or ask Plim";
    $(".find-bar .ic").outerHTML = this.mark("s");
    $("#pal-q").placeholder = "Find a SKU, or ask Plim";
    $(".as-nav").hidden = false;
    // The Overview may have been painted before this answered.
    const box = $(".suggest");
    if (box && !$(".as-entry", box)) {
      box.setAttribute("aria-label", "Plim Assistant");
      $("h2", box).innerHTML = this.lockup();
      box.insertAdjacentHTML("beforeend", this.entry());
    }
  },

  // --------------------------------------------------------------- the brand
  // docs/assistant-brand.md. "s" is the heavier cut, for 28 px and under.
  mark: cut => `<svg class="plim-mark" aria-hidden="true"><use href="#plim${cut ? `-${cut}` : ""}"></use></svg>`,
  lockup: () => `<span class="plim-lock">${assistant.mark()}<span class="plim-name"><svg class="plim-word" aria-hidden="true"><use href="#plim-word"></use></svg><span class="sr-only">Plim </span><span>Assistant</span></span></span>`,
  // Thinking: it fills, and stops at the line.
  wait: text => `<div class="as-wait" role="status"><span class="plim-think" aria-hidden="true">${["rim", "fill", "top"].map(p => assistant.mark(p)).join("")}</span>${text}</div>`,

  // --------------------------------------------------------------- pieces
  form: (placeholder, value = "") => `<form class="as-ask" data-as-ask autocomplete="off">
      <input name="q" aria-label="Ask Plim" placeholder="${esc(placeholder)}" maxlength="${assistant.max}" value="${esc(value)}" enterkeyhint="send">
      <button class="as-send" type="submit" aria-label="Ask">${ic("arrow")}</button></form>`,
  chips: list => list.length ? `<div class="as-prompts">${list.map(p => `<button type="button" data-as-q="${esc(p)}">${esc(p)}</button>`).join("")}</div>` : "",
  entry() {
    return this.ready ? `<div class="as-entry">${this.form("Ask Plim about stock or orders", this.draft)}${this.chips(this.prompts)}</div>` : "";
  },
  prose: text => String(text || "").split(/\n{2,}/).map(p => `<p>${esc(p).replace(AS_CODE, c => `<b>${c}</b>`)}</p>`).join(""),

  cell(col, v) {
    if (v === null || v === undefined || v === "") return "";
    if (typeof v === "number") return fmt(v);
    if (col === "Status" && ORDER_STATUS[v]) return esc(ORDER_STATUS[v].label);
    if (col === "Zone" && ZONES[v]) return esc(ZONES[v].name);
    if (col === "Type" && REASONS[v]) return esc(REASONS[v].label);
    if (col === "Who") return esc(parseActor(v).who);
    if (col === "Day") { const d = new Date(`${v}T12:00:00`); return isNaN(d) ? esc(v) : esc(asDay.format(d)); }
    return esc(v);
  },
  table(t, key) {
    const c = t.columns, at = n => c.indexOf(n), all = this.open_.has(key), rows = all ? t.rows : t.rows.slice(0, AS_ROWS);
    // A pick face reads as one thing: its item under its code, and its fill as a bar.
    // A movement likewise: when, under what.
    const under = at("Pick face") === 0 ? at("Item") : at("Type") === 0 ? at("When") : -1, holds = at("Holds"), cap = at("Capacity");
    const cols = c.map((name, i) => ({ name, i })).filter(({ i }) => i !== under && !(holds > -1 && i === cap));
    const num = i => i !== holds && t.rows.every(r => typeof r[i] === "number");
    const td = (r, { name, i }) => {
      if (i === holds && cap > -1) return `<td><span class="as-lv"><i style="--w:${pct(r[i], r[cap])}%;--c:${r[i] > r[cap] ? "var(--st-over)" : "var(--st-ok)"}"></i>${fmt(r[i])} of ${fmt(r[cap])}</span></td>`;
      return `<td class="${num(i) ? "n" : /^(Order|Load|Send by|Expected on)$/.test(name) ? "one" : "code"}">${this.cell(name, r[i])}${i === 0 && under > -1 ? `<small>${esc(r[under])}</small>` : ""}</td>`;
    };
    const cut = t.total > t.rows.length;
    return `<table class="as-t"><thead><tr>${cols.map(x => `<th scope="col"${num(x.i) ? ` class="n"` : ""}>${esc(x.name)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(r => `<tr>${cols.map(x => td(r, x)).join("")}</tr>`).join("")}</tbody></table>
      ${!all && t.rows.length > AS_ROWS ? `<button type="button" class="as-more" data-as-more="${esc(key)}">Show ${cut ? `the first ${fmt(t.rows.length)} of ${fmt(t.total)}` : `all ${fmt(t.rows.length)}`}</button>`
        : all && cut ? `<p class="as-note">The first ${fmt(t.rows.length)} of ${fmt(t.total)}.</p>` : ""}`;
  },
  // The first lookup is what the answer is about. The rest is there to check,
  // named, and out of the way until someone wants it.
  tables(list, i) {
    const all = this.open_.has(`${i}.more`), rest = list.length - 1;
    return (all ? list : list.slice(0, 1)).map((t, n) => (n && t.about ? `<p class="as-about">${esc(t.about)}</p>` : "") + this.table(t, `${i}.${n}`)).join("")
      + (rest > 0 && !all ? `<button type="button" class="as-more" data-as-more="${i}.more">Show ${plural(rest, "more table")}</button>` : "");
  },
  source(a) {
    if (!a.sources || !a.sources.length) return "";
    const d = new Date(a.read_at), today = d.toDateString() === new Date().toDateString();
    // "stock and locations" + "stock and open orders" = stock, locations and open orders
    const all = [...new Set(a.sources.flatMap(s => s.split(" and ")))];
    const from = all.length > 1 ? `${all.slice(0, -1).join(", ")} and ${all.at(-1)}` : all[0];
    return `<div class="as-src">${ic("clock")}<span>From ${esc(from)}, read ${today ? "at" : `${esc(asDay.format(d))},`} ${esc(asTime.format(d))}</span></div>`;
  },
  turn(t, i) {
    const a = t.answer;
    return `<div class="as-q">${esc(t.question)}</div>` + (!a ? this.wait("Plim is looking it up")
      : `<div class="as-a">${this.prose(a.text)}${this.tables(a.tables || [], i)}${this.source(a)}
         ${a.again ? `<button type="button" class="as-more" data-as-again="${i}">Try again</button>` : ""}</div>`);
  },
  history() {
    if (this.past === "loading") return this.wait("Opening earlier conversations");
    if (!Array.isArray(this.past)) return `<p class="as-note">${esc(this.past)}</p>`;
    return this.past.length ? `<ul class="as-conv">${this.past.map(c => `<li><button type="button" class="open" data-as-open="${esc(c.id)}">${esc(c.title)}<span>${esc(relTime(c.updated_at))}</span></button>
        ${this.sure === c.id ? `<button type="button" class="as-sure" data-as-forget="${esc(c.id)}">Delete</button>`
          : `<button type="button" class="as-ib" data-as-forget="${esc(c.id)}" aria-label="Delete “${esc(c.title)}”">${ic("x")}</button>`}</li>`).join("")}</ul>`
      : `<p class="as-note">No earlier conversations. Questions you ask are kept here, and only you see them.</p>`;
  },

  // ---------------------------------------------------------------- panel
  paint() {
    const el = $("#assistant"), last = this.turns.at(-1);
    const asked = new Set(this.turns.map(t => t.question));
    const next = last && last.answer ? (last.answer.follow_ups || []).concat(this.prompts).filter(p => !asked.has(p)).slice(0, 2) : [];
    const old = $(".as-foot input", el), typed = old ? old.value : "", had = old && document.activeElement === old;
    $("#as-body").innerHTML = `<header class="as-head"><h2>${this.lockup()}</h2>
        <button type="button" class="as-ib" data-as-do="past" aria-label="Earlier conversations" title="Earlier conversations" aria-pressed="${this.past !== null}">${ic("clock")}</button>
        <button type="button" class="as-ib" data-as-do="new" aria-label="New conversation" title="New conversation">${ic("adjust")}</button>
        <button type="button" class="as-ib" data-as-do="close" aria-label="Close Plim" title="Close">${ic("x")}</button></header>
      <div class="as-log" tabindex="-1">${this.past !== null ? this.history()
        : this.turns.map((t, i) => this.turn(t, i)).join("") || `<div class="as-hello"><p>Ask about stock, locations, orders or loads. Answers come from what Plimsoll has recorded. Plim can't change anything.</p>${this.chips(this.prompts)}</div>`}</div>
      <footer class="as-foot">${this.past === null ? this.chips(next) : ""}${this.form(this.turns.length ? "Ask Plim a follow-up" : "Ask Plim a question")}
        ${this.demo ? `<p class="as-note">Test mode: real figures, but no AI is connected yet, so it only knows a few questions.</p>` : ""}</footer>`;
    const input = $(".as-foot input", el);
    input.value = typed; $(".as-foot .as-send", el).disabled = this.waiting;
    if (had) input.focus();
    // To the question, not the end: an answer is read from its first line.
    const qs = $$(".as-q", el), log = $(".as-log", el);
    if (this.past === null && qs.length) log.scrollTop = qs.at(-1).offsetTop - log.offsetTop - 8;
  },
  show() {
    const el = $("#assistant");
    if (!el.open) { if (matchMedia("(max-width:719px)").matches) el.showModal(); else el.show(); }
    $(".as-nav").setAttribute("aria-expanded", "true");
    this.paint();
  },
  close() { $("#assistant").close(); const f = $(".as-entry input") || $(".find-bar"); if (f && f.offsetParent) f.focus({ preventScroll: true }); },
  fresh() { this.seq++; Object.assign(this, { turns: [], conversation: null, waiting: false, past: null }); this.open_.clear(); this.paint(); $(".as-foot input").focus(); },

  // ------------------------------------------------------------ questions
  async ask(question) {
    question = String(question || "").trim();
    if (!question || this.waiting || !this.ready) return;
    this.past = null; this.draft = "";
    const box = $(".as-entry input"); if (box) box.value = "";
    this.turns.push({ id: crypto.randomUUID ? crypto.randomUUID() : asUuid(), question, answer: null });
    this.show();
    // On a touch screen the keyboard would cover the answer; focus the log there.
    $(matchMedia("(pointer:coarse)").matches ? "#assistant .as-log" : "#assistant .as-foot input").focus({ preventScroll: true });
    await this.send(this.turns.at(-1));
  },
  async send(t) {
    const seq = this.seq; this.waiting = true; t.answer = null; this.paint();
    let answer;
    try {
      const r = await request("/assist/ask", { method: "POST", body: JSON.stringify({ id: t.id, question: t.question, conversation: this.conversation }) });
      if (seq === this.seq) this.conversation = r.conversation;
      answer = r;
    } catch (e) {
      const b = e.body || {};
      if (seq === this.seq && b.conversation) this.conversation = b.conversation;
      // No reply at all, or still being answered: the same id again, so a
      // question that did get through is answered - and paid for - once.
      const same = e.status === 0 || e.status === 409 || e.status === 502 || e.status === 504;
      if (!same) t.id = crypto.randomUUID ? crypto.randomUUID() : asUuid();
      answer = { text: b.text || b.error || "Plim didn't answer. The rest of Plimsoll works as usual.", again: e.status !== 429 && e.status !== 400 };
    }
    if (seq !== this.seq) return;                  // a new conversation was started meanwhile
    t.answer = answer; this.waiting = false;
    if ($("#assistant").open) { this.paint(); $("#as-live").textContent = answer.text; }   // read out once, not the whole log
  },

  // ----------------------------------------------- earlier conversations
  async showPast() {
    this.sure = null;
    if (this.past !== null) { this.past = null; return this.paint(); }
    this.past = "loading"; this.paint();
    try { this.past = await get("/assist/conversations"); } catch (e) { this.past = e.message; }
    this.paint();
  },
  async openPast(id) {
    try {
      const turns = await get(`/assist/conversations/${encodeURIComponent(id)}`);
      this.seq++; this.open_.clear();
      Object.assign(this, { conversation: id, waiting: false, past: null, turns: turns.map(({ id: turn, question, ...answer }) => ({ id: turn, question,
        answer: answer.text ? answer : { text: "That question was not answered." } })) });
    } catch (e) { this.past = e.message; }
    this.paint();
  },
  async forget(id) {
    if (this.sure !== id) { this.sure = id; this.paint(); return void $("#assistant .as-sure").focus(); }   // asked twice: it can't be undone
    this.sure = null;
    try {
      await request(`/assist/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (Array.isArray(this.past)) this.past = this.past.filter(c => c.id !== id);
      if (this.conversation === id) { this.seq++; Object.assign(this, { conversation: null, turns: [], waiting: false }); }
    } catch (e) { toast("error", "Couldn't delete it", e.message); }
    this.paint();
  },
};
// crypto.randomUUID exists only on https and localhost.
const asUuid = () => { const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128;
  return [...b].map(x => x.toString(16).padStart(2, "0")).join("").replace(/^(.{8})(.{4})(.{4})(.{4})/, "$1-$2-$3-$4-"); };

document.addEventListener("submit", e => {
  const f = e.target.closest("[data-as-ask]"); if (!f) return;
  e.preventDefault();
  if (!f.elements.q.value.trim()) { if (!f.closest("#assistant")) { assistant.show(); $("#assistant .as-foot input").focus(); } return; }
  if (assistant.waiting) return;
  const q = f.elements.q.value; f.elements.q.value = ""; assistant.ask(q);
});
document.addEventListener("input", e => { if (e.target.closest(".as-entry")) assistant.draft = e.target.value; });
document.addEventListener("click", e => {
  const b = e.target.closest("[data-as-q],[data-as-do],[data-as-more],[data-as-again],[data-as-open],[data-as-forget]"); if (!b) return;
  const d = b.dataset;
  if (d.asQ) return void assistant.ask(d.asQ);
  if (d.asDo === "close") return void assistant.close();
  if (d.asDo === "toggle") {                       // the star in the rail: open, and closed again
    if ($("#assistant").open) { assistant.close(); return void b.focus({ preventScroll: true }); }
    assistant.show(); return void $(matchMedia("(pointer:coarse)").matches ? "#assistant .as-log" : "#assistant .as-foot input").focus({ preventScroll: true });
  }
  if (d.asDo === "new") return void assistant.fresh();
  if (d.asDo === "past") return void assistant.showPast();
  if (d.asOpen) return void assistant.openPast(d.asOpen);
  if (d.asForget) return void assistant.forget(d.asForget);
  if (d.asAgain) return void assistant.send(assistant.turns[Number(d.asAgain)]);
  if (d.asMore) {                                  // in place: the page must not jump
    const log = $("#assistant .as-log"), y = log.scrollTop; assistant.open_.add(d.asMore); assistant.paint(); $("#assistant .as-log").scrollTop = y;
  }
});
$("#assistant").addEventListener("close", () => $(".as-nav").setAttribute("aria-expanded", "false"));
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && $("#assistant").open && !$("dialog[open]:not(#assistant)")) { e.preventDefault(); assistant.close(); }
});
