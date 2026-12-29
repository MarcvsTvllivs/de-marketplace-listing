#!/usr/bin/env python3
"""Deterministic validator for listing action files (LISTING ACTION FILE v1).

Checks the machine-checkable rules of listing-drafter/SKILL.md: field
presence, enums, price formats, title rules, verbatim disclaimers,
description-block structure for the configured language mode, photo staging
(PHOTO_FILES formats, location, sizes, order), and cross-field logic. Rules
that need a look at the live platform (category leaves, condition options)
are left to the listers.

The seller config (.claude/de-marketplace-listing.local.md) is REQUIRED. It is
found by walking up from the action file, or passed as the second argument —
always pass it when you validate a copy of the action file that lives outside
the listing folder.

Usage:
    python3 validate_action_file.py <action-file.md> [seller-config.md]

Exit codes:
    0  pass (warnings allowed)
    1  one or more errors in the action file, or no seller config found
    2  the validator could not run: wrong arguments, an unreadable action
       file, or a seller config that is unreadable or has an unknown or
       blank value (the message names the key)
"""

import html
import json
import os
import re
import sys

MB = 1024 * 1024

REQUIRED_FIELDS = [
    "PLUGIN_VERSION",
    "ITEM_TITLE", "KA_TITLE", "VINTED_TITLE", "EBAY_PRICE", "KA_PRICE",
    "CONDITION_TEXT_DE", "CONDITION_TEXT_EN", "ZUSTANDSBESCHREIBUNG_DE",
    "EBAY_CONDITION", "CONDITION_DROPDOWN_KA", "LISTING_TYPE",
    "AUCTION_START_PRICE",
    "SHIPPING_OFFERED", "SHIPPING_SCOPE", "SHIPPING_KA_SIZE",
    "SHIPPING_KA_METHODS", "SHIPPING_EBAY_POLICY",
    "EBAY_CATALOG_PRODUCT",
    "EBAY_CATALOG_EAN",
    "PHOTO_COUNT", "PHOTO_FILES", "LOCATION",
    "EBAY_APPLIES", "KA_APPLIES", "VINTED_APPLIES", "VINTED_PRICE",
    "VINTED_CONDITION", "VINTED_CATEGORY", "VINTED_BRAND",
    "VINTED_BRAND_FALLBACK", "VINTED_COLOR", "VINTED_PLATFORM",
    "VINTED_MATERIAL", "VINTED_SIZE", "VINTED_PACKAGE_SIZE",
]
# Not required: EBAY_QUANTITY, EBAY_RETURNS, KA_DIREKT_KAUFEN and
# EBAY_CATEGORY_HINT joined the format later and get a default when an older
# action file lacks them (apply_defaults). VINTED_SHIPPING is retired — the
# Vinted form has no shipping-method control — and is ignored when present.
# KA_CATEGORY is optional free text; the Kleinanzeigen lister checks it against
# the live picker. Nothing after the last description block is read: the
# listers append their `## LIVE` record there.

ENUMS = {
    # NONE follows the platform (check_none_follows_platform): allowed here,
    # refused there while the field's platform applies.
    "CONDITION_DROPDOWN_KA": {"Neu", "Sehr Gut", "Gut", "In Ordnung", "Defekt", "NONE"},
    "LISTING_TYPE": {"Sofort-Kaufen", "Auktion", "NONE"},
    "SHIPPING_OFFERED": {"yes", "no"},
    "EBAY_APPLIES": {"yes", "no"},
    "KA_APPLIES": {"yes", "no"},
    "VINTED_APPLIES": {"yes", "no"},
    "SHIPPING_SCOPE": {"DE-only", "DE+EU", "NONE"},
    "SHIPPING_KA_SIZE": {"Klein", "Mittel", "Groß", "NONE"},
    "VINTED_CONDITION": {"Neu, mit Etikett", "Neu", "Sehr gut", "Gut",
                         "Zufriedenstellend", "Nicht voll funktionsfähig", "NONE"},
    # The Vinted form offers one of two sets, depending on the category: four
    # sizes or four weight tiers (read on the live form, 2026-12-27).
    "VINTED_PACKAGE_SIZE": {"Klein", "Mittel", "Groß", "Groß und schwer",
                            "5 kg", "10 kg", "20 kg", "30 kg", "NONE"},
    "VINTED_BRAND_FALLBACK": {"Markenname nutzen", "Keine Marke erkannt",
                              "Keine Marke", "NONE"},
    "KA_DIREKT_KAUFEN": {"yes", "no", "NONE"},
}

CONFIG_BASENAME = os.path.join(".claude", "de-marketplace-listing.local.md")

# Seller config, loaded and linted in main(). Required: without one main()
# reports a single error and stops, so every check below can rely on it.
CFG = None

# Enum-like config keys. Values are compared case-insensitively; an unknown or
# blank value stops the run with exit 2 and a message naming the key.
CONFIG_ENUMS = {
    "languages": {"bilingual", "german-only", "english-only"},
    "disclaimers": {"yes", "no"},
    "pricing_style": {"psychological", "verbatim"},
    "ka_direkt_kaufen": {"yes", "no"},
    "listing_type": {"fixed-price", "auction", "ask"},
    "shipping_scope": {"de+eu", "de-only", "ask"},
    "assume_functional": {"yes", "no"},
}

PLATFORM_FIELDS = {"ebay": "EBAY_APPLIES", "kleinanzeigen": "KA_APPLIES",
                   "vinted": "VINTED_APPLIES"}


