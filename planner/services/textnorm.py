import re

_ABBREV = {"saint": "st", "sainte": "ste", "mount": "mt", "fort": "ft", "township": "twp",
           "heights": "hts", "junction": "jct", "springs": "spgs", "spring": "spg"}
_PREFIX = re.compile(r"^(mc|mac|de|la|le|el|du) (?=\w)")


def normalize_place(name: str) -> str:
    s = name.lower().strip().replace("&", " and ")
    s = re.sub(r"[.'’`]", "", s)
    s = re.sub(r"[-/]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = " ".join(_ABBREV.get(t, t) for t in s.split())
    return _PREFIX.sub(lambda m: m.group(1), s)


US_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}
_STATE_CODES = {name.upper(): code for code, name in US_STATES.items()}


def state_code(text: str) -> str | None:
    """Return the USPS code for a US state name or abbreviation."""
    key = " ".join(text.replace(".", "").upper().split())
    return key if key in US_STATES else _STATE_CODES.get(key)
