"""Shared ingredient/title matching helpers.

Safeway and Costco return very different product shapes, but both need the
same basic behaviour: strip quantities and filler words from an ingredient,
compare the remaining tokens against a product name, and prefer a result whose
head noun is actually the thing the shopper asked for.
"""

from __future__ import annotations

import re

# Words that add noise to a product search but do not change what is wanted.
UNIT_WORDS = {
    "bag",
    "bags",
    "bottle",
    "bottles",
    "box",
    "boxes",
    "bunch",
    "bunches",
    "can",
    "cans",
    "clove",
    "cloves",
    "cup",
    "cups",
    "dash",
    "dashes",
    "gallon",
    "gallons",
    "gram",
    "grams",
    "head",
    "heads",
    "jar",
    "jars",
    "kg",
    "kilogram",
    "kilograms",
    "l",
    "lb",
    "lbs",
    "liter",
    "liters",
    "milliliter",
    "milliliters",
    "ml",
    "ounce",
    "ounces",
    "oz",
    "package",
    "packages",
    "pint",
    "pints",
    "pkg",
    "pound",
    "pounds",
    "quart",
    "quarts",
    "slice",
    "slices",
    "sprig",
    "sprigs",
    "stick",
    "sticks",
    "tablespoon",
    "tablespoons",
    "teaspoon",
    "teaspoons",
    "tbsp",
    "tsp",
}

FILLER_WORDS = {
    "a",
    "about",
    "an",
    "and",
    "chopped",
    "cooked",
    "crushed",
    "cubed",
    "diced",
    "finely",
    "for",
    "fresh",
    "freshly",
    "grated",
    "large",
    "medium",
    "minced",
    "more",
    "of",
    "optional",
    "or",
    "plus",
    "raw",
    "ripe",
    "roughly",
    "shredded",
    "sliced",
    "small",
    "the",
    "thinly",
    "to",
    "taste",
    "whole",
    "with",
    "without",
}

# Tokens that usually mean the result is a different kind of product (furniture,
# apparel, cleaning supplies, etc.) rather than the grocery item requested.
NON_FOOD_WORDS = {
    "apparel",
    "battery",
    "batteries",
    "beach",
    "bed",
    "bedding",
    "blanket",
    "blouse",
    "book",
    "books",
    "bowl",
    "bowls",
    "broom",
    "cable",
    "camera",
    "cardigan",
    "chair",
    "charger",
    "cleaner",
    "comforter",
    "container",
    "containers",
    "cooker",
    "cooler",
    "cotton",
    "curtain",
    "curtains",
    "cushion",
    "decor",
    "desk",
    "desk",
    "detergent",
    "dog",
    "dress",
    "duvet",
    "fabric",
    "fan",
    "frother",
    "furniture",
    "garden",
    "glass",
    "grill",
    "headphone",
    "headphones",
    "heater",
    "jacket",
    "kettle",
    "lamp",
    "laptop",
    "leather",
    "lotion",
    "luggage",
    "machine",
    "makeup",
    "maker",
    "mat",
    "mattress",
    "mixer",
    "monitor",
    "mop",
    "napkins",
    "ornament",
    "oven",
    "pan",
    "pants",
    "patio",
    "perfume",
    "pet",
    "pillow",
    "plastic",
    "plate",
    "plates",
    "pot",
    "pots",
    "printer",
    "razor",
    "republic",
    "rug",
    "shampoo",
    "shirt",
    "shoe",
    "shoes",
    "shorts",
    "skillet",
    "smoker",
    "soap",
    "sock",
    "socks",
    "speaker",
    "steel",
    "storage",
    "swing",
    "table",
    "tissues",
    "toaster",
    "toothpaste",
    "towel",
    "towels",
    "toy",
    "toys",
    "trash",
    "trivet",
    "vacuum",
    "vitamin",
    "vitamins",
    "wool",
    "wrap",
}