class ConfigError(Exception):
    """The seller config cannot be used; reported as exit 2."""


def load_config(action_path, explicit=None):
    """Parse and lint the seller config's YAML frontmatter (flat keys plus one
    level of nesting for ebay_shipping_policies). Found by walking up from the
    action file unless a path is passed explicitly. Returns a dict, or None
    when no config file exists on the way up; raises ConfigError for a config
    that cannot be used."""
    path = explicit
    if path is None:
        d = os.path.dirname(os.path.abspath(action_path))
        while True:
            cand = os.path.join(d, CONFIG_BASENAME)
            if os.path.isfile(cand):
                path = cand
                break
            parent = os.path.dirname(d)
            if parent == d:
                return None
            d = parent
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    m = re.search(r"^---\n(.*?)\n---", raw, re.S | re.M)
    if not m:
        raise ConfigError(f"{path}: no frontmatter block between '---' lines")
    cfg, current = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        line = re.sub(r"\s+#.*$", "", line.rstrip())
        key, sep, val = line.partition(":")
        if not sep:
            continue
        indented = line[:1] in (" ", "\t")
        key, val = key.strip(), val.strip().strip("\"'")
        if indented and current is not None:
            cfg[current][key] = val
        elif val == "":
            cfg[key] = {}
            current = key
        else:
            cfg[key] = val
            current = None
    try:
        lint_config(cfg)
    except ConfigError as e:
        raise ConfigError(f"{path}: {e}") from None
    cfg["_path"] = path
    return cfg


def lint_config(cfg):
    """Normalise the enum-like values and refuse what cannot be understood.
    A key that is absent is fine (the drafter's defaults apply); a key that is
    present must have a usable value."""
    for key, val in cfg.items():
        if key == "ebay_shipping_policies":
            if not isinstance(val, dict) or not val:
                raise ConfigError("ebay_shipping_policies: expected indented "
                                  "'tier: policy name' lines (delete the key if "
                                  "you have no eBay policies)")
            for tier, name in val.items():
                if not name:
                    raise ConfigError(f"ebay_shipping_policies.{tier}: blank value "
                                      f"(delete the line if you have no such policy)")
        elif not isinstance(val, str):
            raise ConfigError(f"{key}: blank value")
    for key, allowed in CONFIG_ENUMS.items():
        if key in cfg:
            cfg[key] = cfg[key].lower()
            if cfg[key] not in allowed:
                raise ConfigError(f"{key}: '{cfg[key]}' is not one of {sorted(allowed)}")
    if "platforms" in cfg:
        names = [p.strip().lower() for p in cfg["platforms"].split(",")]
        unknown = sorted(set(names) - set(PLATFORM_FIELDS))
        if unknown:
            raise ConfigError(f"platforms: {unknown} not in {sorted(PLATFORM_FIELDS)} "
                              f"(write them comma-separated, e.g. 'platforms: ebay, "
                              f"kleinanzeigen, vinted')")
        cfg["platforms"] = names


def lang():
    """'bilingual' (default) / 'german-only' / 'english-only'."""
    return CFG.get("languages", "bilingual")


def wants_de():
    return lang() != "english-only"


def wants_en():
    return lang() != "german-only"


def bilingual():
    return wants_de() and wants_en()


def disclaimers_on():
    return CFG.get("disclaimers", "no") == "yes"


# eBay condition dropdown labels are category-dependent, so this is a soft
# allow-list: an unknown value warns rather than errors, but it must be present
# and non-NONE whenever eBay applies.
EBAY_CONDITION_KNOWN = {
    "Neu",
    "Neu: Sonstige (siehe Artikelbeschreibung)",
    "Generalüberholt",
    "Gebraucht",
    "Als Ersatzteil / defekt",  # the live label for defective items
    "Defekt",                   # its older spelling, still accepted
    "Neuwertig",
    "Sehr gut",
    "Gut",
    "Akzeptabel",
}

VINTED_PALETTE = {"Schwarz", "Grau", "Weiß", "Creme", "Beige", "Aprikose",
                  "Orange", "Rot", "Pink", "Lila", "Blau", "Grün", "Braun",
                  "Silber", "Gold", "Bunt", "Klar"}

# All-caps words the drafter is told to keep in a Vinted title (its list is
# USB, RAM, HDMI, WLAN, 4K, PS5; only a word of 4+ letters can trip the check).
VINTED_CAPS_OK = {"HDMI", "WLAN"}

# Kleinanzeigen/Vinted share one size scale; the Vinted weight tiers do not.
SIZE_SCALE = ["Klein", "Mittel", "Groß"]

# The Kleinanzeigen floor for size Klein (listing-drafter "Shipping
# configuration"); every shipping message quotes it in full.
KA_KLEIN_SETS = ("letter-sized Klein = Hermes Päckchen + DHL Paket 2 kg + "
                 "Hermes S-Paket; any other Klein = DHL Paket 2 kg + Hermes S-Paket")

