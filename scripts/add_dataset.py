"""Add a dataset to the catalogue by answering a few questions.

Usage:
  python scripts/add_dataset.py uu [--like <Surface ID>]
  python scripts/add_dataset.py external [--source <source id>]

uu        Adds a UU surface to metadata.json. It picks the next Surface ID, puts the entry in the right
          Category > Theme group and fills in every field. With --like, an existing surface is the
          starting point (handy for another buffer size, year or pollutant of an existing product).
          Surfaces with the same catalogue_page form one dataset on the website.
external  Adds a dataset to a file in sources/ (an existing one, or a new one that it creates).

At each question, press Enter to keep the default shown in [brackets], type a number to pick from
the list, or type a new value. Afterwards, run python scripts/build.py.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from datetime import date

from catalogue_lib import (
    METADATA_FILE, ROOT, SOURCES_DIR, TEMPORAL_RESOLUTIONS, THUMBNAIL_DIR, clean, load_raw,
    Report, load_sources, parse_date, slug, validate, validate_sources,
)

# Key order of every surface in metadata.json.
FIELD_ORDER = [
    "Surface ID", "Project", "Title", "Category", "Theme", "Summary", "Spatial_representation_type",
    "File type", "start_time", "end_time", "Time period", "Temporal resolution", "Frequency",
    "Spatial resolution", "Extent", "Owner", "Unit", "CRS", "No-data value", "available",
    "chooseable_in_map", "Comments", "Metadata last updated", "Dataset last revised",
    "MD_TopicCategoryCode", "Lineage_statement", "File identifier", "catalogue_page", "thumbnail",
    "geoserver_layer", "geoserver_style", "default_basemap", "Spatial resolution as integer",
    "Spatial resolution unit", "show_on_map", "Source project", "References", "file_name",
    "Local path to XML file", "Hosted XML file",
]
# Defaults for a surface that is not based on an existing one (everything else is "").
NEW_SURFACE_DEFAULTS = {
    "Summary": "No summary",
    "Spatial_representation_type": "grid",
    "File type": "TIF",
    "MD_TopicCategoryCode": "environment",
    "show_on_map": False,
}
# Fields that identify one particular surface, so they are not copied by --like.
NOT_COPIED = ["geoserver_layer", "File identifier", "file_name", "Local path to XML file", "Hosted XML file"]
TIME_ORDER = ["Annual", "Monthly", "Daily"]


class Abort(Exception):
    pass


# --------------------------------------------------------------------------- #
# Prompting
# --------------------------------------------------------------------------- #

def ask(label: str, default="", choices=None, required=False, check=None, hint="") -> str:
    """Ask for a value. With choices, a number picks from the list; any other text is taken as-is.

    check(value) returns an error message, or None when the value is fine.
    """
    choices = list(choices or [])
    if choices:
        print(f"\n{label}:")
        for i, choice in enumerate(choices, 1):
            print(f"  {i:>2}. {choice}")
    while True:
        prompt = label if not choices else "  Choice (number or new value)"
        if hint:
            prompt += f" ({hint})"
        if default != "":
            prompt += f" [{default}]"
        try:
            answer = input(f"{prompt}: ").strip()
        except EOFError:
            raise Abort("no more input") from None
        if answer == "":
            answer = str(default)
        elif choices and answer.isdigit() and 1 <= int(answer) <= len(choices):
            answer = choices[int(answer) - 1]
        if answer == "-":  # explicit "leave empty"
            answer = ""
        if required and not answer:
            print("  A value is required.")
            continue
        error = check(answer) if (check and answer) else None
        if error:
            print(f"  {error}")
            continue
        return answer


def ask_yes(label: str, default: bool) -> bool:
    answer = ask(label, "y" if default else "n", hint="y/n").lower()
    return answer.startswith("y")


def check_date(value: str) -> str | None:
    return None if parse_date(value) else "Expected d-m-YYYY, e.g. 1-1-2010 or 31-12-2020."


def check_date_list(value: str) -> str | None:
    bad = [part for part in value.split(",") if part.strip() and not parse_date(part)]
    return f"Cannot read {', '.join(p.strip() for p in bad)} (use d-m-YYYY or YYYY, separated by ', ')." if bad else None


def check_https(value: str) -> str | None:
    return None if re.fullmatch(r"https://\S+", value) else "Must be an https:// link."


def check_slug(value: str) -> str | None:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value) and len(value) <= 100:
        return None
    return "Use letters, digits, '-', '_' and '.' only, starting with a letter or digit."


def ordered(values, order=()) -> list[str]:
    """Unique non-empty values, those in `order` first, the rest alphabetically."""
    values = {clean(v) for v in values if clean(v)}
    first = [v for v in order if v in values]
    return first + sorted(values - set(first), key=str.lower)


def write_json(path, data, indent: int) -> None:
    text = json.dumps(data, indent=indent, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def print_report(report, prefix: str) -> bool:
    """Print errors and warnings that start with prefix. Returns True when there are errors."""
    errors = [e for e in report.errors if e.startswith(prefix)]
    warnings = [w for w in report.warnings if w.startswith(prefix)]
    for line in warnings:
        print(f"warning  {line}")
    for line in errors:
        print(f"ERROR    {line}")
    if not errors and not warnings:
        print("No problems found.")
    return bool(errors)


# --------------------------------------------------------------------------- #
# UU surfaces (metadata.json)
# --------------------------------------------------------------------------- #

def page_from_title(title: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9.]+", "_", title)).strip("_")


def add_uu(like: int | None) -> int:
    data = json.loads(METADATA_FILE.read_text(encoding="utf-8"))
    raw = load_raw()
    by_id = {item["Surface ID"]: item for item in raw}
    new_id = max((sid for sid in by_id if isinstance(sid, int)), default=0) + 1

    if like is not None:
        if like not in by_id:
            print(f"There is no surface with Surface ID {like}.")
            return 1
        base = {k: v for k, v in by_id[like].items() if not k.startswith("_")}
        for key in NOT_COPIED:
            base[key] = ""
        print(f"New surface {new_id}, starting from surface {like} ({base['Title']}).")
    else:
        base = {**dict.fromkeys(FIELD_ORDER, ""), **NEW_SURFACE_DEFAULTS}
        print(f"New surface {new_id}.")
    print("Press Enter to keep a [default], type a number to pick from a list, or '-' to leave a field empty.")

    s = copy.deepcopy(base)
    s["Title"] = ask("Title (e.g. 'Annual NO2 100m')", s["Title"], required=True)

    s["Category"] = ask("Category", s["Category"], ordered(data.keys()), required=True)
    themes = data.get(s["Category"], {})
    s["Theme"] = ask("Theme", s["Theme"] if s["Theme"] in themes or not themes else "",
                     ordered(themes.keys()), required=True)
    s["Project"] = ask("Region (Project)", s["Project"],
                       ordered((i.get("Project") for i in raw), ["Netherlands", "Europe", "Global"]),
                       required=True)

    pages = ordered(i.get("catalogue_page") for i in raw if clean(i.get("Theme")) == s["Theme"])
    print("\nSurfaces with the same catalogue page are shown together as one dataset. "
          "Pick an existing page to add this surface to it, or type a new page name.")
    s["catalogue_page"] = ask("Catalogue page", s["catalogue_page"] or page_from_title(s["Title"]), pages,
                              required=True, check=check_slug)

    s["Temporal resolution"] = ask("Temporal resolution", s["Temporal resolution"],
                                   ordered(TEMPORAL_RESOLUTIONS, TIME_ORDER), required=True,
                                   check=lambda v: None if v in TEMPORAL_RESOLUTIONS
                                   else f"Must be one of {', '.join(TIME_ORDER)}.")
    s["start_time"] = ask("First date (start_time)", s["start_time"], check=check_date, hint="d-m-YYYY")
    s["end_time"] = ask("Last date (end_time)", s["end_time"], check=check_date, hint="d-m-YYYY")
    start, end = parse_date(s["start_time"]), parse_date(s["end_time"])
    if start and end:
        s["Time period"] = f"{start.year} - {end.year}" if start.year != end.year else str(start.year)
    s["Time period"] = ask("Time period (as shown to users)", s["Time period"])
    s["available"] = ask("Available years/dates, if not every step between start and end",
                         s["available"], check=check_date_list, hint="e.g. 2000, 2005, 2010")
    s["Frequency"] = ask("Frequency (e.g. 'Every year')", s["Frequency"])

    s["Spatial resolution"] = ask("Spatial resolution (e.g. 100x100m)", s["Spatial resolution"])
    match = re.match(r"\s*(\d+)\s*x\s*\d+\s*([a-zA-Z]+)", s["Spatial resolution"])
    if match:
        s["Spatial resolution as integer"], s["Spatial resolution unit"] = match.groups()
    s["Unit"] = ask("Unit (e.g. 'microgram per cubed meter', 'index')", s["Unit"],
                    ordered(i.get("Unit") for i in raw if clean(i.get("Theme")) == s["Theme"]))
    s["Extent"] = ask("Extent (e.g. 'Full EU', 'Netherlands')", s["Extent"])
    s["Owner"] = ask("Owner", s["Owner"])
    s["Source project"] = ask("Source project", s["Source project"],
                              ordered(i.get("Source project") for i in raw))
    s["Summary"] = ask("Summary (one or two sentences)", s["Summary"])

    layers = {clean(i.get("geoserver_layer")) for i in raw if i.get("show_on_map") is True}
    s["show_on_map"] = ask_yes("Show on the map?", s["show_on_map"] is True)
    if s["show_on_map"]:
        print("\nThe layer must exist in the EXPANSE_map workspace on GeoServer.")
        s["geoserver_layer"] = ask("GeoServer layer name", s["geoserver_layer"], required=True,
                                   check=lambda v: "That layer is already used." if v in layers else None)
        s["geoserver_style"] = ask("GeoServer style (its legend must be '<style>_legend')", s["geoserver_style"],
                                   ordered(i.get("geoserver_style") for i in raw
                                           if clean(i.get("Theme")) == s["Theme"]), required=True)
        s["chooseable_in_map"] = ask("Dates selectable on the map (empty = all available)",
                                     s["chooseable_in_map"], check=check_date_list)
        s["No-data value"] = ask("No-data value (ignored in the click popup)", s["No-data value"])

    same_page = [i for i in raw if clean(i.get("catalogue_page")) == s["catalogue_page"]]
    default_thumb = s["thumbnail"] or (same_page[0].get("thumbnail") if same_page else "") or s["catalogue_page"].lower()
    s["thumbnail"] = ask(f"Thumbnail name (file {THUMBNAIL_DIR.relative_to(ROOT).as_posix()}/<name>.png)",
                         default_thumb)

    s["Surface ID"] = new_id
    s["Metadata last updated"] = f"{date.today().day}-{date.today().month}-{date.today().year}"
    surface = {key: s.get(key, "") for key in FIELD_ORDER}
    surface.update({k: v for k, v in s.items() if k not in surface and not k.startswith("_")})

    print("\n" + json.dumps(surface, indent=4, ensure_ascii=False))
    if not ask_yes(f"Add this to {METADATA_FILE.name} under {s['Category']} > {s['Theme']}?", True):
        print("Nothing written.")
        return 1

    data.setdefault(s["Category"], {}).setdefault(s["Theme"], []).append(surface)
    write_json(METADATA_FILE, data, indent=4)
    print(f"\nAdded surface {new_id} to {METADATA_FILE.name}. Checking it:")
    has_errors = print_report(validate(load_raw()), f"Surface {new_id} ")

    page = s["catalogue_page"]
    print("\nNext steps:")
    if not (THUMBNAIL_DIR / f"{s['thumbnail']}.png").exists():
        print(f"  - Add a thumbnail: {THUMBNAIL_DIR.relative_to(ROOT).as_posix()}/{s['thumbnail']}.png")
    if not same_page:
        print(f"  - Optional: a display title in content/dataset_titles.json (\"{page}\": \"…\")")
        print(f"  - Optional: methodology text in content/methodology/{page}.html")
    print("  - Run python scripts/build.py, check the site (python -m http.server), and commit")
    print("    metadata.json together with data/catalogue.json and catalogue_pages/.")
    return 1 if has_errors else 0


# --------------------------------------------------------------------------- #
# External datasets (sources/*.json)
# --------------------------------------------------------------------------- #

def add_external(source_id: str | None) -> int:
    raw = load_raw()
    sources = [s for s in load_sources() if s["data"]]
    by_id = {s["data"]["source"]["id"]: s for s in sources}
    externals = [d for s in sources for d in s["data"].get("datasets", [])]

    if source_id is None:
        source_id = ask("Source file (sources/<id>.json)", "", list(by_id), required=True, check=check_slug)
    if source_id in by_id:
        path, data = by_id[source_id]["path"], by_id[source_id]["data"]
    else:
        path = SOURCES_DIR / f"{source_id}.json"
        if path.exists():
            print(f"{path.relative_to(ROOT)} exists but could not be read; fix it first "
                  "(python scripts/validate_metadata.py).")
            return 1
        print(f"\nNew source file sources/{source_id}.json.")
        data = {
            "$schema": "./source.schema.json",
            "source": {
                "id": source_id,
                "name": ask("Source name (shown as 'Metadata source')", required=True),
                "description": ask("Source description"),
            },
            "datasets": [],
        }
        data["source"] = {k: v for k, v in data["source"].items() if v}
    data["source"]["updated"] = date.today().isoformat()

    taken = {clean(i.get("catalogue_page")).lower() for i in raw} | {d["id"].lower() for d in externals}
    entry = {}
    entry["title"] = ask("Title", required=True)
    entry["id"] = ask("Dataset id (becomes the page name)", slug(entry["title"]), required=True,
                      check=lambda v: check_slug(v) or ("That id is already used." if v.lower() in taken else None))
    entry["summary"] = ask("Summary (one or two sentences)")
    entry["category"] = ask("Category", "", ordered([*(i.get("Category") for i in raw),
                                                     *(d["category"] for d in externals)]), required=True)
    entry["theme"] = ask("Theme", "", ordered([*(i.get("Theme") for i in raw if clean(i.get("Category")) == entry["category"]),
                                               *(d["theme"] for d in externals if d["category"] == entry["category"])]),
                         required=True)
    entry["region"] = ask("Region", "", ordered([*(i.get("Project") for i in raw), *(d["region"] for d in externals)],
                                                ["Netherlands", "Europe", "Global"]), required=True)
    entry["extent"] = ask("Extent", entry["region"])
    entry["provider"] = ask("Provider (organisation that publishes the data)", "",
                            ordered(d["provider"] for d in externals), required=True)
    entry["access_url"] = ask("Access URL (where users get the data)", required=True, check=check_https)
    entry["license"] = ask("Licence (e.g. CC BY 4.0)")
    entry["temporal_resolution"] = ask("Temporal resolution (e.g. Annual)")
    entry["period"] = ask("Period (e.g. 2000 - 2020)")
    entry["spatial_resolution"] = ask("Spatial resolution (e.g. 100x100m)")
    entry["unit"] = ask("Unit")
    entry["metadata_url"] = ask("Link to the original metadata record", check=check_https)
    entry = {k: v for k, v in {"id": entry["id"], **entry}.items() if v}

    print("\n" + json.dumps(entry, indent=2, ensure_ascii=False))
    if not ask_yes(f"Add this to sources/{path.name}?", True):
        print("Nothing written.")
        return 1

    data["datasets"].append(entry)
    write_json(path, data, indent=2)
    print(f"\nAdded '{entry['id']}' to sources/{path.name}. Checking it:")
    report = Report()
    validate_sources(load_sources(), raw, report)
    has_errors = print_report(report, f"sources/{path.name}")

    print("\nNext steps:")
    print("  - Optional: a thumbnail (\"thumbnail\" field) or a map layer (\"map\" field); see sources/README.md")
    print(f"  - Run python scripts/build.py, check the site, and commit sources/{path.name}")
    print("    together with data/catalogue.json and catalogue_pages/.")
    return 1 if has_errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kind", required=True)
    uu = sub.add_parser("uu", help="add a UU surface to metadata.json")
    uu.add_argument("--like", type=int, metavar="SURFACE_ID", help="start from a copy of this surface")
    ext = sub.add_parser("external", help="add an external dataset to a file in sources/")
    ext.add_argument("--source", metavar="ID", help="source file id (sources/<id>.json)")
    args = parser.parse_args()
    try:
        return add_uu(args.like) if args.kind == "uu" else add_external(args.source)
    except (Abort, KeyboardInterrupt) as exc:
        print(f"\nStopped ({exc or 'interrupted'}); nothing written.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
