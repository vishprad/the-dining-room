"""
Dish recommender (P1).

    recommend(query, menu) -> {"recommendations": [{"menu_item_id", "reason"}],
                               "note": str, "mode": "rules", "understood": {...}}

Design: "the rules decide, nothing is invented".
  1. PARSE   the customer's text into hard constraints (veg, budget, spice, exclusions,
             allergies, course) with keyword rules. Handles common Hinglish.
  2. FILTER  the real menu: only AVAILABLE dishes that satisfy every hard constraint.
             Because we only ever pick from `menu`, we cannot invent a dish or
             recommend one that is sold out.
  3. RANK    what is left with a simple score (taste words, spice fit).
  4. EXPLAIN each pick with a template built from the constraints it satisfied.
  5. RELAX   if nothing matches: drop spice first, then stretch the budget 20%,
             and say so. Never relax veg, exclusions or allergies (those are safety).

Pure function: no database, no network, standard library only. P2's /api/recommend
passes in the menu from GET /api/menu (with live `available` / `servings_left`).
"""

import re

MAX_RESULTS = 3

# ---------------------------------------------------------------- vocabulary

NONVEG_WORDS = ["non veg", "non-veg", "nonveg", "chicken", "mutton", "fish", "prawn",
                "egg", "meat", "keema", "lamb"]
VEG_WORDS = ["veg", "vegetarian", "shakahari", "pure veg", "satvik"]
NO_MEAT_PHRASES = ["no meat", "without meat", "bina meat", "no non veg", "no nonveg", "no non-veg"]

# Checked in this order, longest phrases first, so "not spicy" never counts as "spicy".
SPICE_RULES = [
    (["not spicy", "less spicy", "no spice", "non spicy", "kam teekha", "kam tikha",
      "zero spice", "bland"], "max", 1),
    (["mild"], "max", 1),
    (["very spicy", "extra spicy", "super spicy", "bahut teekha", "bohot teekha",
      "fiery", "very hot"], "min", 3),
    (["spicy", "teekha", "tikha", "hot", "chatpata", "masaledar"], "min", 2),
]

CATEGORY_WORDS = {
    "starter": ["starter", "starters", "appetizer", "appetiser", "snack", "snacks"],
    "main": ["main", "mains", "main course", "curry", "sabzi", "gravy"],
    "bread": ["bread", "roti", "naan", "paratha"],
    "dessert": ["dessert", "desserts", "sweet dish", "meetha", "something sweet"],
    "drink": ["drink", "drinks", "beverage", "lassi", "chaas"],
}

# Allergy words -> allergen tag used in menu data.
ALLERGEN_WORDS = {
    "nuts": ["nut", "nuts", "peanut", "peanuts", "cashew", "almond"],
    "dairy": ["dairy", "lactose", "milk"],
    "gluten": ["gluten", "wheat", "celiac", "coeliac"],
    "soy": ["soy", "soya"],
}
ALLERGY_TRIGGERS = ["allergy", "allergic", "intolerant", "intolerance"]

# Jain food avoids root vegetables (and is vegetarian).
JAIN_EXCLUDES = ["onion", "garlic", "potato", "carrot"]

# Words that carry no meaning for ranking.
STOPWORDS = set("""
i im i'm want would like something some any a an the for me please give suggest recommend
show with and or but to of in on is it that this dish dishes food item items under below less
than within upto up max budget rs inr rupees ke andar tak se kam kuch chahiye koi ek hai
can you get what good best eat have order today tonight people person two three four
""".split())


# ---------------------------------------------------------------- helpers

def _norm(text):
    """Lowercase, unify currency symbols and spacing."""
    text = text.lower().replace("₹", " rs ").replace("rs.", "rs ")
    text = re.sub(r"[^\w\s'-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _has(text, phrase):
    """Whole-word / whole-phrase match (so 'veg' does not match 'vegetable')."""
    return re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w-])", text) is not None


