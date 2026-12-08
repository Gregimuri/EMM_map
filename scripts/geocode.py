# -*- coding: utf-8 -*-
"""Geocode the EMM sheet addresses and write data/points.json.

Yandex suggest is used first (house-level, including корпус).
Nominatim is the fallback for addresses Yandex does not resolve to a building.
"""

from __future__ import annotations

import argparse
import base64
import csv
import http.client
import json
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE_PATH = DATA / "geocode-cache.json"
SOURCE_CSV = Path(r"C:\Users\Григорий\AppData\Local\Temp\emm_sheet_fresh.csv")
SHEET_ID = "1SLLDFAm20Fmg0O4HGklP6kvK4FWdfd3_lFK95dZkxFA"
SHEET_GID = "624998739"

YANDEX_UA = "Mozilla/5.0"
NOMINATIM_UA = "EMM-map/1.0 (retail store map; one-time geocode)"

STREET_ABBR = {
    "ул": "улица",
    "пер": "переулок",
    "пр-кт": "проспект",
    "ш": "шоссе",
    "б-р": "бульвар",
    "наб": "набережная",
    "пл": "площадь",
    "туп": "тупик",
    "мкр": "микрорайон",
    "кв-л": "квартал",
    "тер": "территория",
    "км": "километр",
    "дор": "дорога",
}
STREET_KEEP = {
    "проезд",
    "аллея",
    "тракт",
    "линия",
    "шоссе",
    "улица",
    "переулок",
    "проспект",
    "бульвар",
    "площадь",
    "набережная",
    "микрорайон",
    "тупик",
    "квартал",
    "территория",
}
PLACE_KIND = {
    "г": "г",
    "с": "село",
    "д": "деревня",
    "п": "поселок",
    "рп": "поселок",
    "пгт": "поселок",
    "ст-ца": "станица",
    "х": "хутор",
    "аул": "аул",
    "снт": "СНТ",
    "нп": "поселок",
    "дп": "поселок",
    "гп": "поселок",
    "п/ст": "поселок",
    "п/о": "поселок",
    "сл": "слобода",
}
# South, north, west, east. Padding keeps border towns, and rejects another country.
REGION_BOXES = (
    ("ханты-мансий", (58.3, 66.2, 58.5, 86.5)),
    ("ямало-ненец", (62.5, 74.0, 61.5, 87.0)),
    ("чуваш", (54.5, 56.6, 45.6, 48.7)),
    ("кемеров", (52.0, 56.7, 84.3, 89.6)),
    ("санкт-петербург", (59.6, 60.3, 29.3, 30.9)),
    ("ленинградск", (58.35, 61.45, 27.3, 35.9)),
    ("московская", (54.15, 56.95, 35.0, 40.35)),
    ("москва г", (55.1, 56.05, 36.7, 38.05)),
    ("нижегород", (54.35, 58.25, 41.1, 48.1)),
    ("новгородск", (56.95, 59.55, 29.4, 36.4)),
    ("свердлов", (56.0, 62.0, 57.2, 66.3)),
    ("краснояр", (51.4, 78.5, 77.5, 113.5)),
    ("краснодар", (43.3, 46.95, 36.4, 41.9)),
    ("новосибир", (53.1, 57.3, 74.8, 85.2)),
    ("ростовск", (45.8, 50.4, 38.1, 44.4)),
    ("тюменск", (55.1, 60.0, 64.7, 75.3)),
    ("воронеж", (49.4, 52.7, 38.0, 43.0)),
    ("татарстан", (54.1, 56.9, 47.1, 54.4)),
    ("челябин", (51.8, 56.5, 57.0, 63.5)),
    ("тверск", (55.5, 58.7, 31.6, 38.4)),
    ("белгород", (49.7, 51.5, 35.2, 39.4)),
    ("ярослав", (56.7, 58.9, 37.4, 41.3)),
    ("башкортостан", (51.4, 56.6, 53.1, 60.1)),
    ("пермск", (56.0, 61.8, 51.6, 59.6)),
    ("омская", (53.3, 58.7, 70.2, 76.3)),
    ("курск", (50.8, 52.4, 33.9, 38.6)),
    ("волгоград", (47.6, 51.4, 41.1, 47.4)),
    ("ульянов", (52.5, 55.0, 45.7, 50.3)),
    ("самар", (51.7, 54.8, 47.7, 52.7)),
    ("кировск", (56.4, 61.2, 46.2, 53.9)),
    ("брянск", (51.9, 54.1, 31.1, 35.5)),
    ("ставрополь", (43.8, 46.3, 40.7, 45.9)),
    ("оренбург", (50.3, 54.5, 50.4, 61.7)),
    ("архангель", (60.6, 66.6, 36.4, 50.0)),
    ("саратов", (50.1, 53.0, 42.4, 50.7)),
    ("иркутск", (51.0, 64.8, 95.3, 119.2)),
    ("калужск", (53.2, 55.4, 33.3, 37.4)),
    ("алтайский", (50.5, 54.3, 77.8, 87.2)),
    ("алтай респ", (49.4, 52.7, 83.4, 89.9)),
    ("рязан", (53.2, 55.5, 38.6, 42.4)),
    ("тульск", (52.8, 54.9, 35.8, 39.0)),
    ("вологод", (58.3, 61.7, 34.6, 47.3)),
    ("удмурт", (55.8, 58.7, 51.1, 54.5)),
    ("псков", (55.5, 59.1, 27.2, 31.6)),
    ("мурман", (65.9, 70.0, 28.3, 41.6)),
    ("астрахан", (45.2, 48.9, 44.8, 49.3)),
    ("тамбов", (51.5, 53.9, 40.1, 43.1)),
    ("смолен", (53.5, 56.2, 30.6, 35.3)),
    ("липецк", (51.7, 53.6, 37.6, 40.4)),
    ("коми респ", (59.1, 68.6, 45.2, 66.4)),
    ("орлов", (51.8, 53.8, 34.7, 38.1)),
    ("владимирск", (55.0, 56.9, 37.9, 42.7)),
    ("ивановск", (56.3, 57.7, 39.4, 43.1)),
    ("курган", (54.2, 56.9, 61.9, 68.6)),
    ("томск", (55.5, 61.0, 75.0, 89.6)),
    ("карел", (60.6, 66.8, 29.4, 38.0)),
    ("пензен", (52.5, 54.1, 42.1, 47.0)),
    ("кабардино", (42.8, 44.1, 42.3, 44.6)),
    ("адыге", (43.9, 45.2, 38.6, 40.9)),
    ("костром", (57.3, 59.5, 40.5, 47.7)),
    ("дагестан", (41.1, 44.9, 45.0, 48.9)),
    ("марий", (55.7, 57.5, 45.5, 50.3)),
    ("мордов", (53.5, 55.3, 42.1, 46.8)),
    ("хакас", (51.4, 55.1, 87.8, 92.1)),
    ("карачаево", (43.1, 44.5, 40.7, 42.7)),
    ("осети", (42.5, 43.6, 43.3, 44.9)),
    ("калмык", (44.7, 47.9, 43.9, 47.9)),
    ("екатеринбург", (56.55, 57.05, 60.25, 60.95)),
)
REGION_SUF = {"Респ", "край", "обл", "АО"}
GENERIC_STREET = {
    "улица",
    "переулок",
    "проспект",
    "шоссе",
    "бульвар",
    "набережная",
    "проезд",
    "площадь",
    "тупик",
    "аллея",
    "тракт",
    "линия",
    "дорога",
    "микрорайон",
    "квартал",
    "территория",
    "километр",
}


