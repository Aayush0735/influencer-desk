"""Shared vocabulary for niches, places and languages. Used by the rules engine, scoring and the UI pickers."""

import re

NICHES: dict[str, list[str]] = {
    "Fashion": ["fashion", "style", "styling", "ootd", "outfit", "streetwear", "saree", "wardrobe", "apparel", "couture", "thrift"],
    "Beauty": ["beauty", "makeup", "skincare", "cosmetic", "cosmetics", "grwm", "haircare"],
    "Lifestyle": ["lifestyle", "daily life", "slow living", "routines", "vlog", "vlogger"],
    "Travel": ["travel", "travelling", "traveler", "wanderlust", "backpacking", "itinerary", "hotels", "hidden gems"],
    "Food": ["food", "foodie", "recipe", "recipes", "cooking", "baking", "chef", "cafe", "street food"],
    "Fitness": ["fitness", "workout", "gym", "yoga", "running", "strength training", "wellness"],
    "Technology": ["tech", "technology", "gadgets", "gadget", "smartphone", "coding", "software"],
    "Parenting": ["parenting", "mom", "mum", "motherhood", "dad", "toddler", "kids"],
    "Home & Decor": ["home decor", "decor", "interior", "interiors", "diy", "gardening"],
    "Finance": ["finance", "investing", "money", "budgeting", "personal finance"],
    "Gaming": ["gaming", "gamer", "esports", "streamer"],
    "Photography": ["photography", "photographer", "videography", "filmmaker"],
}

# Neighbouring niches earn partial relevance.
RELATED: dict[str, set[str]] = {
    "Fashion": {"Beauty", "Lifestyle"},
    "Beauty": {"Fashion", "Lifestyle"},
    "Lifestyle": {"Fashion", "Beauty", "Travel", "Home & Decor", "Food", "Fitness", "Parenting"},
    "Travel": {"Lifestyle", "Photography", "Food"},
    "Food": {"Lifestyle", "Travel"},
    "Fitness": {"Lifestyle"},
    "Technology": {"Gaming", "Photography"},
    "Parenting": {"Lifestyle", "Home & Decor"},
    "Home & Decor": {"Lifestyle", "Parenting"},
    "Finance": set(),
    "Gaming": {"Technology"},
    "Photography": {"Travel"},
}

CITIES: dict[str, str] = {
    "Mumbai": "India",
    "Delhi": "India",
    "New Delhi": "India",
    "Bengaluru": "India",
    "Bangalore": "India",
    "Hyderabad": "India",
    "Chennai": "India",
    "Kolkata": "India",
    "Pune": "India",
    "Jaipur": "India",
    "Ahmedabad": "India",
    "Goa": "India",
    "Lucknow": "India",
    "Kochi": "India",
    "Chandigarh": "India",
    "Dubai": "United Arab Emirates",
    "Abu Dhabi": "United Arab Emirates",
    "London": "United Kingdom",
    "Manchester": "United Kingdom",
    "New York": "United States",
    "Los Angeles": "United States",
    "Singapore": "Singapore",
    "Toronto": "Canada",
    "Sydney": "Australia",
    "Melbourne": "Australia",
}
CITY_ALIASES = {"Bangalore": "Bengaluru", "New Delhi": "Delhi"}

COUNTRIES: dict[str, list[str]] = {
    "India": ["india", "indian", "bharat"],
    "United Arab Emirates": ["united arab emirates", "uae", "emirates", "emirati"],
    "United Kingdom": ["united kingdom", "uk", "britain", "british", "england"],
    "United States": ["united states", "usa", "america", "american"],
    "Singapore": ["singapore", "singaporean"],
    "Canada": ["canada", "canadian"],
    "Australia": ["australia", "australian"],
}
COUNTRY_CODES = {
    "India": "IN",
    "United Arab Emirates": "AE",
    "United Kingdom": "GB",
    "United States": "US",
    "Singapore": "SG",
    "Canada": "CA",
    "Australia": "AU",
}
LANGUAGES = ["English", "Hindi", "Hinglish", "Tamil", "Telugu", "Marathi", "Bengali", "Gujarati", "Punjabi", "Malayalam", "Kannada", "Arabic", "French", "Spanish"]


def _has(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", text) is not None


def find_niches(text: str) -> list[str]:
    low = text.lower()
    scored = [(sum(_has(low, t) for t in [name.lower(), *terms]), name) for name, terms in NICHES.items()]
    return [name for hits, name in sorted(scored, key=lambda x: -x[0]) if hits]


def find_country(text: str) -> str | None:
    low = text.lower()
    for name, terms in COUNTRIES.items():
        if any(_has(low, t) for t in terms):
            return name
    city = find_city(text)
    return country_of(city) if city else None


def find_city(text: str) -> str | None:
    low = text.lower()
    for city in CITIES:
        if _has(low, city.lower()):
            return CITY_ALIASES.get(city, city)
    return None


def country_of(city: str) -> str | None:
    return CITIES.get(city)


def find_languages(text: str) -> list[str]:
    low = text.lower()
    return [name for name in LANGUAGES if _has(low, name.lower())]


def normalise_country(value: str | None) -> str | None:
    if not value:
        return None
    return find_country(value) or value.strip().title()
