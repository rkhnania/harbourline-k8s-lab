# Plim, the Assistant

Questions about the warehouse, asked in plain words and answered from Plimsoll's
own records. Service: `assist/` ("Plimsoll Assist"). Screen: the box on the
Overview, the search bar, and the panel (`web/js/assistant.js`). VM cluster only.
Its name, mark and colours: [assistant-brand.md](assistant-brand.md).

**Phase 1 is read only.** It answers. It cannot move, receive, pick, dispatch or
adjust anything. Proposing a move for a supervisor to approve is Phase 3.

## How a question is answered

1. The Portal sends the question with the person's own sign-in.
2. The AI chooses from a fixed list of lookups (`assist/lookups.py`). There is no
   free query and no lookup that writes.
3. Each lookup calls Core or Insight **as that person**, and does the counting in
   code. The AI gets finished figures.
4. The AI writes one or two sentences.
5. `assist/grounding.py` checks that every number and every code in them came from
   a lookup. If not, the answer goes back once. If it is still wrong it is
   withheld and only Plimsoll's own table is shown.
6. The Portal shows the answer, the table, and where the figures came from and when.

## What stops it doing harm

| Risk | What prevents it |
| --- | --- |
| It changes stock | It only sends GET. Its database login has no rights in the warehouse database |
| It shows someone too much | It uses their token, so Core and Insight apply their own rules. Lookups above a role are not offered, and are refused again when run |
| It invents a figure | The check in step 5, plus the table beside the answer |
| Text in the data gives it orders | The worst it can do is ask for another read-only lookup |
| An answer carries markup | The Portal shows it as text |
| It costs too much | A limit per day and per person, counted before the question is asked. Deleting a conversation gives nothing back |
| It is down | The box disappears and the rest of Plimsoll is unchanged |

**What it cannot catch:** a true figure in a wrong sentence. That is what the
table and the question test are for.

**Late orders** (since 30 Dec 2026). An order can carry a "send by" date and a
delivery an "expected on" date. Whether one is late is worked out in
`lookups.py`, by the warehouse's own day in Sydney. Where nobody entered a date,
Plim says so instead of guessing.

**Stock corrections** (since 2 Jan 2027). Plim can say which are waiting, and
where to report one. It cannot report or approve one, and it gives no names.

## What leaves the building

In test mode (`ASSIST_PROVIDER: demo`), nothing.

With the real AI: the question, and the facts looked up for it. Those hold item
codes, descriptions, locations, quantities, order numbers and **customer names**.
Staff names are swapped for "Person 1", "Person 2" before sending and put back
before the answer is shown, unless someone types a name in their question.

## The real AI: on, tested, off

1. **Key.** `make assist-key` asks for the Claude API key at a hidden prompt,
   checks it for free and seals it. It also adds the one door to the internet,
   to Anthropic's published addresses (`k8s/vm-apps/assist/ai-egress.yaml`).
   Nobody gets the real AI yet.
2. **Test.** `make assist-question-test` puts 27 questions with known answers to
   the real AI, including ones it must refuse and an order whose customer name
   tries to give it instructions. It prints every answer and what it cost.
   Run it again after a change of model or of the instructions in `engine.py`.
3. **On.** `ASSIST_PROVIDER: "claude"` in `values-assist.yaml`.

**Off:** set it back to `demo`. **Off this second:** delete the key in the Claude
Console. When the credit runs out it stops by itself, says so in the panel, and
the alert `PlimsollAssistantAccount` goes to the phone.

## Settings (`helm/harbourline/values-assist.yaml`)

| Setting | Now | Meaning |
| --- | --- | --- |
| `ASSIST_PROVIDER` | `claude` | `demo`: no AI, no internet, no cost. `claude`: the real one. A key alone does not switch it on |
| `MAX_USD_PER_DAY` | `1.00` | For everyone together, Sydney days. One question that starts under the limit may finish over it |
| `MAX_QUESTIONS_PER_PERSON` | `100` | Per day |

The dollar figure is worked out from the tokens used and the prices in
`assist/app.py` (Claude Sonnet 5.6, 24 Dec 2026). Set a spending limit in the
Claude Console as well: that one does not depend on our arithmetic.

## On the VM cluster

Two Argo CD applications. `plimsoll-assist` (`k8s/vm-apps/assist/`) holds its
database, its network paths and its alert; `harbourline-assist` is the service.
The database `assist` sits in the same two-copy cluster as Plimsoll's, so it is
replicated and backed up with it. The operator makes the password and nobody
sees it.

`make assist-check` tests each wall by trying to get through it: the warehouse
database, the internet, and Core without a sign-in must all refuse.

**Pods in ImagePullBackOff on the first deploy:** a new GitHub package starts
private. Make `harbourline-assist` public like the other four.

**To take it away:** delete `k8s/vm-apps/apps/harbourline-assist.yaml`. The
Portal hides the question box. The conversations stay in the database.

## What is kept

Every question: who, when, role, which lookups with which arguments, the answer,
tokens and cost. In the `assist` database. A person sees and deletes only their own.
**Not yet:** a screen for managers to read this, and automatic clean-up of old ones.

## Tested

- 2 Jan 2027, after stock corrections were added: 27 questions, 11 US cents, every
  answer read and right. The test failed two for the word "Corrections", now the
  name of a page; it looks for Plim correcting itself instead.
- 30 Dec 2026, after dates, products and cancelling were added: 26 questions, 9 US
  cents, every answer read and right. The test itself failed one of them, for
  saying "nothing has been moved"; it now knows the difference.
- 26 Dec 2026, the real AI (Claude Sonnet 5.6) on 22 questions with known
  answers: 22 right, 7 US cents. The first run, with 20 of 21, had found four
  faults that are now part of the test.

- 325 figures from the lookups compared with separately written SQL on a
  464-location warehouse, through the real Core and Insight: 0 different.
- The warehouse was identical before and after 15 questions from three roles.
- 9 safety rules broken on purpose, one at a time: the tests caught all 9.
- nginx starts and serves the Portal when the Assistant does not exist, and finds
  it without a restart when it does.
