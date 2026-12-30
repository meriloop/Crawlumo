"""Read local snapshots without making HTTP requests."""

import json
from pathlib import Path

from .inputs_json import reject, unique
from .scan import origin


def read(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=reject,
    )


def catalog_file(path):
    return catalog_data(read(path))


def catalog_data(data):
    if not isinstance(data, dict):
        raise ValueError()
    for key, record in data.items():
        origin(key)
        if not isinstance(record, dict):
            raise ValueError()
        for k, value in record.items():
            if k in ("personalized", "sale", "discount"):
                if not isinstance(value, bool):
                    raise ValueError()
            elif (
                k
                not in (
                    "sku",
                    "price",
                    "currency",
                    "stock",
                    "version",
                    "locale",
                    "tax",
                    "unit",
                    "market",
                    "validFrom",
                    "validThrough",
                    "priceValidUntil",
                )
                or not isinstance(value, str)
                or len(value) > 128
            ):
                raise ValueError()
    return data


def archive_file(path):
    return archive_data(read(path))


def archive_data(data):
    if not isinstance(data, dict) or not data:
        raise ValueError()
    for u, r in data.items():
        if not isinstance(u, str):
            raise ValueError("snapshot URL")
        origin(u)
        if (
            not isinstance(r, dict)
            or type(r.get("status")) is not int
            or not 100 <= r["status"] <= 599
            or not isinstance(r.get("headers", {}), dict)
            or not isinstance(r.get("text", ""), str)
        ):
            raise ValueError()
        if not all(
            isinstance(k, str) and isinstance(v, str)
            for k, v in r.get("headers", {}).items()
        ):
            raise ValueError()

    def get(url):
        if url not in data:
            raise OSError("not captured")
        r = data[url]
        return dict(
            status=r["status"],
            text=r.get("text", ""),
            headers={
                k.lower(): v
                for k, v in r.get("headers", {}).items()
                if k.lower()
                in (
                    "content-type",
                    "content-language",
                    "x-robots-tag",
                    "last-modified",
                    "location",
                )
            },
        )

    return get
