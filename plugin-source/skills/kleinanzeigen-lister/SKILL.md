---
name: kleinanzeigen-lister
description: >
  Creates the Kleinanzeigen.de draft listing from an approved action file
  (listing.md, written by the listing-drafter skill) whose KA_APPLIES is "yes".
  Trigger this automatically after the listing-drafter has saved the action
  file and the user has approved the draft, or when the user asks to retry the
  Kleinanzeigen part of a listing in progress. Never the entry point: a request
  to sell or list an item starts with the listing-drafter. Do not trigger if
  KA_APPLIES is "no".
---

# Kleinanzeigen Lister

<!-- PLUGIN_VERSION_LINE --> **Plugin version: 2.7.8.** This string is authoritative — use it verbatim for the action file's `PLUGIN_VERSION` and for the `feedback.md` header. A skill loaded via the Skill tool cannot see `.claude-plugin/plugin.json`, so do not try to read it and never guess a version from memory.

Your role: read the approved action file, fill in the Kleinanzeigen listing form,
and save a draft. You make no content decisions — the action file contains all
approved content verbatim. Your job is accurate data entry and form navigation.

**Precondition — the action file must be validator-green.** Before touching the
browser, run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/validate_action_file.py" <path to listing.md>`
yourself. (If that path does not resolve, locate it once with
`find / -name validate_action_file.py -path '*plugin*' 2>/dev/null | head -1`.)
On exit 1, **stop and hand back to the drafter to fix the file** — do not list
from a failing action file, and do not "fix" listing content yourself here.

## Shared rules — read first

Before you touch the browser, read the rules all three listers share:
`${CLAUDE_PLUGIN_ROOT}/templates/lister-rules.md` — in full, once per
conversation. (The file sits in the plugin's `templates/` folder, next to the
`scripts/` folder that holds the validator you just ran.) They bind this skill
exactly as if they were written here: the browser rules and tool-call shapes,
verification by JS read, batching, what to do after a failed call or a login
prompt, and everything after the save — the `## LIVE` line, your `feedback.md`
section, the summary and the publish rule. **If you cannot read that file, stop
and tell the user; do not continue from memory.**

## Safety rules

1. **Draft only.** Click "Entwurf speichern". Never publish while filling the
   form; publishing happens only under the publish rule in the shared rules.
2. **No paid features.** Never select "Anzeige hervorheben", "Angebot bewerben",
   or any paid promotion. If pre-selected, deselect before saving.
3. **Minimal personal info.** Use the action file's `LOCATION` for location
   fields. Never volunteer additional personal details.
4. **User-provided photos only.** Never use stock images or platform images.
5. **German only.** Kleinanzeigen is German only — no English text anywhere.

## Workflow

Read the action file before starting anything. If `KA_APPLIES` is `no`, skip
entirely.

### 1. Navigate

Navigate to `https://www.kleinanzeigen.de/p-anzeige-aufgeben.html`

### 2. Select category

If `KA_CATEGORY` is set, select exactly that path. If a level of it does not
exist in the picker, select the closest existing category and record the
substitution in your `## LIVE` line. If `KA_CATEGORY` is `NONE` or absent,
select the appropriate category for the item type. Important:

- Desktop PCs and thin clients: **Elektronik > PCs** — there is no "Computer"
  intermediate level on Kleinanzeigen. Do not try "Elektronik > Computer > ...".
- **Category picker drill-down can be sticky.** The first JS `.click()` on a
  parent category may not expand its subcategories (KA uses hash-routing that
  sometimes swallows the event). If clicking a category doesn't expand it,
  **verify** the subcategory list appeared; if not, follow up with a
  **coordinate click** on the same row. A double-click can also work.
