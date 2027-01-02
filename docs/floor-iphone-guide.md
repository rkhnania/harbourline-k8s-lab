# Plimsoll Floor on an iPhone — deploy and test, step by step

How to put the Floor app (the operator app, [`docs/floor-app.md`](floor-app.md))
on a phone and try every part of it. Written from the first real run on
12 Dec 2026, mistakes included. **Checked step by step on 2 Jan 2027** against
the demo's own code: every screen, number and message below is what it shows,
including the dangerous goods rules (test 5) and picking (test 6).

It runs as a **public demo on Cloudflare Workers**: the real Floor app, with
lab data in memory instead of the real database. No sign-in, nothing at home
exposed, a certificate the iPhone trusts, free.

> **Demo link:** https://plimsoll-floor.harbourline-lab.workers.dev
>
> <img src="images/floor-guide/qr-demo.png" width="160" alt="QR code for the demo">
>
> Scan this with the iPhone's **Camera** app to open it without typing.

---

## Part A — one-time setup on the PC (WSL)

Done once. Skip to [Part B](#part-b--deploy-or-redeploy) after that.

### A1. Node.js, through nvm

Wrangler (Cloudflare's deploy tool) needs Node 20 or newer. Ubuntu's own
`apt install nodejs` gives **Node 18 — too old**. nvm installs Node per user,
without `sudo`:

```
curl -fsSL -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash && export NVM_DIR="$HOME/.nvm" && . "$NVM_DIR/nvm.sh" && nvm install 22 && node -v && npm -v
```

Expect `v22.x.x` and `10.x.x`. New terminals load it automatically (nvm adds
itself to `~/.bashrc`). If a new terminal says `nvm: command not found`, run
`source ~/.bashrc` once.

### A2. Sign in to Cloudflare

```
cd /mnt/c/Users/Ramsin/Claude/harbourline-k8s-lab/cloudflare/floor-demo && npx -y wrangler@4 login
```

- A browser tab opens on Cloudflare (if it does not, Ctrl+click the long
  `https://dash.cloudflare.com/oauth2/...` link it prints).
- Click **Allow**. The tab says **Authorization granted to Wrangler** — close it.
- The terminal prints **`Successfully logged in.`**

The token is kept in WSL (`~/.config/.wrangler/`), never shown.

The `cf 1.0 is now Cloudflare's recommended default CLI` and npm "new version"
notices are information only.

### A3. The workers.dev subdomain (asked on the first deploy only)

The first `wrangler deploy` asks *"Would you like to register a workers.dev
subdomain now?"* — answer **Y**, and give a name. It is public (it is in every
link), so use a project name, not your own. `harbourline` was taken;
**`harbourline-lab`** is ours. A new subdomain can take a few minutes to answer.

---

## Part B — deploy (or redeploy)

Every time the Floor app changes:

```
cd /mnt/c/Users/Ramsin/Claude/harbourline-k8s-lab && git pull --rebase && make floor-demo && cd cloudflare/floor-demo && npx -y wrangler@4 deploy
```

- `make floor-demo` copies the app from `web/` into `cloudflare/floor-demo/dist/`
  (`dist/ ready: 27 files`). The demo can never drift from what the clusters run.
- `wrangler deploy` uploads it and ends with the link:
  `https://plimsoll-floor.harbourline-lab.workers.dev`

On the phone, close the app fully (swipe it away) and open it again to pick
up the new version.

> **The demo does not update itself.** A push updates the clusters; the demo
> waits for the command above. Quick check that it is current: **Pick** is the
> first card on the home screen.

---

## Part C — open it on the iPhone

1. Open the iPhone **Camera** app and point it at the QR code above (on the PC
   screen). Tap the yellow **Safari** link. — Or type the link into **Safari**.
2. **Install it:** in Safari tap **Share** (square with an up arrow) →
   **Add to Home Screen** → **Add**. A **Floor** icon with the anchor appears;
   from now on open it from there — full screen, no address bar.
   *It must be Safari: other iPhone browsers cannot add a web app to the home screen.*
3. Type your name and tap **Start shift**. Every move is recorded against it.

| | |
|---|---|
| <img src="images/floor-guide/1-name.png" width="240"> | <img src="images/floor-guide/2-home.png" width="240"> |
| Who is scanning? | Home: your work. **Pick** comes first and names the order to start with. An **orange card** — with the pick face drawn as a drum, filled to its level — means a face is running low. A teal card means stock is waiting in Receiving. |

---

## Part D — the test labels

The app scans **real barcodes** (Code 128, what warehouse labels use). Open
this page **on the PC** and scan the labels **off the screen** with the
phone — hold it 15–20 cm away, the barcode inside the green frame.

The same labels are in the app at
`https://plimsoll-floor.harbourline-lab.workers.dev/floor/labels.html`.

Bay labels carry the bay's **full layout code** (`WH01-…`), as the label on the
steel would; the app knows the short code from it. Every label below was
checked by decoding it back with the same reader the iPhone uses.

Too small to read? Zoom the page in. Don't zoom out: the bars become thinner
than the screen can draw.

### Bays

<img src="images/floor-labels/RECV-01.png" width="600" alt="RECV-01">

<img src="images/floor-labels/RECV-02.png" width="600" alt="RECV-02">

<img src="images/floor-labels/A-01-01.png" width="600" alt="A-01-01">

<img src="images/floor-labels/A-01-02.png" width="600" alt="A-01-02">

<img src="images/floor-labels/A-02-01.png" width="600" alt="A-02-01">

<img src="images/floor-labels/B-01-01.png" width="600" alt="B-01-01">

<img src="images/floor-labels/B-01-02.png" width="600" alt="B-01-02">

<img src="images/floor-labels/B-02-01.png" width="600" alt="B-02-01">

<img src="images/floor-labels/DISP-01.png" width="600" alt="DISP-01">

<img src="images/floor-labels/A01-R01-B01-L03.png" width="600" alt="A01-R01-B01-L03">

<img src="images/floor-labels/DG-01.png" width="600" alt="DG-01">

<img src="images/floor-labels/DG-02.png" width="600" alt="DG-02">

### Items

<img src="images/floor-labels/HL-PAL-0001.png" width="600" alt="HL-PAL-0001">

<img src="images/floor-labels/HL-CRT-0002.png" width="600" alt="HL-CRT-0002">

<img src="images/floor-labels/HL-BAT-0003.png" width="600" alt="HL-BAT-0003">

<img src="images/floor-labels/HL-FLU-0004.png" width="600" alt="HL-FLU-0004">

<img src="images/floor-labels/HL-STR-0005.png" width="600" alt="HL-STR-0005">

**No camera handy?** Every scan box takes typing: tap it, type the code (the
short code works, e.g. `RECV-01`), and tap the green **Enter** button that
appears.

---

## Part E — test 1: Put away (the happy path)

This morning's delivery is waiting on the dock: strapping and cartons in
**RECV-01**. Put the strapping away.

| Step | Do this | You should see |
|---|---|---|
| 1 | Home → **Put away** → tap **HL-STR-0005** (60) | Step 1 of 4: *Go to this bay and scan its label* — **RECV-01** |
| 2 | Tap the **camera** button, allow the camera, scan **RECV-01** | Step 2: *Scan the HL-STR-0005 label* |
| 3 | Scan **HL-STR-0005** | Step 3: quantity **60**; suggestions **B-02-01** (pick face, room 152), then **A-02-01** (empty bay, room 800) |
| 4 | Scan **B-02-01** — or tap its box | Step 4: the **load line** as a drum — green **48** there now, striped teal **+60** from you, **92** room left; **108 of 200** |
| 5 | Tap **Move 60 to B-02-01** | A green tick, **Moved 60 to B-02-01**, and the ledger line with your name |

| | | |
|---|---|---|
| <img src="images/floor-guide/3-tasks.png" width="200"> | <img src="images/floor-guide/4-scan-bay.png" width="200"> | <img src="images/floor-guide/5-enter-button.png" width="200"> |
| Put away: what is waiting | Step 1: the bay to go to | Typing instead: the **Enter** button |
| <img src="images/floor-guide/6-scan-item.png" width="200"> | <img src="images/floor-guide/7-where-to.png" width="200"> | <img src="images/floor-guide/8-load-line.png" width="200"> |
| Step 2: scan the item | Step 3: how many, and where | Step 4: the load line drum |
| <img src="images/floor-guide/9-done.png" width="200"> | | |
| Done, on the ledger | | |

**Reading the drum:** the dashed ring near the top is the **load line** (the
bay's capacity). Green is what is already there, striped teal is what you are
adding, and the white chip is how full the bay will be.

**Why the suggestions are in that order:** the pick face that already holds
strapping comes first (pickers take it from there); then bulk that holds it;
then the **smallest empty bay it fits** — best fit, so big floor bays stay
free for big loads. Dangerous goods skip all of that: they are only ever
suggested a bay for their class.

## Part F — test 2: the wrong bay and the wrong item

Start another **Put away** (HL-CRT-0002). At step 1 scan **A-02-01** instead
of RECV-01; at step 2 scan **HL-PAL-0001** instead of the cartons.

You should see an **orange message at the top** each time — *"That is A-02-01.
This task takes from RECV-01"* — and stay on the same step. (On Android the
phone also buzzes twice.) This is the check that stops the wrong carton
leaving the wrong bay.

## Part G — test 3: over the load line

1. Home → **Move** (or just scan a bay on the home screen) → scan **A-01-02**.
   It holds one item, so the app goes straight to *how many*.
2. Change the quantity to **100**.
3. Scan or tap **B-01-02** (the cartons' pick face, 120 of 200).

You should see the drum **overflow**: red spilling over the lid, the chip at
**110%**, an **OVER** tag and the key *20 past the line* — then **Over the load
line by 20 … room for 80, not 100. Nothing has moved.** — no Move button, only
**Move 80 instead** and **Choose another bay**.
Tap **Move 80 instead**, then **Move 80 to B-01-02**: the face is exactly full.

<img src="images/floor-guide/10-refused.png" width="240" alt="Over the load line by 20">

Core (the real API) enforces the same rule in the database; the phone only
says it first. If someone else fills the bay between your check and your tap,
Core refuses and the app shows the new numbers.

## Part H — test 4: Replenish

Home → **Replenish** → the task **B-01-01 at 18%, refill from A-01-01**. Scan
**A-01-01**, scan **HL-PAL-0001**; the quantity is already what fills the
face (164); scan **B-01-01**; the drum fills exactly to the load line,
**200 of 200**, 0 room left; move it.

## Part I — test 5: dangerous goods

The lithium cells live in **WH01-DG-01**, the bay for class 9. Try to put them
somewhere else:

1. Home → **Move** → scan **DG-01** (or type `WH01-DG-01`). It holds one item,
   **HL-BAT-0003**, marked *Dangerous goods UN3480, class 9*, so the app goes
   straight to *how many*. It suggests no bay, because the only one for class 9
   is the one you are standing at.
2. Scan **A-02-01**, an ordinary bay with plenty of room.

You should see **Wrong bay for dangerous goods** — *HL-BAT-0003 is UN3480,
class 9. A-02-01 is an ordinary bay. Take it to WH01-DG-01. Nothing has moved.*
There is no Move button, only **Choose another bay**.

<img src="images/floor-guide/11-dangerous-goods.png" width="240" alt="Wrong bay for dangerous goods">

It works the other way too: take cartons from **A-01-02** and scan **DG-01**.
*WH01-DG-01 is for dangerous goods. It takes class 9 dangerous goods only, and
HL-CRT-0002 is ordinary stock.* The rules are in
[dangerous-goods.md](dangerous-goods.md).

## Part J — test 6: pick an order

Open `https://plimsoll-floor.harbourline-lab.workers.dev/demo/reset` first, so
the numbers match.

| Step | Do this | You should see |
|---|---|---|
| 1 | Home → **Pick** | Three orders, the one to send today on top. **ORD-7003** says *12 short*: there is not enough strapping in the building |
| 2 | Tap **ORD-7001** (128) | Stop 1 of 3: *Go to this bay and scan its label* — **A-01-01**, 12 to take |
| 3 | Scan **A-02-01**, the wrong bay | *That is A-02-01. This stop is A-01-01.* |
| 4 | Scan **A-01-01**, then **HL-PAL-0001** | The number is filled in: **Take 12**. Tap it |
| 5 | Stop 2: scan **B-01-01**, then **HL-PAL-0001** | **Take 36** |
| 6 | Tap **−** six times, then tick **That's all there is here** | **Take 30**. Tap it: a supervisor is asked to correct the bay, and there are now **4** stops, to find the missing 6 |
| 7 | Stop 3: **B-01-02**, **HL-CRT-0002**, **Take 80** | The last stop: back to **A-01-01**, 6 to take |
| 8 | **A-01-01**, **HL-PAL-0001**, **Take 6** | A green tick, **ORD-7001 is picked**, and the lane to take it to: **DISP-01** |

| | | |
|---|---|---|
| <img src="images/floor-guide/12-pick-list.png" width="200"> | <img src="images/floor-guide/13-pick-bay.png" width="200"> | <img src="images/floor-guide/14-pick-take.png" width="200"> |
| The orders, most urgent first | The bay to go to | How many, and **Take** |
| <img src="images/floor-guide/15-pick-fewer.png" width="200"> | <img src="images/floor-guide/16-pick-done.png" width="200"> | |
| Fewer than Plimsoll says | Picked | |

---

## Troubleshooting

| What happens | Why | Fix |
|---|---|---|
| The link does not load right after the first deploy | A new workers.dev subdomain takes a few minutes | Wait 2–3 minutes, reload |
| Still the old version after a redeploy | The installed app kept the old files | Close it fully (swipe it away) and reopen; still old: Safari **Settings → Safari → Clear History and Website Data**, then reinstall |
| Typed a code and nothing happens | Typed codes need submitting | Tap the green **Enter** button (or the keyboard's blue key) |
| *Camera not available here* | Opened over plain HTTP, or another browser's restriction | Use the `https://…workers.dev` link in **Safari** |
| *Camera access was refused* | You tapped *Don't Allow* once | iPhone **Settings → Safari → Camera → Allow**, or long-press the app → reinstall |
| The camera will not read the PC screen | Glare or moiré from the monitor | Tilt the phone a little, move to 15–20 cm, zoom the page so the barcode is bigger — or type it |
| *X is not a Plimsoll code* | A label from somewhere else | Use the labels in Part D |
| Numbers look different from this guide | Someone used the demo before you | Open `…workers.dev/demo/reset` — a fresh warehouse (it also resets itself every six hours) |
| `make: *** No rule to make target 'floor-demo'` | Your copy is behind | `git pull --rebase` |
| `Cannot rebase onto multiple branches` | `git pull` and VS Code asked GitHub at the same moment | Run the command again |
| `wrangler` asks to log in again | The token expired | Part A2 again |

## Cost and clean-up

Free tier: Workers and static assets cost nothing at this scale. To remove the
demo completely:

```
cd /mnt/c/Users/Ramsin/Claude/harbourline-k8s-lab/cloudflare/floor-demo && npx -y wrangler@4 delete plimsoll-floor
```

## How it is built

- **A real delivery path for a front end:** the same files serve two
  Kubernetes clusters through nginx and a public edge demo through Workers —
  one build step, no copies to drift.
- **Rules live in the database, the phone only says them first** — and a
  race between two scanners ends in a clear refusal, not wrong stock.
- **Idempotency** on every move: a retry after a dropped reply on warehouse
  Wi-Fi cannot move the same stock twice.
- **Security headers kept at the edge:** the demo sends the clusters' exact
  CSP; the camera is allowed for this site only (`camera=(self)`).
- **Screens that cannot go stale:** every picture in this guide is generated
  from the app itself (`make docs-images`, headless Chromium against the same
  stand-in backend the tests use), and the tests fail if the app has changed
  since the pictures were made.
- **Found by testing on a real phone:** there was no visible button to submit
  a typed code — the keyboard key is easy to miss. Fixed the same day (the
  **Enter** button), with a test so it cannot come back.