# NONE follows the platform: a field its platform needs must not be NONE (or
# empty) while that platform applies. Prices are covered by their format
# checks; the condition sentences are added per language mode; the shipping
# fields are needed only when shipping is offered.
NEEDED = {
    "EBAY": ["LISTING_TYPE", "EBAY_CONDITION", "EBAY_RETURNS"],
    "KA": ["CONDITION_DROPDOWN_KA", "CONDITION_TEXT_DE"],
    "VINTED": ["VINTED_CONDITION", "VINTED_CATEGORY"],
}
NEEDED_WHEN_SHIPPED = {
    "EBAY": ["SHIPPING_EBAY_POLICY", "SHIPPING_SCOPE"],
    "KA": ["SHIPPING_KA_SIZE", "SHIPPING_KA_METHODS", "KA_DIREKT_KAUFEN"],
    "VINTED": ["VINTED_PACKAGE_SIZE"],
}

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(\+[0-9A-Za-z.-]+)?$")

# A title must not carry an expiry date: one of these words together with a
# month-year or a year. A bare date (a magazine's issue month) is fine.
TITLE_EXPIRY_WORD = re.compile(r"(?i)\b(?:abgelaufen|expired|mhd)\b")
TITLE_DATE = re.compile(r"\b(?:(?:0?[1-9]|1[0-2])\s?[/.-]\s?(?:(?:19|20)\d{2}|\d{2})"
                        r"|(?:19|20)\d{2})\b")

# Typical ASCII transliterations of umlauts in listing German. None of these
# stems occurs in an English word.
TRANSLITERATED = re.compile(
    r"(?i)\b\w*(?:fuer|ueber|oeffn|faehig|waehr|behoer|geraet|stueck|groess|prueft"
    r"|haeus|moegl|staend|saetzl|kaeuf|rueck|laeng|hoehe|staerk|aelter|spaet"
    r"|naechst|koenn|natuerl|kuehl|luefter|huelle|schluess|aeusser|beschaedig"
    r"|buero)\w*\b")

# A generator variable ({CE}) or a bracket placeholder of the drafter's own
# templates that was never filled in.
PLACEHOLDER = re.compile(r"\{[A-Z_]{1,20}\}"
                         r"|\[(?:title|title in English|product|brief descriptor|pickup_area)\]")

DISCLAIMER_DE_P1 = ("Die Ware wird unter Ausschluss jeglicher Gewährleistung "
                    "verkauft. Der Ausschluss gilt nicht für Schadenersatzansprüche "
                    "aus grob fahrlässiger bzw. vorsätzlicher Verletzung von "
                    "Pflichten des Verkäufers sowie für jede Verletzung von Leben, "
                    "Körper und Gesundheit.")
DISCLAIMER_DE_P2_EBAY = "Zwischenverkauf vorbehalten."
DISCLAIMER_DE_P2_KA = ("Zwischenverkauf bleibt stets vorbehalten. Vertragsannahme "
                       "erfolgt bei Versand durch Absendung, bei Abholung durch "
                       "Übergabe.")
DISCLAIMER_EN_P1 = ("This item is sold without any warranty. This exclusion does "
                    "not apply to claims for damages arising from grossly negligent "
                    "or intentional breach of duty by the seller, nor to any injury "
                    "to life, body, or health.")
DISCLAIMER_EN_P2 = "Subject to prior sale."

ALLOWED_PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def normalize(text):
    """Strip HTML tags and collapse whitespace for verbatim-text comparison."""
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fold(text):
    """normalize() plus entities and case — for comparing a sentence that one
    block writes as HTML and another as plain text."""
    return html.unescape(normalize(text)).casefold()