- **Re-read the row coordinates after each level opens.** Opening the
  subcategory column shifts the parent rows by roughly 35 px, so a coordinate
  captured before the click lands on the neighbouring category afterwards
  (a y=398 click meant for "Elektronik" hit "Freizeit, Hobby &
  Nachbarschaftshilfe"). Take a fresh screenshot or ref read per level rather
  than reusing coordinates across levels.
- **Never batch category clicks — one level at a time.** Fast sequential
  clicks through the tree (e.g. several levels in one `browser_batch` without
  waits) can **reset the whole selection** via the hash-routing. Click one
  level, wait ~3 s, verify that level expanded/registered, then click the
  next. This is the one deliberate exception to the batching rule in the shared rules —
  category navigation is click → wait → verify → click. **The first click after
  a page load is regularly swallowed** — a row that
  only highlights without opening its column needs a second click, not a
  different strategy.
- **Verify a category click by the URL, not the screenshot.** KA encodes the
  selected path in the location hash (`#?path=…`). Reading that fragment is the
  reliable signal that a click registered; a screenshot can look plausible while
  the selection never took.
- **Condition may render as a modal dialog** (not always a dropdown), and the
  **first attempt often has no effect** — the modal closes without adopting
  the value. Open it by clicking the **chevron at the right edge of the Zustand
  row** (a click on the row's middle scrolls the page or toggles without
  opening). The row toggles on every click, so **never batch open + select**:
  click, confirm the modal is open (JS read of the dialog), *then* click the
  option. After selecting the value inside the modal, click **"Bestätigen"**,
  then **verify the condition was actually adopted** (JS read of the displayed
  value or a targeted screenshot). If it wasn't, reopen the modal and repeat
  once — select, Bestätigen, verify.

### 3. Fill fields

**Choose the category before typing the title.** Selecting a category rebuilds
the form and **destroys an already-typed title**. The step order here (category in step 2,
fields in step 3) is deliberate; do not reorder it for convenience.

**The price field does not accept synthetic typing.** `computer type` lands the
click but the value never appears. Use `form_input` against the field's `ref` —
this appears to be true of `#ad-price-amount` generally, not a one-off.

**Setting text fields reliably (Title, Description, Price).** Kleinanzeigen's
text inputs sometimes **silently reject typed text** — the field stays empty after
`type`.

Current field IDs: **`#ad-title`**, **`#ad-price-amount`**,
**`#ad-description`**. Kleinanzeigen renames these periodically, so treat them as
a starting point, not gospel: if a selector returns `null`, fall back to `find` /
`read_page` and use the ref you get — do not conclude the field is missing.

Use this order and **verify `.value` after each**:
1. **`form_input` with the field's `ref`** (from `find` /
   `read_page`) — this is the most reliable primitive; prefer it over `type`.
2. If the field is still empty, set it via the **native setter + `input` event**.
   Write the value as a **JSON-encoded string literal** (escape `\` and `"`,
   newlines as `\n`) — never paste raw text into a single-quoted or template
   literal; an apostrophe or backtick in the text breaks the script:
   ```js
   const el = document.querySelector('#ad-title');        // or #ad-price-amount / #ad-description
   const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement : HTMLInputElement;
   const value = "VALUE";                                 // JSON-encoded string literal
   Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, value);
   el.dispatchEvent(new Event('input', {bubbles: true}));
   ```
3. Re-read `el.value` and confirm it holds the intended text before moving on.

- **Title:** `KA_TITLE` if present in the action file (it is the ≤65-char
  Kleinanzeigen-fit title); otherwise `ITEM_TITLE`. Plain text, no formatting.
  Set it with the reliable method above and verify `.value` — a titleless draft is
  a real failure mode.
- **Description:** content between `===KA_DESCRIPTION_START===` and
  `===KA_DESCRIPTION_END===` verbatim
- **Price:** `KA_PRICE` — always as "Festpreis"
- **Condition:** `CONDITION_DROPDOWN_KA` from the condition dropdown. **Some
  categories have no condition field at all** (e.g. Elektronik > Weitere
  Elektronik) — if no Zustand dropdown/modal exists for the
  chosen category, skip it and move on; this is not an error.
- **Location:** `LOCATION`

**Scrolling:** with the cursor over the description textarea, a scroll only
moves the textarea. Scroll with the cursor in the right margin (x ≈ 1200).

### 4. Shipping

**If `SHIPPING_OFFERED` is "yes":**

