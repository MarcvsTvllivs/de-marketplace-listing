#!/usr/bin/env python3
"""Self-check for plugin-source/scripts/validate_action_file.py.

    python3 evals/test_validate_action_file.py

Stdlib only, no framework. Every case is the golden fixture with ONE thing
changed, and states what the validator must then say. scripts/release.sh runs
this right after the golden-fixture gate, so a release fails when a check
stops firing or a legitimate file stops passing.

When you add or change a check, add its case here in the same commit.
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAL = os.environ.get("VALIDATOR") or os.path.join(ROOT, "plugin-source", "scripts", "validate_action_file.py")
with open(os.path.join(ROOT, "evals", "fixtures", "sample-action-file.md"), encoding="utf-8") as _f:
    GOLD = _f.read()
with open(os.path.join(ROOT, "evals", "fixtures", "test-config.md"), encoding="utf-8") as _f:
    CFG = _f.read()

TITLE = "Logitech MX Master 3S Wireless Maus"
TITLE_EN = "Logitech MX Master 3S Wireless Mouse"
COND_DE = "Gebraucht mit Gebrauchsspuren aber voll funktionsfähig."
COND_EN = "Used with signs of wear but fully functional."
LONG = "Logitech MX Master 3S kabellose Maus mit Empfänger und Kabel in Graphit, sehr leise Klicks"  # 90 chars
SANDBOX = "/mnt/user-data/uploads/L/Listings/2026-01-01-item/"  # a path that exists in another environment only


def run(text=GOLD, cfg=CFG, photos=(), raw=None):
    """Validate `text` against `cfg` (None = no config reachable) in a scratch
    listing folder; `photos` are staged next to listing.md. Returns (exit code, output)."""
    with tempfile.TemporaryDirectory() as d:
        item = os.path.join(d, "Listings", "2026-01-01-item")
        os.makedirs(item)
        action = os.path.join(item, "listing.md")
        with open(action, "wb") as f:
            f.write(raw if raw is not None else text.encode("utf-8"))
        for name in photos:
            with open(os.path.join(item, name), "wb") as f:
                f.write(b"\xff\xd8\xff\xe0")
        cmd = [sys.executable, "-B", VAL, action]
        if cfg is not None:
            config = os.path.join(d, "config.md")
            with open(config, "w", encoding="utf-8") as f:
                f.write(cfg)
            cmd.append(config)
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


# ---- helpers; each one fails loudly when the fixture no longer has what it edits ----
def setf(key, val, text=GOLD):
    out, n = re.subn(rf"^{key}:.*$", lambda m: f"{key}: {val}", text, count=1, flags=re.M)
    assert n == 1, f"fixture has no field {key}"
    return out


def setmany(text=GOLD, **fields):
    for key, val in fields.items():
        text = setf(key, val, text)
    return text


def drop(key, text=GOLD):
    out, n = re.subn(rf"^{key}:.*\n", "", text, count=1, flags=re.M)
    assert n == 1, f"fixture has no field {key}"
    return out


def rep(old, new, text=GOLD):
    assert old in text, f"fixture lacks {old[:50]!r}"
    return text.replace(old, new, 1)


def block(name, text=GOLD):
    return re.search(rf"==={name}_START===\n(.*?)\n==={name}_END===", text, re.S).group(1)


def inblock(name, fn, text=GOLD):
    old = block(name, text)
    new = fn(old)
    assert new != old, f"edit did not change the {name} block"
    return text.replace(f"==={name}_START===\n{old}\n", f"==={name}_START===\n{new}\n", 1)


def without_block(name, text=GOLD):
    out, n = re.subn(rf"==={name}_START===\n.*?\n==={name}_END===\n\n?", "", text, count=1, flags=re.S)
    assert n == 1, f"fixture has no {name} block"
    return out


def cfg(key, val, text=CFG):
    return setf(key, val, text)


def photo_paths(*names, root=SANDBOX):
    return ", ".join(root + n for n in names)


# ---- derived fixtures: the legitimate shapes besides the golden one ----
GERMAN_ONLY = setf("CONDITION_TEXT_EN", "NONE",
                   inblock("VINTED_DESCRIPTION", lambda b: b.split("\n\n---\n\n")[0],
                           inblock("EBAY_DESCRIPTION", lambda b: b.split("\n<hr>\n")[0])))
ENGLISH_ONLY = setf("VINTED_TITLE", TITLE_EN,
                    inblock("VINTED_DESCRIPTION", lambda b: b.split("\n\n---\n\n")[1],
                            inblock("EBAY_DESCRIPTION", lambda b: b.split("\n<hr>\n")[1])))
NO_EBAY = setmany(without_block("EBAY_DESCRIPTION"), EBAY_APPLIES="no", EBAY_PRICE="NONE",
                  EBAY_CONDITION="NONE", SHIPPING_EBAY_POLICY="NONE", EBAY_RETURNS="NONE",
                  LISTING_TYPE="NONE", EBAY_QUANTITY="NONE")
NO_KA = setmany(without_block("KA_DESCRIPTION"), KA_APPLIES="no", KA_PRICE="NONE", CONDITION_DROPDOWN_KA="NONE",
                SHIPPING_KA_SIZE="NONE", SHIPPING_KA_METHODS="NONE", KA_DIREKT_KAUFEN="NONE")
PICKUP_ONLY = rep("Abholung in Musterstadt-Altstadt oder Versand nach Vorkasse.", "Abholung in Musterstadt-Altstadt.",
                  setmany(without_block("VINTED_DESCRIPTION", NO_EBAY), VINTED_APPLIES="no",
                          SHIPPING_OFFERED="no", SHIPPING_SCOPE="NONE", SHIPPING_KA_SIZE="NONE",
                          SHIPPING_KA_METHODS="NONE", KA_DIREKT_KAUFEN="NONE", VINTED_PACKAGE_SIZE="NONE"))
ONE_SMALL = rep("</small></p>\n<p><small>Subject to prior sale.", "<br><br>Subject to prior sale.",
                rep("</small></p>\n<p><small>Zwischenverkauf vorbehalten.", "<br><br>Zwischenverkauf vorbehalten."))
GROSS = setmany(SHIPPING_KA_SIZE="Groß", SHIPPING_EBAY_POLICY="Paket bis 31,5 kg DE & EU",
                SHIPPING_KA_METHODS="Hermes L-Paket, DHL Paket 10 kg, DHL Paket 20 kg, DHL Paket 31,5 kg")
NO_POLICIES = re.sub(r"^ebay_shipping_policies:\n(?:[ \t]+.*\n)+", "", CFG, flags=re.M)
assert "ebay_shipping_policies" not in NO_POLICIES
QUOTED = CFG  # what a hand-edited config plausibly looks like
for _old, _new in (("platforms: ebay, kleinanzeigen, vinted", "platforms: eBay, Kleinanzeigen, Vinted"),
                   ("disclaimers: yes", "disclaimers: 'Yes'"),
                   ("pickup_area: Musterstadt-Altstadt", 'pickup_area: "Musterstadt-Altstadt"'),
                   ("standard: Paket bis 5 kg DE & EU", 'standard: "Paket bis 5 kg DE & EU"')):
    QUOTED = rep(_old, _new, QUOTED)

# ---- name: (action file, config, text an ERROR line must contain) — exit code must be 1 ----
MUST_ERROR = {
    "round Vinted price under the psychological style": (setf("VINTED_PRICE", "45"), CFG, "VINTED_PRICE '45' must end in .99"),
    # titles
    "ITEM_TITLE over 80": (setf("ITEM_TITLE", LONG), CFG, "ITEM_TITLE is"),
    "Kleinanzeigen title over 65": (setf("ITEM_TITLE", LONG[:66]), CFG, "effective Kleinanzeigen title"),
    "Vinted title over 50": (setf("ITEM_TITLE", LONG[:52]), CFG, "effective Vinted title"),
    "expiry date in a title": (setf("ITEM_TITLE", "Fujifilm instax mini Film 10 Fotos abgelaufen 12/2020"), CFG,
                               "ITEM_TITLE carries an expiry date"),
    "expiry year in the Vinted title": (setf("VINTED_TITLE", "Instax mini Film, MHD 2021"), CFG,
                                        "VINTED_TITLE carries an expiry date"),
    # prices, enums, fields
    "eBay price not .99": (setf("EBAY_PRICE", "44.50"), CFG, "must end in .99"),
    "eBay price with a comma": (setf("EBAY_PRICE", "44,99"), CFG, "not a valid price"),
    "Kleinanzeigen price with cents": (setf("KA_PRICE", "44.99"), CFG, "whole euro"),
    "enum value": (setf("SHIPPING_KA_SIZE", "Sehr Klein"), CFG, "SHIPPING_KA_SIZE"),
    "missing field": (drop("LOCATION"), CFG, "missing field: LOCATION"),
    "field twice with different values": (rep("KA_PRICE: 45", "KA_PRICE: 99\nKA_PRICE: 45"), CFG, "KA_PRICE appears twice"),
    "Auktion without a start price": (setf("LISTING_TYPE", "Auktion"), CFG, "AUCTION_START_PRICE"),
    "quantity 0": (setf("EBAY_QUANTITY", "0"), CFG, "EBAY_QUANTITY"),
    "PLUGIN_VERSION not a version": (setf("PLUGIN_VERSION", "unbekannt"), CFG, "is not a version"),
    "PLUGIN_VERSION newer than the plugin": (setf("PLUGIN_VERSION", "99.0.0"), CFG, "is newer than the plugin"),
    "EAN check digit": (setf("EBAY_CATALOG_EAN", "5099206099112"), CFG, "not a valid EAN"),
    # NONE follows the platform
    "NONE while Vinted applies": (setf("VINTED_CONDITION", "NONE"), CFG, "VINTED_APPLIES=yes but VINTED_CONDITION is NONE"),
    "LISTING_TYPE NONE while eBay applies": (setf("LISTING_TYPE", "NONE"), CFG, "EBAY_APPLIES=yes but LISTING_TYPE is NONE"),
    "CONDITION_DROPDOWN_KA NONE while Kleinanzeigen applies": (setf("CONDITION_DROPDOWN_KA", "NONE"), CFG,
                                                               "KA_APPLIES=yes but CONDITION_DROPDOWN_KA is NONE"),
    "English condition sentence missing (bilingual)": (setf("CONDITION_TEXT_EN", "NONE"), CFG, "CONDITION_TEXT_EN is NONE"),
    "platform not in the config": (GOLD, cfg("platforms", "ebay, kleinanzeigen"), "not in the seller config's platforms"),
    # shipping
    "no shipping, Vinted still listed": (setf("SHIPPING_OFFERED", "no"), CFG, "requires VINTED_APPLIES=no"),
    "policy not in the config": (setf("SHIPPING_EBAY_POLICY", "Standard DE & EU"), CFG, "not a configured eBay policy"),
    "eBay without policies in the config": (GOLD, NO_POLICIES, "has no ebay_shipping_policies"),
    "letter tier without Hermes Päckchen": (setf("SHIPPING_EBAY_POLICY", "Maxibrief DE & EU"), CFG, "lacks 'Hermes Päckchen'"),
    "Hermes Päckchen without Hermes S-Paket": (setf("SHIPPING_KA_METHODS", "Hermes Päckchen, DHL Paket 2 kg"), CFG,
                                              "without Hermes S-Paket (letter-sized Klein = Hermes Päckchen + DHL Paket 2 kg + Hermes S-Paket"),
    "Hermes Päckchen without DHL Paket 2 kg": (setf("SHIPPING_KA_METHODS", "Hermes Päckchen, Hermes S-Paket"), CFG,
                                              "without DHL Paket 2 kg"),
    "Vinted package smaller than the Kleinanzeigen size": (
        setmany(SHIPPING_KA_SIZE="Mittel", SHIPPING_KA_METHODS="DHL Paket 5 kg, Hermes M-Paket", VINTED_PACKAGE_SIZE="Klein"),
        CFG, "is smaller than SHIPPING_KA_SIZE"),
    # photos
    "photo count mismatch": (setf("PHOTO_FILES", photo_paths("01.jpg")), CFG, "PHOTO_COUNT is 3"),
    "HEIC recorded under a path not visible here": (setf("PHOTO_FILES", photo_paths("01.heic", "02.jpg", "03.jpg")), CFG,
                                                    "not upload-safe"),
    "photos recorded under /tmp": (setf("PHOTO_FILES", photo_paths("01.jpg", "02.jpg", "03.jpg", root="/tmp/listings/x/")), CFG,
                                   "session-local /tmp copy"),
    # description blocks
    "block missing while its platform applies": (without_block("VINTED_DESCRIPTION"), CFG, "VINTED_DESCRIPTION block is missing"),
    "block twice": (GOLD + "\n===KA_DESCRIPTION_START===\nAnderer Text\n===KA_DESCRIPTION_END===\n", CFG,
                    "KA_DESCRIPTION block appears more than once"),
    "no <hr> on eBay": (rep("<hr>\n", ""), CFG, "exactly one <hr>"),
    "no --- on Vinted": (rep("\n---\n", "\n"), CFG, "exactly one '---' line"),
    "bilingual file under german-only": (GOLD, cfg("languages", "german-only"), "although languages is german-only"),
    "bilingual file under english-only": (GOLD, cfg("languages", "english-only"), "although languages is english-only"),
    "HTML in the Kleinanzeigen text": (inblock("KA_DESCRIPTION", lambda b: b.replace("Lieferumfang:", "<b>Lieferumfang</b>:")), CFG,
                                       "KA description contains HTML"),
    "Vinted text over 2000": (inblock("VINTED_DESCRIPTION", lambda b: b.replace("MagSpeed-Scrollrad.", "MagSpeed-Scrollrad. " + "x" * 1500, 1)),
                              CFG, "hard limit 2000"),
    "backtick": (rep("<p>Lieferumfang:", "<p>`Lieferumfang`:"), CFG, "backtick"),
    "placeholder left in a block": (rep(f"<p>{COND_EN}</p>", "<p>{CE}</p>"), CFG, "unreplaced placeholder '{CE}'"),
    "Kleinanzeigen first line is not the title": (rep(f"===KA_DESCRIPTION_START===\n{TITLE}", "===KA_DESCRIPTION_START===\nAnderer Titel"),
                                                 CFG, "KA description first line"),
    "'@' in the Kleinanzeigen text": (inblock("KA_DESCRIPTION", lambda b: b.replace("Lieferumfang:", "Auflösung 4K@60Hz. Lieferumfang:")),
                                      CFG, "KA description contains '@'"),
    "pickup line names another place": (rep("Abholung in Musterstadt-Altstadt oder", "Abholung in Musterstadt oder"), CFG,
                                        "must name the configured pickup_area"),
    "condition sentence paraphrased": (inblock("KA_DESCRIPTION", lambda b: b.replace(COND_DE, "Gebraucht, läuft aber einwandfrei.")),
                                       CFG, "KA_DESCRIPTION does not contain CONDITION_TEXT_DE"),
    "German typed without umlauts": (inblock("KA_DESCRIPTION", lambda b: b.replace("Lieferumfang:", "Ideal fuer das Buero. Lieferumfang:")),
                                     CFG, "German written without umlauts"),
    # disclaimers
    "eBay disclaimer altered by one letter": (rep("Schadenersatzansprüche", "Schadensersatzansprüche"), CFG, "German disclaimer ¶1 not verbatim"),
    "English eBay disclaimer outside <small>": (
        rep("<p><small>This item is sold without any warranty.", "<p>This item is sold without any warranty.").replace(
            "or health.</small></p>", "or health.</p>"), CFG, "wrap the English disclaimer in <small>"),
    "Kleinanzeigen carries the eBay disclaimer variant": (
        rep("Zwischenverkauf bleibt stets vorbehalten. Vertragsannahme erfolgt bei Versand durch Absendung, "
            "bei Abholung durch Übergabe.", "Zwischenverkauf vorbehalten."), CFG, "KA-specific"),
    # the config is required
    "no seller config": (GOLD, None, "no seller config"),
}

# ---- name: (action file, config[, photos staged next to it][, text no WARN/ERROR line may contain]) — exit code must be 0 ----
MUST_PASS = {
    "golden fixture": (GOLD, CFG),
    "german-only": (GERMAN_ONLY, cfg("languages", "german-only")),
    "english-only (Kleinanzeigen stays German)": (ENGLISH_ONLY, cfg("languages", "english-only")),
    "pricing_style verbatim with round prices": (setmany(EBAY_PRICE="45", VINTED_PRICE="45"), cfg("pricing_style", "verbatim")),
    "one <small> per language": (ONE_SMALL, CFG),
    "one <small> under german-only": (inblock("EBAY_DESCRIPTION", lambda b: b.split("\n<hr>\n")[0],
                                               setf("CONDITION_TEXT_EN", "NONE", inblock("VINTED_DESCRIPTION", lambda b: b.split("\n\n---\n\n")[0], ONE_SMALL))),
                                      cfg("languages", "german-only")),
    "<small><p>… around a disclaimer": (GOLD.replace("<p><small>", "<small><p>").replace("</small></p>", "</p></small>"), CFG),
    "condition sentence behind a label, lower case": (
        rep(f"<p>{COND_EN}</p>", "<p>Condition: used with signs of wear but fully functional.</p>"), CFG, (), "CONDITION_TEXT"),
    "Klein on Kleinanzeigen, Mittel on Vinted (rigid item)": (setf("VINTED_PACKAGE_SIZE", "Mittel"), CFG, (), "VINTED_PACKAGE_SIZE"),
    "Vinted size 'Groß und schwer'": (setf("VINTED_PACKAGE_SIZE", "Groß und schwer", GROSS), CFG, (), "VINTED_PACKAGE_SIZE"),
    "Vinted weight tier '20 kg'": (setf("VINTED_PACKAGE_SIZE", "20 kg", GROSS), CFG, (), "VINTED_PACKAGE_SIZE"),
    "letter-sized item: three methods and the letter tier": (
        setmany(SHIPPING_EBAY_POLICY="Maxibrief DE & EU", SHIPPING_KA_METHODS="Hermes Päckchen, DHL Paket 2 kg, Hermes S-Paket"), CFG),
    "eBay not configured: its fields are NONE": (NO_EBAY, cfg("platforms", "kleinanzeigen, vinted", NO_POLICIES)),
    "Kleinanzeigen not configured: its fields are NONE": (NO_KA, cfg("platforms", "ebay, vinted")),
    "eBay does not apply but LISTING_TYPE is still written (older files)": (setf("LISTING_TYPE", "Sofort-Kaufen", NO_EBAY), CFG),
    "no shipping: Kleinanzeigen pickup only": (PICKUP_ONLY, CFG),
    "shipped listing without pickup": (rep("Abholung in Musterstadt-Altstadt oder Versand nach Vorkasse.", "Versand nach Vorkasse."), CFG),
    "later-added fields absent (older action file)": (drop("EBAY_RETURNS", drop("KA_DIREKT_KAUFEN", drop("EBAY_CATEGORY_HINT", drop("KA_CATEGORY")))), CFG),
    "categories recorded: a Kleinanzeigen path and an eBay category id": (
        setmany(KA_CATEGORY="Elektronik > PC-Zubehör & Software > Weiteres PC-Zubehör",
                EBAY_CATEGORY_HINT="Computer, Tablets & Netzwerk > Tastaturen, Mäuse & Pointing > Mäuse (caty 12345)"), CFG),
    "the listers' LIVE record after the last block is not read": (
        GOLD + '\n## LIVE\n2026-01-02 kleinanzeigen draft - price 999 category "Elektronik" changed: price 45 → 999\nKA_PRICE: 999\n',
        CFG, (), "KA_PRICE"),
    "VINTED_SHIPPING still present (retired, ignored)": (rep("VINTED_BRAND:", "VINTED_SHIPPING: DHL\nVINTED_BRAND:"), CFG),
    "older PLUGIN_VERSION": (setf("PLUGIN_VERSION", "2.5.6"), CFG),
    "defective item with the live eBay label": (
        setmany(EBAY_CONDITION="Als Ersatzteil / defekt", CONDITION_DROPDOWN_KA="Defekt", VINTED_CONDITION="Nicht voll funktionsfähig"),
        CFG, (), "eBay label"),
    "bare date in a title (magazine issue)": (GOLD.replace(TITLE, "Manager Magazin 10/2026"), CFG),
    "'abgelaufen' without a date in a title": (GOLD.replace(TITLE, "Instax mini Film 10 Fotos abgelaufen"), CFG),
    "HDMI in the Vinted title": (inblock("VINTED_DESCRIPTION", lambda b: b.replace(TITLE, "Logitech Maus mit HDMI WLAN Adapter", 1),
                                         setf("VINTED_TITLE", "Logitech Maus mit HDMI WLAN Adapter")), CFG, (), "Vinted title"),
    "config with quotes and capitals": (GOLD, QUOTED),
    "config with the standing answers": (
        GOLD, CFG.replace("languages:", "listing_type: fixed-price\nshipping_scope: DE+EU\nassume_functional: yes\nlanguages:", 1)),
    "photos next to the action file, recorded under a sandbox mount": (
        setf("PHOTO_FILES", photo_paths("01.jpg", "02.jpg", "03.jpg")), CFG, ("01.jpg", "02.jpg", "03.jpg"), "photo"),
}

# ---- name: (action file as text or bytes, config, text the message must contain) — exit code must be 2, no traceback ----
MUST_EXIT_2 = {
    "config with an unknown value": (GOLD, cfg("languages", "german"), "languages"),
    "config with an unknown listing_type": (GOLD, CFG.replace("languages:", "listing_type: sofort\nlanguages:", 1), "listing_type"),
    "config with a blank value": (GOLD, cfg("location_zip", ""), "location_zip"),
    "config with a blank policy tier": (GOLD, rep("  larger: Paket bis 10 kg DE & EU", "  larger:", CFG), "ebay_shipping_policies.larger"),
    "config platforms as a YAML list": (GOLD, cfg("platforms", "[ebay, kleinanzeigen, vinted]"), "platforms"),
    "config without frontmatter": (GOLD, CFG.replace("---\n", ""), "frontmatter"),
    "action file is not UTF-8": (GOLD.encode("latin-1", "replace"), CFG, "cannot read"),
}


def main():
    failed = []
    for name, (text, config, fragment) in MUST_ERROR.items():
        rc, out = run(text, config)
        if rc != 1 or not any(fragment in line for line in out.splitlines() if line.startswith("ERROR ")):
            failed.append(f"MUST_ERROR  {name}: exit {rc}, no ERROR line containing {fragment!r}")
    if run(GOLD, None)[1].count("ERROR ") != 1:
        failed.append("MUST_ERROR  no seller config: expected exactly one ERROR line")
    for name, case in MUST_PASS.items():
        text, config, photos, quiet = (list(case) + [(), None])[:4]
        rc, out = run(text, config, photos)
        noise = [line for line in out.splitlines() if quiet and line.startswith(("WARN ", "ERROR ")) and quiet in line]
        if rc != 0 or noise:
            shown = [line for line in out.splitlines() if line.startswith("ERROR ")] or noise
            failed.append(f"MUST_PASS   {name}: exit {rc}: {'; '.join(shown)[:200]}")
    if "default used" not in run(*MUST_PASS["later-added fields absent (older action file)"])[1]:
        failed.append("MUST_PASS   later-added fields absent: the defaults are not reported")
    for name, (text, config, fragment) in MUST_EXIT_2.items():
        rc, out = run(cfg=config, raw=text) if isinstance(text, bytes) else run(text, config)
        if rc != 2 or "Traceback" in out or fragment not in out:
            failed.append(f"MUST_EXIT_2 {name}: exit {rc}: {out.strip()[:160]}")
    for argv, what in (([], "no arguments"), (["/nonexistent/listing.md"], "unreadable action file"),
                       ([os.path.join(ROOT, "evals", "fixtures", "sample-action-file.md"), "/nonexistent/config.md"],
                        "explicit config path that does not exist")):
        r = subprocess.run([sys.executable, "-B", VAL] + argv, capture_output=True, text=True)
        if r.returncode != 2 or "Traceback" in r.stderr:
            failed.append(f"MUST_EXIT_2 {what}: exit {r.returncode}")
    total = len(MUST_ERROR) + 1 + len(MUST_PASS) + 1 + len(MUST_EXIT_2) + 3
    print(f"validator self-check: {total - len(failed)} of {total} cases ok")
    for line in failed:
        print("  FAIL", line)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