def _singular(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _dish_text(d):
    """Everything we know about a dish, for exclusion and taste matching."""
    parts = [d.get("name", ""), d.get("description", ""), d.get("category", "")]
    parts += d.get("tags", []) + d.get("ingredients", []) + d.get("allergens", [])
    return _norm(" ".join(parts))


# ---------------------------------------------------------------- 1. parse

def parse(query):
    """Turn free text into constraints. Returns a dict; missing keys mean 'no preference'."""
    q = _norm(query)
    c = {"exclude": [], "allergens": [], "taste": [], "mentions": []}

    # Veg / non-veg. "no meat" means veg; check non-veg words before "veg"
    # because "non veg" contains "veg".
    if any(_has(q, p) for p in NO_MEAT_PHRASES):
        c["veg"] = True
    elif any(_has(q, w) for w in NONVEG_WORDS):
        c["veg"] = False
    elif any(_has(q, w) for w in VEG_WORDS) or _has(q, "jain"):
        c["veg"] = True

    if _has(q, "jain"):
        c["exclude"] += JAIN_EXCLUDES

    # Budget: "under 250", "below rs 250", "within 300", "250 ke andar", "250 tak", "max 250"
    m = (re.search(r"(?:under|below|less than|within|upto|up to|max|maximum|budget(?: of)?|not more than)\s*(?:rs\s*)?(\d{2,5})", q)
         or re.search(r"(\d{2,5})\s*(?:rs|rupees)?\s*(?:ke andar|ke under|tak|se kam|or less|max)", q))
    if m:
        c["max_price"] = int(m.group(1))

    # Spice: first matching rule wins (negatives are listed first).
    for phrases, kind, level in SPICE_RULES:
        hit = next((p for p in phrases if _has(q, p)), None)
        if hit:
            c["max_spice" if kind == "max" else "min_spice"] = level
            q = q.replace(hit, " ")  # so "no spice" is not read as "exclude spice"
            break

    # Course / category
    for cat, words in CATEGORY_WORDS.items():
        if any(_has(q, w) for w in words):
            c["category"] = cat
            break

    # Allergies: "allergic to nuts", "nut allergy", "no dairy", "lactose intolerant"
    allergy_context = any(_has(q, t) for t in ALLERGY_TRIGGERS)
    for allergen, words in ALLERGEN_WORDS.items():
        for w in words:
            if _has(q, w) and (allergy_context or re.search(r"(?:no|without|bina|avoid|free)\s+" + w, q)
                               or _has(q, w + " free")):
                c["allergens"].append(allergen)
                break
    if allergy_context and not c["allergens"]:
        c["allergy_unspecified"] = True

    # Exclusions: "without mushrooms", "no onion and garlic", "bina pyaaz"
    for m in re.finditer(r"\b(?:without|no|bina|except|avoid|skip)\s+([a-z' -]+?)(?=$|,| but | under | below | within | for | please)", q):
        for term in re.split(r"\s+(?:and|or)\s+|\s*,\s*", m.group(1)):
            term = term.strip()
            if not term or term in ("meat", "non veg", "nonveg", "non-veg", "spice", "spicy"):
                continue
            if any(term in ws for ws in ALLERGEN_WORDS.values()):
                continue  # already handled as an allergen
            c["exclude"].append(_singular(term))
    # Hinglish ingredient names -> English
    hinglish = {"pyaaz": "onion", "pyaz": "onion", "lehsun": "garlic", "lasun": "garlic",
                "aloo": "potato", "khumb": "mushroom"}
    c["exclude"] = sorted({hinglish.get(t, t) for t in c["exclude"]})

    # Taste words left over ("smoky", "creamy", "comfort") are used for ranking only.
    used = set()
    for words in [NONVEG_WORDS, VEG_WORDS, *CATEGORY_WORDS.values(), *ALLERGEN_WORDS.values(),
                  ALLERGY_TRIGGERS, c["exclude"]]:
        for w in words:
            used.update(w.split())
    c["taste"] = [w for w in q.split()
                  if w not in STOPWORDS and w not in used and _singular(w) not in used
                  and not w.isdigit() and len(w) > 2
                  and w not in ("without", "bina", "except", "avoid", "skip", "allergic")]
    return c


# ---------------------------------------------------------------- 2. filter

def _passes(d, c, ignore=()):
    """True if dish d satisfies every hard constraint not listed in `ignore`."""
    if not d.get("available", False):
        return False                                  # never recommend sold-out dishes
    if "veg" in c and d.get("is_veg") != c["veg"]:
        return False
    if "max_price" in c and "price" not in ignore and d["price"] > c["max_price"]:
        return False
    if "min_spice" in c and "spice" not in ignore and d.get("spice", 0) < c["min_spice"]:
        return False
    if "max_spice" in c and "spice" not in ignore and d.get("spice", 0) > c["max_spice"]:
        return False
    if "category" in c and "category" not in ignore and d.get("category") != c["category"]:
        return False
    text = _dish_text(d)
    if any(_has(text, term) for term in c["exclude"]):
        return False
    if any(a in d.get("allergens", []) for a in c["allergens"]):
        return False
    return True


# ---------------------------------------------------------------- 3. rank

def _score(d, c):
    text = _dish_text(d)
    s = 0.0
    s += 2.0 * sum(1 for t in c["taste"] if _has(text, t) or _has(text, _singular(t)))
    if "min_spice" in c:
        s += 0.5 * (d.get("spice", 0) - c["min_spice"])   # spicier is better if they asked for spicy
    if "max_spice" in c:
        s += 0.3 * (c["max_spice"] - d.get("spice", 0))   # milder is better if they asked for mild
    if "category" not in c and d.get("category") in ("starter", "main"):
        s += 0.5                                         # a "dish" usually means a starter or main
    return s


# ---------------------------------------------------------------- 4. explain

def _reason(d, c, relaxed):
    parts = []
    if c.get("veg") is True:
        parts.append("Veg ✓")
    elif c.get("veg") is False:
        parts.append("Non-veg ✓")
    if "category" in c and "category" not in relaxed:
        parts.append(f"{c['category'].capitalize()} ✓")
    if ("min_spice" in c or "max_spice" in c) and "spice" not in relaxed:
        parts.append(f"Spice {d.get('spice', 0)}/3 ✓")
    if "max_price" in c:
        mark = "✓" if d["price"] <= c["max_price"] else "(a little over)"
        parts.append(f"₹{d['price']} (budget ₹{c['max_price']}) {mark}")
    for term in c["exclude"]:
        parts.append(f"No {term} ✓")
    for a in c["allergens"]:
        parts.append(f"No {a} listed")
    text = _dish_text(d)
    matched = [t for t in c["taste"] if _has(text, t) or _has(text, _singular(t))]
    if matched:
        parts.append("Matches “" + ", ".join(matched) + "”")
    if not parts:
        parts.append(d.get("description") or "Popular choice")
    if 0 < d.get("servings_left", 99) <= 3:
        parts.append(f"Only {d['servings_left']} left")
    return " · ".join(parts)


# ---------------------------------------------------------------- main entry

def recommend(query, menu):
    c = parse(query or "")
    notes = []

    # If the customer names a dish that is sold out, say so and suggest similar ones.
    qn = _norm(query or "")
    for d in menu:
        if _has(qn, _norm(d["name"])):
            c["mentions"].append(d["id"])
            if not d.get("available", False):
                notes.append(f"Sorry, {d['name']} is sold out right now. Here are similar dishes.")
                c.setdefault("category", d.get("category"))
                c.setdefault("veg", d.get("is_veg"))

    # Filter, relaxing soft constraints step by step if nothing matches.
    relaxed = []
    steps = [(), ("spice",), ("spice", "price_stretch"), ("spice", "price_stretch", "category")]
    for ignore in steps:
        cc = dict(c)
        if "price_stretch" in ignore and "max_price" in c:
            cc["max_price"] = int(c["max_price"] * 1.2)
        candidates = [d for d in menu if _passes(d, cc, ignore=[i for i in ignore if i != "price_stretch"])]
        if candidates:
            relaxed = list(ignore)
            break
    else:
        candidates = []

    if relaxed:
        what = {"spice": "spice level", "price_stretch": "budget (up to 20% more)", "category": "course"}
        notes.append("Nothing matched exactly, so I relaxed the " + " and ".join(what[r] for r in relaxed) + ".")

    candidates.sort(key=lambda d: (-_score(d, c), d["price"]))
    picks = candidates[:MAX_RESULTS]

    if not picks:
        notes.append("I couldn't find an available dish that fits. Please ask our staff for help.")
    if c["allergens"] or c.get("allergy_unspecified"):
        notes.append("Allergy note: our recipes don't list this, but kitchens can have cross-contact. "
                     "Please confirm with staff before ordering.")
    if not any(k in c for k in ("veg", "max_price", "min_spice", "max_spice", "category")) \
            and not c["exclude"] and not c["taste"]:
        notes.append("Tip: tell me veg or non-veg, how spicy, and your budget for better picks.")

    return {
        "recommendations": [{"menu_item_id": d["id"], "reason": _reason(d, c, relaxed)} for d in picks],
        "note": " ".join(notes),
        "mode": "rules",
        # What we understood, so the UI can show "Looking for: veg · spicy · under ₹250".
        "understood": {k: v for k, v in c.items() if v not in ([], None) and k != "mentions"},
    }