# Words that often describe a different product when they appear next to the
# requested head noun (peanut butter vs butter, egg nog vs eggs, ...).
DISTRACTOR_WORDS = {
    "apple",
    "almond",
    "bar",
    "bars",
    "beverage",
    "biscuit",
    "bite",
    "bites",
    "body",
    "breakfast",
    "cake",
    "cakes",
    "candy",
    "cashew",
    "chocolate",
    "cocoa",
    "condensed",
    "cookie",
    "cookies",
    "cracker",
    "crackers",
    "dish",
    "drink",
    "evaporated",
    "frittata",
    "frittatas",
    "frosting",
    "granola",
    "instant",
    "macadamia",
    "nog",
    "nugget",
    "nuggets",
    "peanut",
    "pie",
    "pies",
    "powder",
    "powdered",
    "protein",
    "pudding",
    "shake",
    "shakes",
    "shea",
    "sheet",
    "sheets",
    "shrimp",
    "snack",
    "snacks",
    "soda",
    "sunflower",
    "syrup",
    "zero",
}

# Modifiers that are useful context but not required in the product title.
GENERIC_MODIFIERS = {
    "baby",
    "boneless",
    "cage",
    "classic",
    "cooked",
    "dried",
    "extra",
    "fat",
    "free",
    "fresh",
    "frozen",
    "grass",
    "ground",
    "large",
    "lean",
    "light",
    "low",
    "medium",
    "organic",
    "original",
    "plain",
    "raw",
    "reduced",
    "salted",
    "skinless",
    "small",
    "sodium",
    "sugar",
    "unsalted",
    "virgin",
    "whole",
}

SIZE_SEGMENT_RE = re.compile(
    r"^\s*(?:\d|half\b|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|"
    r"eight\b|nine\b|ten\b|twelve\b|case\b|pack\b|total\b)",
    re.IGNORECASE,
)

# Segments after the product name that describe grade/size rather than the
# product itself, e.g. "Eggs, Large, 24-count".
GRADE_SEGMENT_RE = re.compile(
    r"^\s*(?:large|medium|small|extra\s+large|jumbo|grade|each|cage\s+free|"
    r"free\s+range|usda)\b",
    re.IGNORECASE,
)

TRAILING_GRADE_RE = re.compile(
    r"(?:\s+usda)?\s+grade\s+[a-z]\s*$", re.IGNORECASE
)

TRAILING_SIZE_WORDS = {
    "bag",
    "bags",
    "bottle",
    "bottles",
    "box",
    "boxes",
    "can",
    "cans",
    "case",
    "count",
    "ct",
    "each",
    "ea",
    "fl",
    "g",
    "gal",
    "gallon",
    "gallons",
    "jar",
    "jars",
    "kg",
    "l",
    "lb",
    "lbs",
    "liter",
    "liters",
    "ml",
    "ounce",
    "ounces",
    "oz",
    "pack",
    "packs",
    "piece",
    "pieces",
    "pound",
    "pounds",
    "roll",
    "rolls",
    "serving",
    "servings",
    "sheet",
    "sheets",
    "total",
}


PHRASE_SYNONYMS = {
    "toilet paper": "bath tissue",
    "toilet tissue": "bath tissue",
    "garbage bags": "trash bags",
    "laundry soap": "laundry detergent",
    "aluminum foil": "foil",
}


def apply_synonyms(text: str) -> str:
    normalized = " ".join((text or "").casefold().split())
    for phrase, replacement in PHRASE_SYNONYMS.items():
        normalized = normalized.replace(phrase, replacement)
    return normalized


def synonym_terms(ingredient: str) -> list[str]:
    return search_terms(apply_synonyms(ingredient))