def parse(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    fields = {}
    # Parse fields only from the header (before the first description block) —
    # field-shaped lines inside descriptions (e.g. "EAN: ...") must not
    # override FIELDS values.
    header = re.split(r"^===[A-Z_]+_START===", raw, maxsplit=1, flags=re.M)[0]
    for m in re.finditer(r"^([A-Z][A-Z0-9_]+):[ \t]*(.*)$", header, re.M):
        key, val = m.group(1), m.group(2).strip()
        if fields.get(key, val) != val:
            err(f"field {key} appears twice with different values "
                f"('{fields[key]}' and '{val}')")
        fields[key] = val
    blocks = {}
    for name in ("EBAY_DESCRIPTION", "KA_DESCRIPTION", "VINTED_DESCRIPTION"):
        if raw.count(f"==={name}_START===") > 1:
            err(f"{name} block appears more than once")
        m = re.search(rf"==={name}_START===\n(.*?)\n==={name}_END===", raw, re.S)
        if m:
            blocks[name] = m.group(1)
    return raw, fields, blocks


def apply_defaults(fields):
    """Fill the fields that joined the format after it settled, so an older
    action file stays usable: the config decides them. The drafter still
    writes them. Returns the names that were filled."""
    shipped = fields.get("SHIPPING_OFFERED") == "yes"
    defaults = {
        "EBAY_CATEGORY_HINT": "NONE",
        "EBAY_RETURNS": (CFG.get("ebay_returns", "No Return Accepted")
                         if fields.get("EBAY_APPLIES") == "yes" else "NONE"),
        "KA_DIREKT_KAUFEN": (CFG.get("ka_direkt_kaufen", "no")
                             if fields.get("KA_APPLIES") == "yes" and shipped else "NONE"),
    }
    filled = [key for key in defaults if key not in fields]
    for key in filled:
        fields[key] = defaults[key]
    return filled


def check_fields(fields):
    for key in REQUIRED_FIELDS:
        if key not in fields:
            err(f"missing field: {key}")
        elif fields[key] == "":
            err(f"empty field: {key}")
    for key, allowed in ENUMS.items():
        val = fields.get(key)
        if val is not None and val not in allowed:
            err(f"{key}: '{val}' not in {sorted(allowed)}")


def shipped_version():
    """Version of the plugin this script ships in, as a tuple — or None when
    the plugin.json next to it cannot be read (the script was copied alone)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        os.pardir, ".claude-plugin", "plugin.json")
    try:
        with open(path, encoding="utf-8") as f:
            m = SEMVER.match(str(json.load(f).get("version")))
    except (OSError, ValueError, AttributeError):
        return None
    return tuple(int(n) for n in m.groups()[:3]) if m else None


def check_plugin_version(fields):
    val = fields.get("PLUGIN_VERSION")
    if not val:
        return  # presence handled by check_fields
    m = SEMVER.match(val)
    if not m:
        err(f"PLUGIN_VERSION '{val}' is not a version (X.Y.Z, optional +build "
            f"metadata) — copy it from the 'Plugin version:' line at the top of "
            f"the skill")
        return
    # An older file stays usable; a newer one means the skill that wrote it and
    # this validator come from two different copies of the plugin.
    mine = shipped_version()
    if mine and tuple(int(n) for n in m.groups()[:3]) > mine:
        err(f"PLUGIN_VERSION {val} is newer than the plugin this validator ships "
            f"in ({'.'.join(map(str, mine))}) — two different plugin copies are "
            f"in play; update the plugin, then validate again")


def check_titles(fields):
    title = fields.get("ITEM_TITLE", "")
    if len(title) > 80:
        err(f"ITEM_TITLE is {len(title)} chars (max 80)")
    for key in ("ITEM_TITLE", "KA_TITLE", "VINTED_TITLE"):
        text = fields.get(key, "")
        if TITLE_EXPIRY_WORD.search(text) and TITLE_DATE.search(text):
            err(f"{key} carries an expiry date ('{text}') — the date belongs in "
                f"the description, not in a title")
    kt = fields.get("KA_TITLE", "NONE")
    if fields.get("KA_APPLIES") == "yes":
        effective_ka = kt if kt != "NONE" else title
        if len(effective_ka) > 65:
            err(f"effective Kleinanzeigen title is {len(effective_ka)} chars "
                f"(max 65); KA_TITLE required when ITEM_TITLE exceeds 65")
    vt = fields.get("VINTED_TITLE", "NONE")
    if fields.get("VINTED_APPLIES") == "yes":
        effective = vt if vt != "NONE" else title
        if len(effective) > 50:
            err(f"effective Vinted title is {len(effective)} chars (max 50); "
                f"VINTED_TITLE required when ITEM_TITLE exceeds 50")
        caps = [w for w in re.findall(r"\b[A-ZÄÖÜ]{4,}\b", effective)
                if w not in VINTED_CAPS_OK]
        if caps:
            warn(f"Vinted title contains all-caps words {caps} — Vinted may "
                 f"reject (acronyms like HDMI are fine; brand names are not)")
        # Vinted's filter counts the overall capital share, not just single
        # words — dense model codes (UC-DAC-SFP+, UACC-DAC-SFP10-1M) fail even
        # without any 4+-cap word (2026-07-12 runs).
        letters = [c for c in effective if c.isalpha()]
        if letters:
            share = sum(c.isupper() for c in letters) / len(letters)
            if share > 0.4:
                warn(f"Vinted title is {share:.0%} capitals — Vinted rejects "
                     f"titles with too many capital letters overall (dense "
                     f"model codes); derive a low-caps VINTED_TITLE with "
                     f"descriptive words instead of the model code")


def check_none_follows_platform(fields):
    shipped = fields.get("SHIPPING_OFFERED") == "yes"
    needed = {platform: keys + (NEEDED_WHEN_SHIPPED[platform] if shipped else [])
              for platform, keys in NEEDED.items()}
    for platform in ("EBAY", "VINTED"):  # KA is always German
        needed[platform] += ((["CONDITION_TEXT_DE"] if wants_de() else [])
                             + (["CONDITION_TEXT_EN"] if wants_en() else []))
    reported = set()
    for platform, keys in needed.items():
        if fields.get(f"{platform}_APPLIES") != "yes":
            continue
        for key in keys:
            if fields.get(key) in ("NONE", "") and key not in reported:
                reported.add(key)
                err(f"{platform}_APPLIES=yes but {key} is NONE")


def check_ebay_condition(fields):
    val = fields.get("EBAY_CONDITION")
    if (fields.get("EBAY_APPLIES") == "yes" and val not in (None, "NONE", "")
            and val not in EBAY_CONDITION_KNOWN):
        warn(f"EBAY_CONDITION '{val}' is not a common eBay label "
             f"{sorted(EBAY_CONDITION_KNOWN)} — fine if it matches the "
             f"category's dropdown, otherwise the lister will ask")


def check_prices(fields):
    psycho = CFG.get("pricing_style", "psychological") == "psychological"
    if fields.get("EBAY_APPLIES") == "yes":
        ep = fields.get("EBAY_PRICE", "")
        if not re.fullmatch(r"\d+(\.\d{1,2})?", ep):
            err(f"EBAY_PRICE '{ep}' is not a valid price")
        elif psycho and not re.fullmatch(r"\d+\.99", ep):
            err(f"EBAY_PRICE '{ep}' must end in .99 (pricing_style: psychological)")
    if fields.get("KA_APPLIES") == "yes":
        if not re.fullmatch(r"\d+", fields.get("KA_PRICE", "")):
            err(f"KA_PRICE '{fields.get('KA_PRICE')}' must be a whole euro amount")
    if fields.get("VINTED_APPLIES") == "yes":
        vp = fields.get("VINTED_PRICE", "")
        # Vinted follows the pricing style like eBay, also for a stated price.
        if not re.fullmatch(r"\d+(\.\d{1,2})?", vp):
            err(f"VINTED_PRICE '{vp}' is not a valid price")
        elif psycho and not re.fullmatch(r"\d+\.99", vp):
            err(f"VINTED_PRICE '{vp}' must end in .99 (pricing_style: psychological)")
        if fields.get("EBAY_APPLIES") == "yes":
            try:
                if float(vp) < float(fields.get("EBAY_PRICE", "0")):
                    warn(f"VINTED_PRICE {vp} is lower than EBAY_PRICE "
                         f"{fields.get('EBAY_PRICE')} — fine only if the user "
                         f"asked for it; derived prices must match eBay")
            except ValueError:
                pass
    if fields.get("LISTING_TYPE") == "Auktion":
        if not re.fullmatch(r"\d+(\.\d{2})?", fields.get("AUCTION_START_PRICE", "")):
            err("LISTING_TYPE is Auktion but AUCTION_START_PRICE is not a price")


def check_shipping(fields):
    offered = fields.get("SHIPPING_OFFERED")
    ebay, ka, vinted = (fields.get(f"{p}_APPLIES") == "yes" for p in ("EBAY", "KA", "VINTED"))
    if offered == "no":
        if ebay:
            err("SHIPPING_OFFERED=no requires EBAY_APPLIES=no")
        if vinted:
            err("SHIPPING_OFFERED=no requires VINTED_APPLIES=no (Vinted has no "
                "pickup-only option)")
    elif offered == "yes":
        policy = fields.get("SHIPPING_EBAY_POLICY")
        policies = CFG.get("ebay_shipping_policies") or {}
        if ebay and policy not in ("NONE", "", None):
            if not policies:
                err("EBAY_APPLIES=yes but the seller config has no "
                    "ebay_shipping_policies — eBay cannot be listed without "
                    "them (run /listing-setup)")
            elif policy not in policies.values():
                err(f"SHIPPING_EBAY_POLICY '{policy}' is not a configured eBay "
                    f"policy {sorted(policies.values())}")
        # The validator cannot measure a parcel; it checks that the methods
        # named are a complete set. Hermes Päckchen is for letter-sized items
        # only and the methods are a floor, never an exclusive pair: a set
        # that names Päckchen must name the two larger methods as well.
        letter_tier = {policies.get("letter_minimal"), policies.get("letter_large")} - {None}
        ka_methods = fields.get("SHIPPING_KA_METHODS", "NONE")
        if ka and ka_methods != "NONE":
            # One direction only: an eBay letter tier needs the envelope method
            # on Kleinanzeigen. Hermes Päckchen with a parcel tier on eBay is
            # not checked (different carriers, different size limits).
            if ebay and policy in letter_tier and "Hermes Päckchen" not in ka_methods:
                err(f"SHIPPING_EBAY_POLICY '{policy}' is letter-tier but "
                    f"SHIPPING_KA_METHODS '{ka_methods}' lacks 'Hermes Päckchen' "
                    f"({KA_KLEIN_SETS})")
            missing = [m for m in ("DHL Paket 2 kg", "Hermes S-Paket") if m not in ka_methods]
            if "Hermes Päckchen" in ka_methods and missing:
                err(f"SHIPPING_KA_METHODS '{ka_methods}' names Hermes Päckchen "
                    f"without {' and '.join(missing)} ({KA_KLEIN_SETS})")
    qty = fields.get("EBAY_QUANTITY")
    if qty is not None and qty != "NONE":
        if not re.fullmatch(r"[1-9][0-9]*", qty.strip()):
            err(f"EBAY_QUANTITY '{qty}' must be a whole number >= 1")
    elif ebay:
        warn("EBAY_QUANTITY is absent — defaulting to 1. State it explicitly "
             "when selling more than one identical unit; a count that lives "
             "only in the conversation gets lost at the handoff")
    # Larger than the Kleinanzeigen size is the drafter's own exception (a
    # rigid or boxed item); smaller is a contradiction. The weight tiers and
    # "Groß und schwer" are not on this scale and are not compared.
    ka_size = fields.get("SHIPPING_KA_SIZE")
    v_size = fields.get("VINTED_PACKAGE_SIZE")
    if (vinted and ka_size in SIZE_SCALE and v_size in SIZE_SCALE
            and SIZE_SCALE.index(v_size) < SIZE_SCALE.index(ka_size)):
        err(f"VINTED_PACKAGE_SIZE '{v_size}' is smaller than SHIPPING_KA_SIZE "
            f"'{ka_size}'")


def check_vinted_fields(fields):
    if fields.get("VINTED_APPLIES") != "yes":
        return
    cat = fields.get("VINTED_CATEGORY", "NONE")
    if cat == "NONE":
        pass  # reported by check_none_follows_platform
    elif ">" not in cat:
        err(f"VINTED_CATEGORY '{cat}' is not a leaf path (no '>')")
    elif cat.strip() == "Elektronik > Sonstiges":
        err(f"VINTED_CATEGORY '{cat}' is a known-invalid (nonexistent) node")
    colors = fields.get("VINTED_COLOR", "NONE")
    if colors != "NONE":
        parts = [c.strip() for c in colors.split(",")]
        if len(parts) > 2:
            err(f"VINTED_COLOR has {len(parts)} colors (max 2)")
        for c in parts:
            if c not in VINTED_PALETTE:
                err(f"VINTED_COLOR '{c}' not in Vinted palette")
    # Apparel/shoes (signalled by a required Größe) should carry a material when
    # the composition is known. Warn, don't error — material can be genuinely
    # unknown, but it must never be silently skipped (never guessed from EAN).
    if (fields.get("VINTED_SIZE", "NONE") != "NONE"
            and fields.get("VINTED_MATERIAL", "NONE") == "NONE"):
        warn("VINTED_SIZE is set (apparel) but VINTED_MATERIAL is NONE — fill the "
             "material from the care label / research when known (never from EAN)")
    # Which conditions a category accepts is not checked here: the Vinted
    # lister reads the live dropdown and decides.


def check_photos(fields, action_dir):
    count_raw = fields.get("PHOTO_COUNT", "")
    if not re.fullmatch(r"\d+", count_raw):
        err(f"PHOTO_COUNT '{count_raw}' is not an integer")
        return
    count = int(count_raw)
    files_raw = fields.get("PHOTO_FILES", "NONE")
    if files_raw == "NONE":
        if count > 0:
            warn(f"PHOTO_COUNT is {count} but PHOTO_FILES is NONE — photos "
                 f"will need manual upload")
        return
    # Paths are absolute; split on commas that precede a path start.
    paths = [p.strip() for p in re.split(r",\s*(?=/)", files_raw)]
    if len(paths) != count:
        err(f"PHOTO_FILES has {len(paths)} paths but PHOTO_COUNT is {count}")
    basenames, elsewhere = [], []
    for p in paths:
        # Format and location need no file, so they are checked first.
        ext = os.path.splitext(p)[1].lower()
        if ext not in ALLOWED_PHOTO_EXT:
            err(f"photo format '{ext}' not upload-safe (convert to JPEG): {p}")
        if p.startswith("/tmp/"):
            err(f"photo path is a session-local /tmp copy, which the upload tool "
                f"refuses — record the staged file in the item folder: {p}")
        basenames.append(os.path.basename(p))
        # Staged photos live next to the action file. When the recorded path
        # belongs to another environment (sandbox mount vs. host path), that
        # copy is the one to check.
        real = p if os.path.isfile(p) else os.path.join(action_dir, os.path.basename(p))
        if not os.path.isfile(real):
            # A path whose very root is absent here was written on a different
            # filesystem; that is an environment mismatch, not a broken file.
            root = os.path.join(os.sep, p.strip(os.sep).split(os.sep)[0]) if p.startswith(os.sep) else ""
            if root and not os.path.isdir(root):
                elsewhere.append(p)
            else:
                err(f"photo missing on disk: {p}")
            continue
        size = os.path.getsize(real)
        if size > 10 * MB:
            err(f"photo over 10 MB (upload tool rejects it): {p} ({size // MB} MB)")
        elif size > 3.5 * MB:
            warn(f"photo over 3.5 MB (staging should have downscaled; the "
                 f"upload tool's cap is 3.8 MB in some sessions): {p}")
    if elsewhere:
        warn(f"{len(elsewhere)} photo path(s) not resolvable from this environment "
             f"and not next to the action file (first: {elsewhere[0]}) — size "
             f"not checked; validate on the machine that staged them")
    if basenames != sorted(basenames):
        warn(f"staged photo basenames are not in sorted order {basenames} — "
             f"display order may not match user intent")


def check_block_presence(fields, blocks):
    for prefix, block in (("EBAY", "EBAY_DESCRIPTION"),
                          ("KA", "KA_DESCRIPTION"),
                          ("VINTED", "VINTED_DESCRIPTION")):
        applies = fields.get(f"{prefix}_APPLIES")
        if applies == "yes" and block not in blocks:
            err(f"{prefix}_APPLIES=yes but {block} block is missing")
        if applies == "no" and block in blocks:
            err(f"{prefix}_APPLIES=no but {block} block is present")
    check_condition_mirrored(fields, blocks)


def check_condition_mirrored(fields, blocks):
    """The condition sentence must appear in every description block of its
    language. Tags, entities, whitespace and case are ignored (a block may
    write "Condition: used …" for "Used …"); the words are not.

    Guards against a paraphrase, a placeholder left in its place, and
    cross-item contamination (a block carrying another item's sentence).
    """
    # KA is always German; eBay/Vinted carry the German sentence unless the
    # seller runs english-only, and the English sentence unless german-only.
    expectations = [("CONDITION_TEXT_DE", ["KA"] + (["EBAY", "VINTED"] if wants_de() else [])),
                    ("CONDITION_TEXT_EN", ["EBAY", "VINTED"] if wants_en() else [])]
    for field, prefixes in expectations:
        cond = (fields.get(field) or "").strip()
        if not cond or cond == "NONE":
            continue
        for prefix in prefixes:
            block = f"{prefix}_DESCRIPTION"
            body = blocks.get(block)
            if fields.get(f"{prefix}_APPLIES") != "yes" or body is None:
                continue
            if fold(cond) not in fold(body):
                err(f"{block} does not contain {field} verbatim "
                    f"('{cond[:60]}…') — the condition text must be mirrored "
                    f"across platforms; a differing sentence here usually means "
                    f"a paraphrase or text from another item")


def check_ebay_block(fields, blocks):
    body = blocks.get("EBAY_DESCRIPTION")
    if body is None:
        return
    if not body.lstrip().startswith("<p><strong>"):
        err("eBay description must start with <p><strong>[title]</strong></p>")
    # One block per language: bilingual = German, <hr>, English; otherwise no <hr>.
    blocks_found = len(re.split(r"<hr\b[^>]*>", body, flags=re.I))
    if bilingual() and blocks_found != 2:
        err(f"eBay description needs exactly one <hr> between the German and "
            f"the English block (found {blocks_found - 1})")
    elif not bilingual() and blocks_found != 1:
        err(f"eBay description has an <hr> although languages is {lang()} — "
            f"one block only")
    if not disclaimers_on():
        return
    flat = normalize(body)
    wanted = (([("German", DISCLAIMER_DE_P1, DISCLAIMER_DE_P2_EBAY)] if wants_de() else [])
              + ([("English", DISCLAIMER_EN_P1, DISCLAIMER_EN_P2)] if wants_en() else []))
    for name, p1, p2 in wanted:
        has_p1 = normalize(p1) in flat
        if not has_p1:
            err(f"eBay description: {name} disclaimer ¶1 not verbatim")
        if normalize(p2) not in flat:
            err(f"eBay description: {name} disclaimer ¶2 not verbatim")
        # <small> must open right in front of the disclaimer; one <small> around
        # both paragraphs and <small><p>… are as good as one per paragraph.
        opening = r"\s+".join(re.escape(word) for word in p1.split()[:6])
        if has_p1 and not re.search(r"<small>(?:\s|<[^>]+>)*" + opening, body):
            err(f"eBay description must wrap the {name} disclaimer in <small> tags")


def check_ka_block(fields, blocks):
    body = blocks.get("KA_DESCRIPTION")
    if body is None:
        return
    expected_ka_title = fields.get("KA_TITLE", "NONE")
    if expected_ka_title == "NONE":
        expected_ka_title = fields.get("ITEM_TITLE", "")
    first_line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    if first_line != expected_ka_title:
        err(f"KA description first line '{first_line}' != expected KA title "
            f"'{expected_ka_title}'")
    if re.search(r"<[a-zA-Z]+[^>]*>", body):
        err("KA description contains HTML tags (must be plain text)")
    flat = normalize(body)
    if disclaimers_on():
        if normalize(DISCLAIMER_DE_P1) not in flat:
            err("KA description: disclaimer ¶1 not verbatim")
        if normalize(DISCLAIMER_DE_P2_KA) not in flat:
            err("KA description: KA-specific Zwischenverkauf sentence not verbatim")
        if normalize(DISCLAIMER_DE_P2_EBAY) in flat and normalize(DISCLAIMER_DE_P2_KA) not in flat:
            err("KA description uses the eBay disclaimer variant instead of the KA one")
    for english in ("Subject to prior sale", "This item is sold", "For sale:"):
        if english in body:
            err(f"KA description contains English text: '{english}'")
    # The pickup line names pickup_area, never another place. A shipped listing
    # that offers no pickup at all ("Versand nach Vorkasse." only) is left alone.
    pickup = CFG.get("pickup_area")
    if pickup and pickup not in body and (
            "Abholung in " in body or fields.get("SHIPPING_OFFERED") != "yes"):
        err(f"KA description pickup line must name the configured pickup_area "
            f"'{pickup}'")
    if "@" in body:
        err("KA description contains '@' — Kleinanzeigen rejects '@' on publish; "
            "replace with 'bei' or '/' (e.g. '4K@60Hz' → '4K bei 60Hz')")


DISCLAIMER_DE_SHORT = "Die Ware wird unter Ausschluss jeglicher Gewährleistung verkauft."
DISCLAIMER_EN_SHORT = "This item is sold without any warranty."


def check_vinted_block(fields, blocks):
    body = blocks.get("VINTED_DESCRIPTION")
    if body is None:
        return
    if len(body) > 2000:
        err(f"Vinted description is {len(body)} chars (hard limit 2000)")
    if re.search(r"<[a-zA-Z]+[^>]*>", body):
        err("Vinted description contains HTML tags (must be plain text)")
    # One block per language: bilingual = German, a '---' line, English;
    # otherwise no separator.
    blocks_found = len(re.split(r"^---[ \t]*$", body, flags=re.M))
    if bilingual() and blocks_found != 2:
        err(f"Vinted description needs exactly one '---' line between the DE "
            f"and EN blocks (found {blocks_found - 1})")
    elif not bilingual() and blocks_found != 1:
        err(f"Vinted description has a '---' separator although languages is "
            f"{lang()} — one block only")
    expected_title = fields.get("VINTED_TITLE", "NONE")
    if expected_title == "NONE":
        expected_title = fields.get("ITEM_TITLE", "")
    first_line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    if first_line != expected_title:
        err(f"Vinted description first line '{first_line}' != expected title "
            f"'{expected_title}'")
    if not disclaimers_on():
        return
    flat = normalize(body)
    has_full_de = normalize(DISCLAIMER_DE_P1) in flat
    has_full_en = normalize(DISCLAIMER_EN_P1) in flat
    has_short_de = normalize(DISCLAIMER_DE_SHORT) in flat
    has_short_en = normalize(DISCLAIMER_EN_SHORT) in flat
    if wants_de():
        if has_full_de:
            if normalize(DISCLAIMER_DE_P2_EBAY) not in flat:
                err("Vinted description: German disclaimer ¶2 not verbatim")
        elif not has_short_de:
            err("Vinted description: German disclaimer not found (neither full nor short variant)")
    if wants_en():
        if has_full_en:
            if normalize(DISCLAIMER_EN_P2) not in flat:
                err("Vinted description: English disclaimer ¶2 not verbatim")
        elif not has_short_en:
            err("Vinted description: English disclaimer not found (neither full nor short variant)")
    if bilingual():
        if has_full_de and not has_full_en:
            err("Vinted description: mixed disclaimer variants (DE full, EN short/missing)")
        if not has_full_de and has_full_en:
            err("Vinted description: mixed disclaimer variants (DE short, EN full)")


def check_js_safety(blocks):
    # Listers inject description text into browser-side JS; backticks and ${
    # break (or execute inside) the injected script.
    for name, body in blocks.items():
        if "`" in body:
            err(f"{name} contains a backtick (`) — breaks the listers' JS injection")
        if "${" in body:
            err(f"{name} contains '${{' — breaks the listers' JS injection")


def check_text(fields, blocks):
    """Text defects that reach the buyer or derail a lister: a wrong EAN, German
    typed without umlauts, a placeholder that was never filled in."""
    ean = fields.get("EBAY_CATALOG_EAN", "NONE")
    if ean not in ("NONE", ""):
        digits = [int(c) for c in ean] if re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", ean) else []
        weighted = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits[:-1])))
        if not digits or (10 - weighted % 10) % 10 != digits[-1]:
            err(f"EBAY_CATALOG_EAN '{ean}' is not a valid EAN/GTIN (8, 12, 13 or "
                f"14 digits with a correct check digit) — write NONE when unsure")
    texts = {key: fields.get(key, "") for key in (
        "ITEM_TITLE", "KA_TITLE", "VINTED_TITLE", "CONDITION_TEXT_DE", "ZUSTANDSBESCHREIBUNG_DE")}
    texts.update(blocks)
    for name, text in texts.items():
        hits = sorted({m.group(0) for m in TRANSLITERATED.finditer(re.sub(r"https?://\S+", "", text))})
        if hits:
            err(f"{name} has German written without umlauts {hits[:4]} — write ä/ö/ü/ß")
    for name, body in blocks.items():
        m = PLACEHOLDER.search(body)
        if m:
            err(f"{name} contains an unreplaced placeholder '{m.group(0)}'")


def check_platforms(fields):
    """A platform the seller did not configure must never be listed."""
    configured = CFG.get("platforms")  # a list after lint_config; absent = all three
    if not configured:
        return
    for platform, field in PLATFORM_FIELDS.items():
        if platform not in configured and fields.get(field) == "yes":
            err(f"{field}=yes but '{platform}' is not in the seller config's "
                f"platforms ({', '.join(configured)}) — run /listing-setup to add it")


def check_location(fields):
    allowed = {CFG.get("location"), CFG.get("location_zip")} - {None}
    if allowed and fields.get("LOCATION") not in allowed:
        warn(f"LOCATION '{fields.get('LOCATION')}' is not the configured "
             f"{sorted(allowed)}")


def main():
    global CFG
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(2)
    path = sys.argv[1]
    try:
        raw, fields, blocks = parse(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"cannot read {path}: {e}")
        sys.exit(2)
    try:
        CFG = load_config(path, sys.argv[2] if len(sys.argv) == 3 else None)
    except (OSError, UnicodeDecodeError) as e:
        print(f"cannot read seller config: {e}")
        sys.exit(2)
    except ConfigError as e:
        print(f"seller config not usable — {e}")
        sys.exit(2)
    if CFG is None:
        # Nothing seller-specific can be checked, so nothing is: one error.
        print(f"ERROR no seller config ({CONFIG_BASENAME}) found above the action "
              f"file — pass its path as the second argument: python3 "
              f"validate_action_file.py <action-file.md> <seller-config.md> "
              f"(no config yet: run /listing-setup)")
        print(f"\n{path}: 1 error(s), 0 warning(s)")
        sys.exit(1)
    print(f"seller config: {CFG['_path']}")
    defaulted = apply_defaults(fields)
    if defaulted:
        print("NOTE  not in this file, default used: "
              + ", ".join(f"{key}={fields[key]}" for key in defaulted))
    if "LISTING ACTION FILE v1" not in raw:
        warn("file lacks 'LISTING ACTION FILE v1' marker")

    check_fields(fields)
    check_none_follows_platform(fields)
    check_plugin_version(fields)
    check_titles(fields)
    check_ebay_condition(fields)
    check_prices(fields)
    check_shipping(fields)
    check_vinted_fields(fields)
    check_photos(fields, os.path.dirname(os.path.abspath(path)))
    check_block_presence(fields, blocks)
    check_ebay_block(fields, blocks)
    check_ka_block(fields, blocks)
    check_vinted_block(fields, blocks)
    check_js_safety(blocks)
    check_text(fields, blocks)
    check_location(fields)
    check_platforms(fields)

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    print(f"\n{path}: {len(errors)} error(s), {len(warnings)} warning(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # a bug here must not read as "the action file has errors"
        print(f"validator could not run: {type(e).__name__}: {e}")
        sys.exit(2)