def norm(value: str) -> str:
    return (
        (value or "")
        .lower()
        .replace("ё", "е")
        .replace("—", "-")
        .replace("–", "-")
        .replace("№", "")
    )


def region_clause(address: str) -> str:
    parts = [part.strip() for part in address.split(",") if part.strip()]
    if parts and re.fullmatch(r"\d{6}", parts[0]):
        parts = parts[1:]
    return norm(parts[0]) if parts else ""


def region_bbox(address: str):
    text = region_clause(address)
    if "алтай респ" in text or text.startswith("республика алтай"):
        return (49.4, 52.7, 83.4, 89.9)
    for key, box in REGION_BOXES:
        if re.search(r"(?<![а-я])" + re.escape(key), text):
            return box
    return None


def inside_bbox(lat: float, lon: float, box) -> bool:
    south, north, west, east = box
    return south <= lat <= north and west <= lon <= east


def has_word(hay: str, needle: str) -> bool:
    if not needle:
        return False
    return re.search(
        r"(?<![0-9a-zа-я])" + re.escape(needle) + r"(?![0-9a-zа-я])",
        hay,
    ) is not None


def read_varint(buf: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while index < len(buf) and shift <= 35:
        byte = buf[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, index
        shift += 7
    raise ValueError("bad varint")


def parse_protobuf(buf: bytes) -> list[tuple[int, int, bytes | int]]:
    index = 0
    fields = []
    while index < len(buf):
        try:
            key, index = read_varint(buf, index)
        except ValueError:
            break
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, index = read_varint(buf, index)
            fields.append((field, wire, value))
        elif wire == 1:
            fields.append((field, wire, buf[index : index + 8]))
            index += 8
        elif wire == 2:
            length, index = read_varint(buf, index)
            fields.append((field, wire, buf[index : index + length]))
            index += length
        elif wire == 5:
            fields.append((field, wire, buf[index : index + 4]))
            index += 4
        else:
            break
    return fields


def coords_from_uri(uri: str) -> tuple[float, float] | None:
    if "data=" not in uri:
        return None
    payload = uri.split("data=", 1)[1].split("&", 1)[0].rstrip(",")
    payload = payload.replace("-", "+").replace("_", "/")
    payload += "=" * ((4 - len(payload) % 4) % 4)
    try:
        raw = base64.b64decode(payload)
        fields = parse_protobuf(raw)
    except Exception:
        return None
    for field, wire, value in fields:
        if field != 4 or wire != 2 or not isinstance(value, (bytes, bytearray)):
            continue
        numbers = []
        for _, sub_wire, sub_value in parse_protobuf(value):
            if sub_wire == 5 and isinstance(sub_value, (bytes, bytearray)) and len(sub_value) == 4:
                numbers.append(struct.unpack("<f", sub_value)[0])
        if len(numbers) >= 2:
            lon, lat = float(numbers[0]), float(numbers[1])
            if in_russia(lat, lon):
                return round(lat, 6), round(lon, 6)
    return None


def in_russia(lat: float, lon: float) -> bool:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    if not (41.0 <= lat <= 82.0):
        return False
    return lon >= 19.0 or lon <= -168.0


_thread_state = threading.local()


def yandex_connection() -> http.client.HTTPSConnection:
    connection = getattr(_thread_state, "connection", None)
    if connection is None:
        connection = http.client.HTTPSConnection("suggest-maps.yandex.ru", timeout=20)
        _thread_state.connection = connection
    return connection


def yandex_search(query: str) -> list[dict]:
    path = "/suggest-geo?" + urllib.parse.urlencode(
        {
            "bases": "geo",
            "lang": "ru_RU",
            "origin": "jsapi2Geocoder",
            "v": "9",
            "part": query,
        }
    )
    headers = {"User-Agent": YANDEX_UA, "Accept-Language": "ru", "Connection": "keep-alive"}
    text = ""
    last_error = None
    for _attempt in range(2):
        connection = yandex_connection()
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            text = response.read().decode("utf-8", "replace")
            if response.status != 200:
                raise urllib.error.HTTPError(path, response.status, response.reason, hdrs=None, fp=None)
            last_error = None
            break
        except Exception as error:  # noqa: BLE001
            last_error = error
            try:
                connection.close()
            except Exception:
                pass
            _thread_state.connection = None
    if last_error:
        raise last_error
    start = text.find("(")
    end = text.rfind(")")
    data = json.loads(text[start + 1 : end])
    found = []
    for item in data.get("results") or []:
        title = ((item.get("title") or {}).get("text")) or ""
        subtitle = ((item.get("subtitle") or {}).get("text")) or ""
        coords = coords_from_uri(item.get("uri") or "")
        found.append(
            {
                "tags": item.get("tags") or [],
                "title": title,
                "subtitle": subtitle,
                "lat": coords[0] if coords else None,
                "lon": coords[1] if coords else None,
            }
        )
    return found


def nominatim_search(query: str) -> list[dict]:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {
            "q": query,
            "format": "jsonv2",
            "addressdetails": "1",
            "limit": "5",
            "countrycodes": "ru",
        }
    )
    request = urllib.request.Request(
        url,
        headers={"User-Agent": NOMINATIM_UA, "Accept-Language": "ru"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    found = []
    for item in data:
        address = item.get("address") or {}
        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if not in_russia(lat, lon):
            continue
        found.append(
            {
                "tags": ["house"] if item.get("place_rank", 0) >= 30 else ["street"],
                "title": ", ".join(
                    part
                    for part in (
                        address.get("road") or address.get("pedestrian") or "",
                        address.get("house_number") or "",
                    )
                    if part
                )
                or item.get("display_name", ""),
                "subtitle": ", ".join(
                    part
                    for part in (
                        address.get("city"),
                        address.get("town"),
                        address.get("village"),
                        address.get("hamlet"),
                        address.get("suburb"),
                        address.get("state"),
                    )
                    if part
                ),
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "house_number": address.get("house_number") or "",
                "rank": item.get("place_rank") or 0,
                "display": item.get("display_name") or "",
            }
        )
    return found


def classify(part: str) -> tuple[str, str]:
    raw = re.sub(r"\s+", " ", part).strip()
    base = re.sub(r"\([^)]*\)", " ", raw)
    base = re.sub(r"\s*ж/?д\.?\s*ст\.?$", "", base, flags=re.I)
    base = re.sub(r"\s+", " ", base).strip(" ,.")
    if not base:
        return "skip", raw
    tokens = base.split()
    first = tokens[0]
    first_key = first.lower().rstrip(".")
    if re.match(r"^(кв|помещ|пом)\.?", first, re.I):
        return "skip", raw
    if first_key == "дом":
        match = re.search(r"№\s*(.+)$", base, re.I)
        house = match.group(1).strip() if match else " ".join(tokens[1:])
        house = re.sub(r"^стр\.?\s*", "строение ", house, flags=re.I)
        return "house", house.strip()
    if first_key in {"зд", "влд", "двлд"}:
        return "house", tokens[-1]
    if first_key in {"корпус", "литера", "лит"} or first_key == "к":
        return "korpus", " ".join(tokens[1:]).strip()
    if first_key in {"стр", "строение"}:
        return "korpus", " ".join(tokens[1:]).strip()
    last = tokens[-1]
    last_key = last.lower().rstrip(".")
    if last in STREET_ABBR or last_key in STREET_ABBR:
        kind = STREET_ABBR.get(last) or STREET_ABBR[last_key]
        name = " ".join(tokens[:-1]).strip()
        return "street", f"{kind} {name}".strip()
    if last_key in STREET_KEEP and last not in STREET_ABBR:
        return "street", base
    if first_key in STREET_ABBR and len(tokens) > 1:
        return "street", f"{STREET_ABBR[first_key]} {' '.join(tokens[1:])}".strip()
    place_key = last if last in PLACE_KIND else last_key if last_key in PLACE_KIND else ""
    if place_key:
        return "place", f"{place_key}|{' '.join(tokens[:-1]).strip()}"
    if last in REGION_SUF:
        return "region", f"{last}|{' '.join(tokens[:-1]).strip()}"
    if re.search(r"республика|область|автономн", base, re.I):
        return "region", f"raw|{base}"
    if last == "р-н":
        return "district", " ".join(tokens[:-1]).strip()
    if re.fullmatch(r"\d+[A-Za-zА-Яа-яЁё]?(?:/\d+[A-Za-zА-Яа-яЁё]?)?", base):
        return "house", base
    return "extra", base


def region_text(name: str, suffix: str) -> str:
    if suffix == "raw":
        return name
    if suffix == "Респ":
        if name.lower().endswith(("ская", "ский")):
            return f"{name} Республика"
        return f"Республика {name}"
    if suffix == "обл":
        return name if "область" in name.lower() else f"{name} область"
    if suffix == "край":
        return name if name.lower().endswith("край") else f"{name} край"
    return name


def parse_address(address: str) -> dict:
    parts = [part.strip() for part in address.split(",") if part.strip()]
    if parts and re.fullmatch(r"\d{6}", parts[0]):
        parts = parts[1:]
    places = []
    streets = []
    extras = []
    region = ""
    house = ""
    korpus = ""
    for part in parts:
        kind, value = classify(part)
        if kind == "place":
            suffix, name = value.split("|", 1)
            places.append((name, suffix))
        elif kind == "street":
            streets.append(value)
        elif kind == "region" and not region:
            suffix, name = value.split("|", 1)
            region = region_text(name, suffix)
        elif kind == "house" and not house:
            house = value
        elif kind == "korpus" and not korpus:
            korpus = value
        elif kind == "extra":
            extras.append(value)
    locality_name, locality_kind = places[-1] if places else ("", "")
    parent_name = ""
    if locality_kind and locality_kind != "г":
        for name, kind in reversed(places[:-1]):
            if name and name != locality_name:
                parent_name = name
                break
    real_streets = [
        street
        for street in streets
        if not street.startswith("микрорайон") and not street.startswith("квартал") and not street.startswith("территория")
    ]
    street = (real_streets or streets or [""])[-1]
    street_natural = ""
    if street:
        bits = street.split(" ", 1)
        if len(bits) == 2 and bits[0] in GENERIC_STREET:
            street_natural = f"{bits[1]} {bits[0]}"
        else:
            street_natural = street
    return {
        "locality": locality_name,
        "locality_kind": PLACE_KIND.get(locality_kind, "") if locality_kind != "г" else "",
        "parent": parent_name,
        "street": street,
        "street_natural": street_natural,
        "house": house,
        "korpus": korpus,
        "region": region,
        "extra": extras[-1] if extras else "",
        "bbox": region_bbox(address),
    }


def join_query(*parts: str) -> str:
    cleaned = []
    for part in parts:
        part = re.sub(r"\s+", " ", (part or "")).strip(" ,")
        if part and part not in cleaned:
            cleaned.append(part)
    return ", ".join(cleaned)


def build_queries(parsed: dict) -> list[str]:
    house = parsed["house"]
    korpus = parsed["korpus"]
    house_full = f"{house} корпус {korpus}".strip() if house and korpus else house
    house_short = f"{house}к{korpus}" if house and korpus else ""
    street = parsed["street"] or parsed["extra"]
    natural = parsed["street_natural"]
    loc = parsed["locality"]
    parent = parsed["parent"]
    kind = parsed["locality_kind"]
    region = parsed["region"]
    street_plain = re.sub(r"(^|\s)[А-ЯA-Z]\.", r"\1", street)
    street_plain = re.sub(r"\bим\.?\s+", "", street_plain, flags=re.I)
    street_plain = re.sub(r"\s+", " ", street_plain).strip()
    street_alt = re.sub(r"(\d+)-го\b", r"\1", street_plain)
    natural_alt = re.sub(r"(\d+)-го\b", r"\1", natural)
    locality_alt = re.sub(r"^им\s+", "имени ", loc, flags=re.I)
    queries = [
        join_query(parent, f"{kind} {loc}".strip() if kind else loc, street, house_full, region),
        join_query(parent, f"{kind} {loc}".strip() if kind else loc, street, house_short or house_full, region),
        join_query(loc, f"{natural} {house}".strip() if natural else "", region),
        join_query(f"{kind} {locality_alt}".strip(), house_full, region),
        join_query(parent, locality_alt if locality_alt != loc else "", street_alt if street_alt != street else "", house_full, region),
        join_query(loc, f"{natural_alt} {house}".strip() if natural_alt != natural else "", region),
        join_query(parent, loc, street_plain if street_plain != street else "", house_full),
        join_query(loc, street_plain, house if korpus else ""),
        join_query(loc, re.sub(r"(\d+)-го\b", r"\1", natural), house, region) if re.search(r"\d+-го", natural) else "",
    ]
    unique = []
    seen = set()
    for query in queries:
        if query and query not in seen:
            seen.add(query)
            unique.append(query)
    return unique


def house_variants(house: str, korpus: str) -> set[str]:
    variants = set()
    number = norm(house).replace(" ", "")
    if not number:
        return variants
    suffix = norm(korpus).replace(" ", "")
    variants.add(number)
    if "/" in number and not suffix:
        left, right = number.split("/", 1)
        variants.update({f"{left}к{right}", f"{left}с{right}", f"{left}/{right}"})
    if suffix:
        variants.update(
            {
                f"{number}к{suffix}",
                f"{number}/{suffix}",
                f"{number}{suffix}",
                f"{number}с{suffix}",
                f"{number}корпус{suffix}",
            }
        )
    return {item for item in variants if item}


def title_house(title: str) -> str:
    tail = norm(title).split(",")[-1]
    return re.sub(r"[^0-9a-zа-я/]", "", tail)


def street_tokens(street: str) -> list[str]:
    tokens = []
    for token in re.findall(r"[0-9a-zа-я-]{3,}", norm(street)):
        if token not in GENERIC_STREET:
            tokens.append(token)
    return tokens


def score_hit(hit: dict, parsed: dict) -> int:
    if hit.get("lat") is None:
        return 0
    box = parsed.get("bbox")
    if box and not inside_bbox(hit["lat"], hit["lon"], box):
        return 0
    blob = norm(f"{hit.get('subtitle','')} {hit.get('title','')} {hit.get('display','')}")
    if parsed["locality"] and not has_word(blob, norm(parsed["locality"])):
        return 0
    if parsed["parent"] and parsed["locality"]:
        # Parent is a hint, not a requirement: villages are often enough.
        pass
    tokens = street_tokens(parsed["street"])
    if tokens and not any(has_word(blob, token) for token in tokens):
        return 0
    if not parsed["house"]:
        tags = hit.get("tags") or []
        if "house" in tags or "street" in tags:
            return 45
        return 35
    got = hit.get("house_number") or title_house(hit.get("title") or "")
    got = re.sub(r"[^0-9a-zа-я/]", "", norm(got).replace(" ", ""))
    plain = re.sub(r"[^0-9a-zа-я/]", "", norm(parsed["house"]).replace(" ", ""))
    forms = house_variants(parsed["house"], parsed["korpus"])
    exact_korpus = {item for item in forms if item != plain}
    if parsed["korpus"] and got in exact_korpus:
        return 100
    if plain and got in {plain, f"к{plain}"}:
        return 72 if parsed["korpus"] else 96
    if got == plain or (not parsed["korpus"] and got in forms):
        return 72 if parsed["korpus"] else 96
    if plain and got.startswith(plain) and len(got) > len(plain) and not got[len(plain)].isdigit():
        return 70 if not parsed["korpus"] else 58
    return 0


def precision_for(score: int, parsed: dict) -> str:
    if score >= 90:
        return "house"
    if score >= 70:
        return "building"
    if parsed["house"] and score >= 50:
        return "street"
    if score >= 35:
        return "locality" if not parsed["street"] else "street"
    return ""


def best_hit(hits: list[dict], parsed: dict) -> dict | None:
    best = None
    best_score = 0
    for hit in hits:
        score = score_hit(hit, parsed)
        if score > best_score:
            best_score = score
            best = hit
    if not best:
        return None
    return {
        "lat": best["lat"],
        "lon": best["lon"],
        "score": best_score,
        "precision": precision_for(best_score, parsed),
        "label": ", ".join(part for part in (best.get("title"), best.get("subtitle")) if part),
    }


class RateLimiter:
    def __init__(self, interval: float):
        self.interval = interval
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next_at - now)
            self.next_at = max(now, self.next_at) + self.interval
        if delay:
            time.sleep(delay)


def call_with_retry(fn, query: str, limiter: RateLimiter, attempts: int = 4):
    last_error = None
    for attempt in range(attempts):
        limiter.wait()
        try:
            return fn(query)
        except urllib.error.HTTPError as error:
            last_error = error
            time.sleep(2.5 * (attempt + 1) if error.code == 429 else 1.2 * (attempt + 1))
        except Exception as error:  # noqa: BLE001 - keep the batch going
            last_error = error
            time.sleep(1.0 * (attempt + 1))
    raise last_error


def geocode_address(address: str, yandex_limit: RateLimiter, nominatim_limit: RateLimiter) -> dict:
    parsed = parse_address(address)
    best = None
    used = ""
    for query in build_queries(parsed):
        try:
            hits = call_with_retry(yandex_search, query, yandex_limit)
        except Exception as error:  # noqa: BLE001
            hits = []
            used = f"yandex error: {error}"
        candidate = best_hit(hits, parsed)
        if candidate and (best is None or candidate["score"] > best["score"]):
            best = candidate
            best["query"] = query
            best["source"] = "yandex"
        if best and best["score"] >= 95:
            return best
        if best and best["score"] >= 72 and not parsed["korpus"]:
            return best
    if best and best["score"] >= 70:
        return best
    if parsed["street"] and (best is None or best["score"] < 50):
        plain_street = re.sub(r"(^|\s)[А-ЯA-Z]\.", r"\1", parsed["street"])
        plain_street = re.sub(r"\s+", " ", re.sub(r"\bим\.?\s+", "", plain_street, flags=re.I)).strip()
        street_queries = [
            join_query(parsed["parent"], parsed["locality"], parsed["street"]),
            join_query(parsed["locality"], plain_street),
        ]
        relaxed = dict(parsed)
        relaxed["house"] = ""
        relaxed["korpus"] = ""
        for street_query in dict.fromkeys(query for query in street_queries if query):
            try:
                street_hits = call_with_retry(yandex_search, street_query, yandex_limit)
            except Exception:
                street_hits = []
            for hit in street_hits:
                if "street" not in (hit.get("tags") or []):
                    continue
                if score_hit(hit, relaxed) < 35 or hit.get("lat") is None:
                    continue
                best = {
                    "lat": hit["lat"],
                    "lon": hit["lon"],
                    "score": 50,
                    "precision": "street",
                    "label": ", ".join(part for part in (hit.get("title"), hit.get("subtitle")) if part),
                    "query": street_query,
                    "source": "yandex-street",
                }
                break
            if best and best.get("score", 0) >= 50:
                break
    nominatim_query = join_query(
        f"{parsed['street_natural']} {parsed['house']}".strip(),
        parsed["locality"],
        parsed["region"],
        "Россия",
    )
    try:
        hits = call_with_retry(nominatim_search, nominatim_query, nominatim_limit)
    except Exception:
        hits = []
    candidate = best_hit(hits, parsed)
    if candidate and (best is None or candidate["score"] > best["score"]):
        best = candidate
        best["query"] = nominatim_query
        best["source"] = "nominatim"
    if best and best["score"] >= 35:
        return best
    return {
        "lat": None,
        "lon": None,
        "score": best["score"] if best else 0,
        "precision": "",
        "label": "",
        "query": used or nominatim_query,
        "source": "",
    }


def load_rows() -> list[dict]:
    if not SOURCE_CSV.exists():
        raise SystemExit(f"Missing source CSV: {SOURCE_CSV}")
    rows = list(csv.reader(SOURCE_CSV.read_text(encoding="utf-8-sig").splitlines()))
    points = []
    for index, row in enumerate(rows[1:], start=2):
        row = row + [""] * (13 - len(row))
        points.append(
            {
                "row": index,
                "id": f"{row[0].strip()}-{index}",
                "objectNumber": row[0].strip(),
                "name": row[1].strip(),
                "region": row[2].strip(),
                "address": row[3].strip(),
                "priority": row[4].strip(),
                "video": number(row[8]),
                "menu": number(row[9]),
                "display": number(row[10]),
                "price": number(row[11]),
            }
        )
    return points


def number(value: str) -> int:
    try:
        return int(round(float((value or "0").replace(",", "."))))
    except ValueError:
        return 0


def load_cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def save_cache(cache: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CACHE_PATH)


def write_outputs(points: list[dict], cache: dict) -> None:
    resolved = []
    column = ["Координаты"]
    misses = []
    for point in points:
        hit = cache.get(point["address"]) or {}
        lat = hit.get("lat")
        lon = hit.get("lon")
        record = dict(point)
        if lat is not None and lon is not None and hit.get("score", 0) >= 35:
            record["lat"] = lat
            record["lon"] = lon
            record["precision"] = hit.get("precision") or "house"
            column.append(f"{lat:.6f}, {lon:.6f}")
        else:
            record["lat"] = None
            record["lon"] = None
            record["precision"] = ""
            column.append("")
            misses.append({"row": point["row"], "id": point["objectNumber"], "address": point["address"], "query": hit.get("query", "")})
        resolved.append(record)
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "points.json").write_text(json.dumps(resolved, ensure_ascii=False), encoding="utf-8")
    (DATA / "coordinates-column.csv").write_text("\n".join(column) + "\n", encoding="utf-8")
    (DATA / "geocode-misses.json").write_text(json.dumps(misses, ensure_ascii=False, indent=2), encoding="utf-8")
    housed = sum(1 for item in resolved if item["precision"] == "house")
    building = sum(1 for item in resolved if item["precision"] == "building")
    street = sum(1 for item in resolved if item["precision"] == "street")
    print(
        f"WROTE {len(resolved)} points | house {housed} | building {building} | street {street} | miss {len(misses)}"
    )


def run_full(workers: int) -> None:
    points = load_rows()
    addresses = list(dict.fromkeys(point["address"] for point in points if point["address"]))
    cache = load_cache()
    pending = [address for address in addresses if (cache.get(address) or {}).get("score", 0) < 35]
    print(f"ADDRESSES {len(addresses)} CACHED {len(addresses) - len(pending)} PENDING {len(pending)}", flush=True)
    yandex_limit = RateLimiter(0.08)
    nominatim_limit = RateLimiter(1.1)
    lock = threading.Lock()
    done = 0

    def task(address: str) -> None:
        nonlocal done
        result = geocode_address(address, yandex_limit, nominatim_limit)
        with lock:
            cache[address] = result
            done += 1
            if done % 25 == 0 or done == len(pending):
                save_cache(cache)
                ok = sum(1 for item in cache.values() if item.get("score", 0) >= 35)
                print(f"PROGRESS {done}/{len(pending)} resolved_total {ok}", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(task, address) for address in pending]
        for future in as_completed(futures):
            future.result()
    save_cache(cache)
    write_outputs(points, cache)


def run_test() -> None:
    sample = coords_from_uri(
        "ymapsbm1://geo?data=CgoxNjEyOTU0OTU5Ej7QoNC-0YHRgdC40Y8sINCc0L7RgdC60LLQsCwg0YPQu9C40YbQsCDQldGE0YDQtdC80L7QstCwLCAxMNC6MiIKDZNKFkIVjOZeQg,,"
    )
    print("SELFTEST", sample)
    if not sample or abs(sample[0] - 55.725143) > 0.01:
        raise SystemExit("coordinate decoder failed")
    rows = load_rows()
    wanted = {
        "10065",
        "11830",
        "13706",
        "12797",
        "50803",
        "300456",
        "370093",
        "147064",
    }
    picked = [row for row in rows if row["objectNumber"] in wanted]
    limiter_y = RateLimiter(0.35)
    limiter_n = RateLimiter(1.1)
    for row in picked:
        parsed = parse_address(row["address"])
        result = geocode_address(row["address"], limiter_y, limiter_n)
        print(
            f"{row['objectNumber']} {row['name']} | {result.get('precision')} {result.get('score')} | "
            f"{result.get('lat')}, {result.get('lon')} | {result.get('label')}"
        )
        print("  Q", result.get("query"))
        print("  P", parsed["parent"], parsed["locality"], parsed["street"], parsed["house"], parsed["korpus"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.test:
        run_test()
    else:
        run_full(args.workers)


if __name__ == "__main__":
    main()