def search_terms(ingredient: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", (ingredient or "").casefold())
    terms = [
        token
        for token in raw
        if not token.isdigit()
        and token not in UNIT_WORDS
        and token not in FILLER_WORDS
        and len(token) > 1
    ]
    return terms or raw or [(ingredient or "").strip().casefold()]


def build_query(ingredient: str) -> str:
    terms = search_terms(ingredient)
    return " ".join(terms).strip() or (ingredient or "").strip()


TOKEN_SYNONYMS = {
    "aluminum": {"foil"},
    "bath": {"toilet"},
    "detergent": {"soap"},
    "foil": {"aluminum"},
    "garbage": {"trash"},
    "paper": {"tissue"},
    "soap": {"detergent"},
    "tissue": {"paper"},
    "toilet": {"bath"},
    "trash": {"garbage"},
}


def token_variants(token: str) -> set[str]:
    variants = {token}
    if token.endswith("ies") and len(token) > 4:
        variants.add(token[:-3] + "y")
    if token.endswith("ves") and len(token) > 4:
        variants.add(token[:-3] + "f")
        variants.add(token[:-3] + "fe")
    if token.endswith("es") and len(token) > 3:
        variants.add(token[:-2])
    if token.endswith("s") and len(token) > 3:
        variants.add(token[:-1])
    variants |= TOKEN_SYNONYMS.get(token, set())
    return variants


def expanded_tokens(tokens: set[str]) -> set[str]:
    expanded = set(tokens)
    for token in tokens:
        expanded |= token_variants(token)
    return expanded


def name_tokens(name: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (name or "").casefold())


def head_noun(name: str) -> list[str]:
    """Return the tokens of the product's head phrase.

    Costco and Instacart names look like
    ``Kirkland Signature Whole Milk, 1 Gallon, 2-count``.  Everything before the
    first size segment is the product name; its last token is usually the head
    noun (``milk``).
    """
    segments = [segment.strip() for segment in (name or "").split(",")]
    kept: list[str] = []
    for segment in segments:
        if kept and (
            SIZE_SEGMENT_RE.match(segment) or GRADE_SEGMENT_RE.match(segment)
        ):
            break
        kept.append(segment)

    phrase = ", ".join(kept) if kept else (name or "")
    phrase = TRAILING_GRADE_RE.sub("", phrase)
    tokens = name_tokens(phrase)
    while tokens and (
        tokens[-1] in TRAILING_SIZE_WORDS or tokens[-1].isdigit()
    ):
        tokens.pop()
    return tokens


def score_name(name: str, terms: list[str]) -> dict[str, object] | None:
    """Score a product name against ingredient terms.

    Returns ``None`` when the name shares no meaningful token with the query.
    The score strongly prefers names whose head noun is the requested item and
    rejects obvious non-food matches.
    """
    if not terms:
        return None

    product_tokens = name_tokens(name)
    if not product_tokens:
        return None

    token_set = set(product_tokens)
    variants = {term: token_variants(term) for term in terms}
    matched = [term for term in terms if variants[term] & token_set]
    if not matched:
        return None

    # The final term is the product's head noun ("milk", "noodles", "optix").
    # Require it, and reject when a meaningful qualifier is missing.  Generic
    # modifiers such as "fresh" or "organic" are optional.
    if not (variants[terms[-1]] & token_set):
        return None
    unmatched = [term for term in terms if term not in matched]
    if any(term not in GENERIC_MODIFIERS for term in unmatched):
        return None

    toxic = [
        token
        for token in token_set
        if token not in terms
        and (token in NON_FOOD_WORDS or token in DISTRACTOR_WORDS)
    ]
    # A strong non-food signal should remove the candidate entirely.  Soft
    # distractors only lower its rank so legitimate variants remain visible.
    hard_toxic = [token for token in toxic if token in NON_FOOD_WORDS]
    if hard_toxic:
        return None

    head = head_noun(name)
    head_match = bool(head) and bool(
        variants.get(terms[-1], set()) & token_variants(head[-1])
    )
    # A single-word query is almost always asking for the product type itself
    # ("eggs", "milk", "flour"), so reject a name whose head noun is different
    # ("moon cakes", "milk chocolate", "flour tortillas").
    if len(terms) == 1 and not head_match:
        return None
    first_in_head = bool(head) and any(
        variants.get(terms[0], set()) & token_variants(token) for token in head
    )

    coverage = len(matched) / len(terms)
    score = coverage * 100.0
    score += len(matched) * 6.0
    score += 45.0 if head_match else -90.0
    score += 10.0 if first_in_head else -15.0
    score -= len(toxic) * 26.0
    score -= min(len(head), 25) * 0.5
    if head_match:
        score += max(0.0, 18.0 - (len(head) - 1) * 2.0)

    return {
        "score": score,
        "coverage": coverage,
        "matched": matched,
        "head_match": head_match,
        "distractors": toxic,
    }
