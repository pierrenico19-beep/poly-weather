"""Classify using public Gamma event tags. Sports override any topical tags."""

import re
from concurrent.futures import ThreadPoolExecutor

from public import GAMMA
from wallet_intel.reads import get

FOCUS = ("Geopolitics", "Politics", "Corporate", "Awards")
SPORTS = ("Sports", "Esports")
ALERTABLE = FOCUS + ("Crypto", "Weather", "Economy", "Technology", "Culture", "Finance")
UNKNOWN = "Unknown"
ESPORT = {
    "esports",
    "e-sports",
    "counter-strike-2",
    "counter-strike",
    "cs2",
    "league-of-legends",
    "valorant",
    "dota-2",
    "dota2",
    "overwatch",
    "rainbow-six-siege",
}
SPORT = {
    "sport",
    "sports",
    "games",
    "soccer",
    "football",
    "premier-league",
    "epl",
    "nba",
    "nfl",
    "mlb",
    "nhl",
    "ncaa",
    "ncaab",
    "cfb",
    "ufc",
    "tennis",
    "rugby",
    "basketball",
    "baseball",
    "hockey",
    "cricket",
    "formula-1",
    "golf",
    "athletics",
    "boxing",
    "mma",
    "olympics",
}
ESPORT_SLUG = re.compile(r"^(cs2|csgo|dota2?|lol|val|valorant|ow2|r6|esports)-")
SPORT_SLUG = re.compile(
    r"^(epl|nba|nfl|mlb|nhl|ncaab|ncaaf|cfb|cbb|wnba|ucl|uel|fifwc|mls|ufc|atp|wta|f1|laliga|bundesliga|serie-a|ligue-1|premier-league)-|^(?!will-|does-|who-|what-|when-|how-|new-|china-|us-|uk-)[a-z0-9]{2,5}-[a-z0-9]{2,5}-[a-z0-9]{2,5}-20\d\d-\d\d-\d\d(?:-|$)"
)
MATCH = re.compile(
    r"\b(?:vs\.?\s|bo[1357]\b|touchdowns?\b|kickoff\b|counter-strike\b|league of legends\b|premier league\b|nba\b|nfl\b|esports\b)|\bspread:|\bo/u \d",
    re.IGNORECASE,
)


def sport_kind(slug, title="", tags=frozenset()):
    slug = slug.lower()
    if tags & ESPORT or ESPORT_SLUG.search(slug):
        return "Esports"
    if tags & SPORT or SPORT_SLUG.search(slug) or MATCH.search(title):
        return "Sports"
    return None


def category(event):
    slug = event["slug"].lower()
    title = event.get("title") or ""
    tags = {str(x.get("slug") or "").strip().lower() for x in (event.get("tags") or [])}
    tags.discard("")
    sport = sport_kind(slug, title, tags)
    if sport:
        return sport
    if not tags:
        return UNKNOWN
    if tags & {
        "awards",
        "oscars",
        "academy-awards",
        "grammys",
        "emmys",
        "golden-globes",
        "nobel-prize",
    }:
        return "Awards"
    if tags & {
        "geopolitics",
        "foreign-policy",
        "military",
        "military-action",
        "diplomacy",
        "war",
        "ceasefire",
    }:
        return "Geopolitics"
    if tags & {
        "politics",
        "election",
        "elections",
        "world-elections",
        "us-politics",
        "global-elections",
        "us-elections",
        "government",
    }:
        return "Politics"
    if (
        tags
        & {
            "mergers",
            "mergers-and-acquisitions",
            "acquisitions",
            "merger",
            "m-and-a",
            "ipo",
            "ipos",
            "ceo",
            "earnings",
            "corporate",
            "corporate-actions",
            "bankruptcy",
            "company-announcements",
        }
        or re.search(
            r"\b(acquire[ds]?|acquisition|merg(?:e|er)|ipo|ceo|go-public|buyout|takeover|bankrupt(?:cy)?|earnings|layoffs?|launch|announce|resign)\b",
            slug,
        )
        and tags
        & {"business", "finance", "tech", "companies", "stocks", "big-tech", "ai"}
    ):
        return "Corporate"
    if tags & {"crypto", "crypto-prices", "bitcoin", "ethereum"}:
        return "Crypto"
    if tags & {"weather", "daily-temperature"}:
        return "Weather"
    if tags & {"economy", "economics", "fed", "inflation", "interest-rates", "gdp"}:
        return "Economy"
    if tags & {"tech", "technology", "ai", "artificial-intelligence"}:
        return "Technology"
    if tags & {"pop-culture", "movies", "music", "entertainment"}:
        return "Culture"
    if tags & {"finance", "business", "stocks", "equities"}:
        return "Finance"
    return "Other"


def lookup(slugs):
    """Bound URL length and omit the bulky nested order markets."""
    slugs = sorted(set(slugs))

    def fetch(batch):
        try:
            events = get(
                GAMMA + "/events/keyset",
                slug=batch,
                include_markets="false",
                limit=len(batch),
            )["events"]
            return {e["slug"]: category(e) for e in events if e["slug"] in batch}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError):
            return {}

    result = {s: sport_kind(s) or UNKNOWN for s in slugs}
    if not slugs:
        return result
    with ThreadPoolExecutor(4) as pool:
        for batch in pool.map(
            fetch, [slugs[i : i + 30] for i in range(0, len(slugs), 30)]
        ):
            result.update(batch)
    return result


def notify(row):
    """Default to silence on unverified history, missing classification or conflicting metadata."""
    return (
        row.get("rules") in ("v2", "v3")
        and row.get("category") in ALERTABLE
        and row["signal"] in ("Established", "Established consensus")
        and not sport_kind(row["event"], row.get("question", ""))
    )
