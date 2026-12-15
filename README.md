# Exposome Maps

Interactive map and catalogue of exposome datasets. It contains:

- **UU datasets** (ExposomeNL, EXPANSE…), made available by Utrecht University (IRAS) and obtained through
  the data request form. They are shown with a yellow **UU · On request** badge. About half are on the map,
  served by GeoServer at `exposome.uu.nl`.
- **External datasets**, published by other organisations and ingested from their metadata. They are shown
  with a teal **External · \<provider\>** badge and link to the provider.

This repository is the static website.

## What's new

- 9/6/2026: Food environment datasets added to the catalogue
- 25/5/2026: Monthly minimum and maximum temperature datasets added to the catalogue
- 23/4/2026: Exposome Maps 1.0 is ready!

## Project structure

```
index.html              App shell: Map, Catalogue and Data platforms views
info-page.html          Content of the "About" dialog
metadata.json           SOURCE for UU datasets and surfaces (edit this)
sources/                SOURCES for external datasets, one JSON file per source (see sources/README.md)
data/
  catalogue.json        GENERATED from metadata.json + sources/ — read by the website
  platforms.json        List of external data platforms (edit directly)
catalogue_pages/        GENERATED dataset pages (+ images/thumbnails/)
content/
  dataset_titles.json   Display titles for dataset pages (optional per dataset)
  methodology/          Methodology text: <catalogue_page>.html or theme-<theme>.html
templates/dataset.html.j2   Template for the dataset pages
scripts/
  build.py              Validate all sources, write data/catalogue.json and catalogue_pages/
  validate_metadata.py  Report errors and gaps in metadata.json and sources/
  add_dataset.py        Add a UU or external dataset by answering a few questions
docs/                   Public documents, published on GitHub Pages (Settings → Pages → /docs):
                        policy, request form, file naming convention, metadata XMLs, inventory
  Exposome_maps_inventory/inventory.json   GENERATED from metadata.json — table of the UU datasets
css/                    tokens.css (colours, spacing…), base.css, app.css, dataset.css
js/                     ES modules — main.js is the entry point; config.js holds endpoints
```

No bundler or Node is needed: the JavaScript runs as native ES modules, and Leaflet/flatpickr
are loaded from pinned CDN versions with integrity hashes.

## Run locally

```bash
python -m http.server 8000
# open http://localhost:8000
```

(ES modules and `fetch` don't work from `file://`, so use a local server.)

To test against a local GeoServer, change `GEOSERVER_URL` in [js/config.js](js/config.js).

## Adding a dataset (quick start)

```bash
pip install -r requirements.txt          # once
python scripts/add_dataset.py uu --like 14   # UU dataset, starting from a copy of surface 14
python scripts/add_dataset.py uu             # UU dataset from scratch
python scripts/add_dataset.py external       # external dataset (into a file in sources/)
python scripts/build.py                      # regenerate data/catalogue.json and catalogue_pages/
```

`add_dataset.py` asks a few questions, offering the existing categories, themes, regions and catalogue
pages to choose from. It assigns the next Surface ID, writes a complete entry in the right place and
checks it. Then it tells you what is still missing, such as a thumbnail. Check the result with
`python -m http.server`, then commit the changed source file together with the generated files.
The sections below describe the formats in detail, for editing by hand.

## Adding external datasets

Put a JSON file per metadata source in `sources/`, in the format documented in
[sources/README.md](sources/README.md) and defined by `sources/source.schema.json`, then run the build.
Converters that turn other metadata (DCAT, ISO 19139, DataCite…) into this format belong outside this
repository or in `scripts/`; the build only reads the resulting files.

## Adding or changing a UU dataset

1. Run `python scripts/add_dataset.py uu` or edit `metadata.json` directly (one entry per surface; surfaces
   with the same `catalogue_page` form one dataset).
2. Optional: add a display title to `content/dataset_titles.json` and methodology text to
   `content/methodology/<catalogue_page>.html` (or a shared `theme-<theme>.html`).
3. Add a thumbnail to `catalogue_pages/images/thumbnails/<thumbnail>.png`.
4. Build:

   ```bash
   pip install -r requirements.txt   # once
   python scripts/build.py
   ```

   The build stops on metadata errors. `python scripts/validate_metadata.py` lists all warnings
   (missing thumbnails, methodology, summaries, XML links, malformed date lists).
5. Commit `metadata.json` together with the regenerated `data/catalogue.json`, `catalogue_pages/`
   and `docs/Exposome_maps_inventory/inventory.json`.
   CI fails if the generated files are out of date.

### Fields that drive the map

| Field | Meaning |
| --- | --- |
| `show_on_map` | `true` to list the surface as a map layer |
| `geoserver_layer` | Layer name in the `EXPANSE_map` workspace (must be unique) |
| `geoserver_style` | Layer style; the legend is always requested as `<geoserver_style>_legend` |
| `Temporal resolution` | `Annual`, `Monthly` or `Daily` — sets the date control and WMS `TIME` format |
| `chooseable_in_map` | Comma-separated dates shown on the map (`d-m-YYYY`, or `YYYY` for annual). Empty = all of `available`, or the full `start_time`–`end_time` range |
| `No-data value` | Value treated as "no data" in the click popup |

`Local path to XML file` and other internal fields are not copied to `data/catalogue.json`.
Note that `metadata.json` itself is still public if the whole repository is deployed.

The basemap follows the site theme: Esri Light Gray in light mode, Esri Dark Gray in dark mode,
with Esri's place-name labels drawn on top of the data layer. `default_basemap` is no longer used.

## Shareable links

The address bar always reflects the current map, e.g.
`index.html#view=map&layer=NO2B25_AAV&time=2023&z=7&ll=52.1,5.3`.
Catalogue cards and dataset pages link into the map the same way.
