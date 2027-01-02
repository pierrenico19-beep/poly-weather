"""Conservative topic overlap for paper signals, not a statistical correlation model."""

import re
from collections import defaultdict

LIMIT = 2
# Multiple matches count against each topic. Never assume opposite sides offset.
TOPICS = {
    "Iran": r"iran(?:ian)?s?|tehran|khamenei|irgc|hormuz",
    "Israel / Palestine": r"israel(?:i)?s?|gaza|palestin(?:e|ian)s?|hamas|netanyahu",
    "Russia / Ukraine": r"russia(?:n)?s?|ukrain(?:e|ian)s?|putin|zelensk(?:y|yy)|kyiv|moscow",
    "China / Taiwan": r"china|chinese|taiwan(?:ese)?|beijing|taipei",
    "Venezuela": r"venezuel(?:a|an)s?|maduro|caracas",
    "Cuba": r"cuba(?:n)?s?|havana",
    "Korean peninsula": r"korea(?:n)?s?|pyongyang|seoul",
    "Trump removal": r"trump (?:out|removed|resign|leave)|25th amendment",
    "Middle East shipping": r"hormuz|red sea|houthi(?:s)?",
    "Lebanon": r"leban(?:on|ese)|hezbollah|beirut",
    "Syria": r"syria(?:n)?s?|damascus",
    "India / Pakistan": r"india(?:n)?s?|pakistan(?:i)?s?|kashmir",
}


def topics(row):
    if row.get("category") not in ("Geopolitics", "Politics"):
        return []
    text = re.sub(r"[^a-z0-9]+", " ", (row["event"] + " " + row.get("question", "")).lower())
    names = [name for name, pattern in TOPICS.items()
             if re.search(r"\b(?:" + pattern + r")\b", text)]
    if "trump" in text and "impeach" in text and "Trump removal" not in names:
        names.append("Trump removal")
    return names


def portfolio(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["status"] == "open":
            for topic in topics(row):
                groups[topic].append(row)
    return groups


def apply(row, rows):
    if row["status"] != "open" or row.get("rules") != "v3":
        return
    tags = topics(row)
    if not tags:
        return
    groups = portfolio(rows)
    row["topics"] = " | ".join(tags)
    blocked = [name for name in tags if len(groups[name]) >= LIMIT]
    if blocked:
        row.update(status="pass_exposure", blocked_by=" | ".join(blocked),
                   shares="", fee="", notice="")


def report(rows):
    groups = portfolio(rows)
    lines = ["## Open political exposure", "",
             "Maximum two openings per recognized topic at a time under v3. Older positions count. "
             "A position may appear in multiple groups. Cost includes entry fees.", ""]
    for name, group in sorted(groups.items()):
        cost = sum(float(r["ask"]) * float(r["shares"]) + float(r["fee"]) for r in group)
        flag = " · new entries paused" if len(group) >= LIMIT else ""
        lines.append(f"- {name} · {len(group)} open · ${cost:.2f}{flag}")
    unmatched = sum(r["status"] == "open" and r["category"] in ("Politics", "Geopolitics")
                    and not topics(r) for r in rows)
    lines.append(f"- Unmatched political positions · {unmatched} open")
    lines.append(f"- Blocked by topic limit · {sum(r['status'] == 'pass_exposure' for r in rows)}")
    return "\n".join(lines)
