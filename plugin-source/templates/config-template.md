<!-- Seller configuration template for the de-marketplace-listing plugin.
     The /listing-setup command copies this file to
       [listing folder]/.claude/de-marketplace-listing.local.md
     and fills in your values. Every value below is a placeholder — replace it.
     The listing-drafter reads this file at the start of every run; the
     action-file validator reads it to check drafts against your settings. -->
---
# ── Which platforms you sell on ──────────────────────────────────────────────
platforms: ebay, kleinanzeigen, vinted   # any subset of: ebay, kleinanzeigen,
                                # vinted. Every run drafts for all of them
                                # unless your request names fewer; add one
                                # later by editing this line and (for ebay)
                                # filling the policies below

# ── Where you are ────────────────────────────────────────────────────────────
location: Musterstadt           # city for the platforms' location/filter field
location_zip: 12345 Musterstadt # used when a form requires a ZIP code
pickup_area: Musterstadt-Altstadt  # named in the Kleinanzeigen pickup sentence
                                # ("Abholung in [pickup_area] ...") — usually
                                # more specific than `location`

# ── How your listings read ───────────────────────────────────────────────────
languages: bilingual            # bilingual = German block + English block on
                                # eBay/Vinted | german-only | english-only
                                # (Kleinanzeigen is always German)
disclaimers: no                 # yes = end every description with the
                                # warranty-exclusion disclaimers from
                                # templates/disclaimers.md (a template commonly
                                # used by German private sellers — NOT legal
                                # advice; see the README before enabling)

# ── Selling preferences ──────────────────────────────────────────────────────
pricing_style: psychological    # psychological = .99 prices on eBay and
                                # Vinted, also for a round price you state |
                                # verbatim = keep your stated prices as-is
listing_type: ask               # fixed-price | auction | ask — the eBay
                                # listing type used without asking; ask = the
                                # drafter asks per item
shipping_scope: ask             # de+eu | de-only | ask — the shipping scope
                                # used without asking
assume_functional: no           # yes = an item you describe without naming a
                                # functional problem is listed as working
                                # ("voll funktionsfähig"); no = the drafter
                                # asks, and writes "Funktion nicht geprüft."
                                # when you don't know
ka_direkt_kaufen: yes           # yes/no — enable Kleinanzeigen "Direkt kaufen"
                                # (buy-now with Käuferschutz) on shipped
                                # Festpreis listings
ebay_returns: No Return Accepted  # the returns option to select on eBay,
                                  # exactly as your form labels it

# ── Your eBay shipping policies (business policies), by size tier ────────────
# Only needed when `platforms` includes ebay. The drafter estimates each item's
# packed size and weight and picks the policy of the tier that fits; the ebay-lister
# selects it BY NAME, so every name must match a policy in your eBay account
# VERBATIM (Mein eBay → Konto → Rahmenbedingungen). See the README section
# "eBay shipping policies" for how to set these up. Delete any tier you don't
# have — the drafter then uses the nearest configured tier (preferring the
# larger one) and tells you. `standard` must exist.
ebay_shipping_policies:
  letter_minimal: Großbrief DE & EU            # smallest, flat — fits a letter
  letter_large: Maxibrief DE & EU              # up to 35 × 25 × 5 cm, 1 kg
  standard: Paket bis 5 kg DE & EU             # boxes up to 5 kg
  standard_de_only: Paket bis 5 kg DE          # boxes up to 5 kg, DE-only scope
  larger: Paket bis 10 kg DE & EU              # up to 10 kg
  largest: Paket bis 31,5 kg DE & EU           # anything heavier or bigger
---

# Notes

Anything below the frontmatter is ignored by the plugin — use it for your own
notes (e.g. what each eBay policy contains, or reminders about your account).