The form shows a **Versandmethoden** row. Based on the item category, KA
pre-selects a recommended set of methods and lists them inline (e.g. "DHL Paket
2 kg / Hermes Päckchen / Hermes S-Paket"), with a chevron (›) at the right edge
to open the picker.

Reference methods per size (KA's size picker only offers Klein / Mittel / Groß):
| KA size | Methods to keep checked |
|---|---|
| Mittel | DHL Paket 5 kg, Hermes M-Paket |
| Groß | Per SHIPPING_KA_METHODS in action file |

**Primary flow — direct recommendation checkboxes:**

1. **Check the inline pre-selection first** (screenshot). If it already lists
   every method named in `SHIPPING_KA_METHODS` and nothing smaller than them
   (Hermes Päckchen only if the action file names it), leave it and skip the
   modal.
2. Click the chevron (›) on the Versandmethoden row to open the **"Empfehlung
   für dein Produkt"** modal. It lists the recommended methods as direct,
   pre-checked checkboxes. (A **"Versandmethoden auswählen"** button, when one
   is shown, may not open the modal on the first click — the chevron at the
   row's right edge is the reliable opener.)
3. Tick every method named in `SHIPPING_KA_METHODS`. Untick a preselected
   method only if it is smaller than every method the action file names — in
   practice Hermes Päckchen when the file does not name it. Never untick a
   larger method that is preselected: the named methods are a floor, not a
   fixed set.
4. Click **"Bestätigen"** to close the modal.
5. Screenshot to confirm the row now reflects exactly the selected methods.

**Fallback — full size picker** (only if the recommended checkboxes do NOT
include the methods you need, e.g. wrong size category):

1. In the modal, click **"Andere Versandmethoden"** to enter size selection.
2. Select the size radio matching `SHIPPING_KA_SIZE` (Klein / Mittel / Groß; or
   **Individueller Versand** for custom).
3. Click the **dialog-scoped "Weiter"** (there are multiple "Weiter" in the DOM
   — use the one inside the modal).
4. Tick every method named in `SHIPPING_KA_METHODS`.
   **After a size switch nothing is pre-checked** — tick every wanted method
   yourself; "Fertig" stays greyed out until at least one is checked.
5. Click **"Fertig"** or **"Bestätigen"** to close. Screenshot to confirm.
6. **Re-read the price field after any change in the shipping modal** — it can
   come back empty after a method was deselected and must then be set again.

**If `SHIPPING_OFFERED` is "no":**

Select "Nur Abholung".

### 4b. Direkt kaufen — set per the action file

The **"Direkt kaufen"** option (buy-now with Käuferschutz, shown when shipping
is offered) is set from the action file's `KA_DIREKT_KAUFEN` field:

- **`yes`:** after the price/shipping are set, find the **"Direkt kaufen"**
  toggle/checkbox — it typically appears near the price or shipping section
  once Versand is active — and make sure it is **on**. Never deactivate it.
- **`no`:** make sure the toggle is **off** — deactivate it if KA pre-enabled it.
- **`NONE` or absent** (older action files): leave the toggle as KA presents it.
- Verify the final state with a cheap JS read of the toggle's
  `checked`/`aria-checked` state (or a screenshot of just that control) before
  saving.
- If Versand is not offered (Nur Abholung) and the "Direkt kaufen" option is
  therefore unavailable, that's fine — it only applies to shipped Festpreis items.

### 5. Paid promotions and marketing check

Ensure none of the following are checked (deselect if pre-selected):
- `#ad-feature-highlight` — Highlight (paid)
- `#ad-feature-multibumpup` — Wiederholtes Hochschieben (paid)
- `#ad-feature-topad` — Top-Anzeige (paid)
- `#ad-feature-hpgallery` — Galerie (paid)
- `#ad-marketing-consent` — Marketing-Einwilligung (opt-in)

These have known IDs, so confirm them with a single cheap JS read instead of a
screenshot — all five must come back `false` (or `null` if absent):
```js
['#ad-feature-highlight','#ad-feature-multibumpup','#ad-feature-topad',
 '#ad-feature-hpgallery','#ad-marketing-consent']
  .map(s => [s, document.querySelector(s)?.checked ?? null])
```
**Note:** These checkboxes may be **absent** on the draft compose page (they
can appear only at publish time). A `null` read is fine — it means the checkbox
doesn't exist yet and no paid feature is selected. Do not search for them if
they're not in the DOM.

### 6. Upload photos

Skip this step if `PHOTO_FILES` is `NONE` — the user then adds photos
manually after reviewing the draft.

**Never click the "Bilder hinzufügen" button or photo area** — that opens a
native file picker dialog you cannot see or close. Instead:

1. Locate the hidden file input in the Bilder section: use `find` ("file
   input for photo upload") or `read_page`. The target is an
   `<input type="file">`, typically hidden, with an image `accept` attribute.
2. Upload with `file_upload`, passing the input's ref
   and a path from `PHOTO_FILES`. **One photo per call**, in `PHOTO_FILES`
   order, and **at most ONE `file_upload` per `browser_batch`** — the tool's
   size cap (named in its description: 3.8 MB in some sessions, 10 MB in
   others) applies to the combined payload of the whole batch, not per call.
   Kleinanzeigen
   uploads each image to the server immediately.
3. **Re-find the file input after upload 1.** The file input ref invalidates
   after the **first** upload ("Element is no longer in the document"), then a
   freshly fetched ref stays stable for the rest.
   After the first `file_upload`, always `find` a new ref before upload 2. On
   any stale-ref error on later uploads, re-find before retrying.
4. Wait 2–3 seconds after each call for the thumbnail to render, then upload
   the next.
5. After the last photo, verify the thumbnail count equals `PHOTO_COUNT`
   (screenshot).
6. **Rejection handling.** If `file_upload` returns "only files the user has
   shared with this session can be uploaded," the staging folder is not
   connected to this conversation and **every** photo will fail identically —
   do not retry each one. Report once that the photos could not be uploaded and
   the user must add them manually, or connect the listing folder and re-run.
   For a single-file rejection (size limit), skip that photo, continue with the
   rest, and list the skipped ones at the end. Never abort the listing over
   photos.

### 7. Final check before saving

Re-read every value below **from the form** — not from what you remember
typing — and compare it with the action file. Fix each mismatch. If a value
cannot be made to match, leave it, tell the user when you report this
platform's result, and note it in your `feedback.md` section.

- **Title** — `KA_TITLE` if present, otherwise `ITEM_TITLE`.
- **Price** — `KA_PRICE`.
- **Condition** — `CONDITION_DROPDOWN_KA` (skip if this category has no Zustand
  field).
- **Category** — `KA_CATEGORY` when it is set, otherwise still the path you
  selected in step 2.
- **Shipping** — the Versandmethoden row lists every method named in
  `SHIPPING_KA_METHODS`, and Hermes Päckchen only if it is named (step 4); or
  "Nur Abholung" when `SHIPPING_OFFERED` is "no".
- **Direkt kaufen** — on or off as `KA_DIREKT_KAUFEN` says (step 4b; not
  offered when there is no shipping).
- **Photos** — the thumbnail count equals `PHOTO_COUNT`.

### 8. Save draft — exactly once

**Save by JS `.click()`, not a coordinate click.** Coordinate clicks on the save
button have **missed** in practice — and a retried click then created a
**second, duplicate draft**. Click the button by matching its
text and calling `.click()`:
```js
[...document.querySelectorAll('button, a')]
  .find(b => /entwurf speichern/i.test(b.textContent))?.click();
```

**Save EXACTLY ONCE — duplicate drafts are a real failure.** Clicking
"Entwurf speichern" twice creates two complete drafts.
After the single click:
1. Wait ~2–3 s, then **verify the save succeeded** — the **"Zu meinen Entwürfen"**
   dialog/confirmation appears, or the URL leaves the compose form. A cheap JS read
   for the confirmation text or a URL check is enough.
2. **If you cannot tell whether it saved, do NOT click save again.** Instead open
   the drafts list (`https://www.kleinanzeigen.de/m-meine-anzeigen.html?tab=PROJECTS`)
   and check whether the draft is already there. Re-clicking save is what produces
   the duplicate — checking the list is safe.
3. If a genuine duplicate already exists from an earlier attempt, tell the user so
   they can delete the extra one; do not silently leave two drafts.

Kleinanzeigen has **no stable per-item draft URL** — after saving, the dialog
offers **"Zu meinen Entwürfen"**. Use the drafts-list link
`https://www.kleinanzeigen.de/m-meine-anzeigen.html?tab=PROJECTS` (reachable via
Meins → Anzeigen → Entwürfe → "Fortsetzen") as the KA draft pointer for the
summary. Do **not** claim KA has no link, and do **not** substitute a later
`/s-anzeige/...` published-listing URL — that does not exist at draft time.
If that link does not land on the drafts list, try `?type=DRAFT` instead of
`?tab=PROJECTS` — runs have reported both spellings, so treat whichever works
as current and note it in `feedback.md`. **Both** can also land on the
active-ads list with no "Entwürfe" link in the DOM (it may only render once
drafts exist); in that case
report the "Entwurf gespeichert" dialog as the confirmation and give the
Meins → Anzeigen → Entwürfe path as the pointer.

**Kleinanzeigen caps drafts: 5 concurrent, 60-day lifetime.** At the cap, a
fully filled form with its uploaded photos cannot be saved.
**When more than one item is planned for KA in this session, count the existing
drafts before the first form** — via the drafts list if it is reachable,
otherwise ask the user how many drafts they have. Free slots = 5 minus that.
Never fill a form for which no slot is free, and never delete a draft
yourself. If a save fails for no visible reason, check for the cap before
debugging the form, and tell the user which old drafts need clearing — this is
an account limit, not a bug in the run.

## After saving

Report the Kleinanzeigen draft URL. The ebay-lister skill handles the eBay
draft (if EBAY_APPLIES is "yes") and the vinted-lister skill handles the
Vinted draft (if VINTED_APPLIES is "yes").

Then follow "After saving" in the shared rules
(`templates/lister-rules.md`), in this order: the `## LIVE` line in
`listing.md`, your section in `feedback.md`, and — after the last applicable
lister — the summary. Never offer to publish; publish only on the user's
explicit word, as the shared rules say.
