"""Event slug → IANA time zone. Unknown locations stay unclassified."""

import re

GROUPS = {
    "America/New_York": "nyc new-york-city miami atlanta boston washington-dc philadelphia",
    "America/Chicago": "chicago houston dallas austin",
    "America/Los_Angeles": "los-angeles san-francisco seattle las-vegas",
    "America/Denver": "denver",
    "America/Toronto": "toronto",
    "America/Argentina/Buenos_Aires": "buenos-aires",
    "America/Sao_Paulo": "sao-paulo",
    "America/Mexico_City": "mexico-city",
    "America/Panama": "panama-city",
    "Europe/Istanbul": "istanbul ankara",
    "Europe/Rome": "milan rome",
    "Europe/London": "london",
    "Europe/Paris": "paris",
    "Europe/Warsaw": "warsaw",
    "Europe/Berlin": "munich berlin",
    "Europe/Madrid": "madrid",
    "Europe/Amsterdam": "amsterdam",
    "Europe/Helsinki": "helsinki",
    "Europe/Moscow": "moscow",
    "Africa/Johannesburg": "cape-town",
    "Pacific/Auckland": "wellington",
    "Asia/Shanghai": "jinan zhengzhou shanghai wuhan guangzhou beijing chengdu qingdao chongqing shenzhen",
    "Asia/Hong_Kong": "hong-kong",
    "Asia/Taipei": "taipei",
    "Asia/Tokyo": "tokyo",
    "Asia/Seoul": "seoul busan",
    "Asia/Karachi": "karachi",
    "Asia/Kolkata": "lucknow",
    "Asia/Singapore": "singapore",
    "Asia/Manila": "manila",
    "Asia/Jakarta": "jakarta",
    "Asia/Kuala_Lumpur": "kuala-lumpur",
    "Asia/Riyadh": "jeddah",
    "Asia/Jerusalem": "tel-aviv",
}
ZONES = {slug: zone for zone, cities in GROUPS.items() for slug in cities.split()}
DAILY = re.compile(
    r"(?:arch-)*(highest|lowest)-temperature-in-(.+?)-on-([a-z]+-\d{1,2}-\d{4})$"
)
