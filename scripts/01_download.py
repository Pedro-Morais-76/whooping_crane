"""
================================================================================
 WHOOPING CRANE MIGRATION
 One year on the flyway: an animated map of whooping crane sightings

 Script      : 01_download.py  -  fetches the sightings and the map layers
 Created by  : Pedro Morais, Ph.D.
 Affiliation : University of Texas Marine Science Institute
 Date        : 24 December 2026
================================================================================

WHAT THIS SCRIPT DOES
    It downloads everything the video is built from and saves it in one folder:

    1. Whooping crane sightings. Every record of Grus americana in the eBird
       Observation Dataset that has map coordinates, taken from GBIF (the Global
       Biodiversity Information Facility, gbif.org). Saved as cranes.csv with one
       row per sighting: year, month, day, lat, lon, count, state, gbif_key.

    2. Map layers from Natural Earth (naturalearthdata.com, public domain):
       land, lakes, country borders, state/province lines, rivers, and a shaded
       relief image of the terrain.

HOW TO RUN IT
    python 01_download.py <data_dir>

    Files that already exist are not downloaded again, so the script can safely
    be re-run if it was interrupted. Delete cranes.csv to refresh the sightings.

WHAT IT NEEDS
    An internet connection. Only Python's built-in modules are used.
"""
import csv
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# ------------------------------------------------------------------------------
# Settings
# ------------------------------------------------------------------------------
DATA = sys.argv[1]                 # folder to save into, given on the command line
os.makedirs(DATA, exist_ok=True)

# Name this program gives when it asks a website for a file.
UA = {"User-Agent": "crane-migration-map/1.0"}

TAXON = 2474941                                   # GBIF's number for the species Grus americana
EBIRD = "4fa7b334-ce0d-4e88-aaae-2e0c138d049e"    # GBIF's identifier for the eBird Observation Dataset

# Web address of the GBIF search: this species, this dataset, only records with
# coordinates, 300 records per page (the most GBIF returns at once).
BASE = (
    "https://api.gbif.org/v1/occurrence/search?taxonKey=%d&datasetKey=%s"
    "&hasCoordinate=true&limit=300" % (TAXON, EBIRD)
)


def get(url, tries=8):
    """Download one web address and return its contents.

    If the request fails (for example because GBIF says "too many requests"),
    wait and try again, waiting longer each time: 5 s, 10 s, 15 s ... Gives up
    after `tries` attempts and reports the last error.
    """
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


# ------------------------------------------------------------------------------
# Part 1: sightings from GBIF
# ------------------------------------------------------------------------------
def page(year_offset):
    """Download one page of up to 300 records for one year.

    year_offset is a pair (year, offset): offset 0 is the first page of that
    year, offset 300 the second, and so on.
    """
    year, offset = year_offset
    d = json.loads(get(BASE + "&year=%d&offset=%d" % (year, offset)))
    return d["results"]


def occurrences():
    """Download all sightings and write them to cranes.csv."""
    out = os.path.join(DATA, "cranes.csv")
    if os.path.exists(out):
        print("cranes.csv exists, skipping")
        return

    # First ask GBIF only how many records there are in each year (a "facet" count,
    # with limit=0 so no records are sent). The search is split by year because
    # GBIF does not let a single search page through more than 100,000 records,
    # and smaller pieces are easier to retry.
    facets = json.loads(get(BASE.replace("limit=300", "limit=0") + "&facet=year&facetLimit=200"))

    # Build the list of pages to fetch: for each year, one page per 300 records.
    jobs = []
    for c in facets["facets"][0]["counts"]:
        jobs += [(int(c["name"]), o) for o in range(0, c["count"], 300)]
    print("pages:", len(jobs))

    # Fetch the pages, two at a time (more than that and GBIF starts refusing
    # requests), and keep only the fields the video needs.
    rows = []
    with ThreadPoolExecutor(2) as ex:
        for res in ex.map(page, jobs):
            for r in res:
                rows.append([
                    r.get("year"), r.get("month"), r.get("day"),
                    r.get("decimalLatitude"), r.get("decimalLongitude"),
                    r.get("individualCount") or 1,      # cranes counted; 1 if the observer gave no number
                    r.get("stateProvince") or "",
                    r.get("gbifID") or r.get("key"),    # GBIF's record number, to trace a row back to its source
                ])

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "month", "day", "lat", "lon", "count", "state", "gbif_key"])
        w.writerows(rows)
    print("records:", len(rows))


# ------------------------------------------------------------------------------
# Part 2: map layers from Natural Earth
# ------------------------------------------------------------------------------
# "50m" is Natural Earth's medium level of detail (1:50 million), which suits a
# map of a whole continent.
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
LAYERS = [
    "ne_50m_land",                              # land areas
    "ne_50m_lakes",                             # large lakes
    "ne_50m_admin_0_boundary_lines_land",       # country borders
    "ne_50m_admin_1_states_provinces_lines",    # state and province lines
    "ne_50m_rivers_lake_centerlines",           # major rivers
]


def basemap():
    """Download the map layers and the shaded relief image, unless already present."""
    for name in LAYERS:
        p = os.path.join(DATA, name + ".geojson")
        if not os.path.exists(p):
            open(p, "wb").write(get(NE + name + ".geojson"))
        print(name, os.path.getsize(p))

    # Shaded relief: a grey image of the world's terrain, delivered as a zip file.
    # 03_render.py unpacks it the first time it draws the map.
    p = os.path.join(DATA, "SR_50M.zip")
    if not os.path.exists(p):
        try:
            open(p, "wb").write(get("https://naciscdn.org/naturalearth/50m/raster/SR_50M.zip"))
        except Exception as e:
            print("relief download failed:", e)
    if os.path.exists(p):
        print("SR_50M.zip", os.path.getsize(p))


# ------------------------------------------------------------------------------
# Run both parts
# ------------------------------------------------------------------------------
basemap()
occurrences()
