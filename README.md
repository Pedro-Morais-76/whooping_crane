# Whooping Crane Migration

**One year on the flyway: an animated map of whooping crane sightings**

Created by: Pedro Morais, Ph.D.  
Affiliation: University of Texas Marine Science Institute  
Date: 24 December 2026

A 40-second vertical video (1080 × 1920, 30 frames per second) that follows the whooping crane, *Grus americana* (Linnaeus, 1758), through one calendar year: wintering on the Texas coast, flying north through the Great Plains to nest in Wood Buffalo National Park in northern Canada, and returning in the fall. It is built from eBird sightings obtained through GBIF and drawn entirely with Python.

The video is in [`output/whooping_crane_migration.mp4`](output/whooping_crane_migration.mp4). The main findings from the dataset, and the limits of what the video shows, are in [`FINDINGS.md`](FINDINGS.md).

## What the video shows

| Element | Meaning |
|---|---|
| **Gold dots** | Real data. Each eBird sighting from 2010 to 2025 glows for about a week around its date, with all years pooled into one calendar year. |
| **Blue trails** | Inferred movement, **not tracked birds**. Their timing comes from a straight-line fit of sighting date against latitude, and their route follows the centreline of migration-season sightings. |
| **Clock** | Shows the date. It runs slowly during the two migrations and quickly while the birds are settled, so the migrations fill most of the video. |
| **Season and caption** | The season by calendar month, and what the cranes are doing at that time of year. |

Two points are easy to misread and are explained in `FINDINGS.md`:

- The blue glow at the nesting grounds in summer is not data. eBird has very few records there, so the summer end of the trails is placed from the known breeding areas.
- Because the clock speed varies, the speed of the trails on screen does not show how fast the birds travel.

## Main findings

- The only natural, self-sustaining wild flock winters in and around Aransas National Wildlife Refuge, Texas, and nests in Wood Buffalo National Park, about 2,500 miles (4,000 km) away.
- Sightings in Wisconsin, Alabama, Florida, Louisiana and neighbouring states come from reintroduced flocks, not from a second natural wintering area.
- On the central flyway, sightings move north from mid-March to mid-May and south from late September to late November, at roughly 2 days per degree of latitude in both directions.

See [`FINDINGS.md`](FINDINGS.md) for the tables, the method and the caveats.

## Repository contents

```
README.md                         this file
FINDINGS.md                       main findings, how to read the video, limits of the data
LICENSE                           MIT License for the code
scripts/
    01_download.py                downloads the sightings and the map layers
    02_crane_silhouette.py        traces the crane silhouette from a photograph
    03_render.py                  draws every frame and encodes the video
data/
    cranes.csv                    32,628 sightings (year, month, day, lat, lon, count, state, gbif_key)
    ne_50m_*.geojson              Natural Earth map layers (land, lakes, borders, state lines, rivers)
    SR_50M.zip                    Natural Earth shaded relief (see the note below)
    photo/p2.jpg                  source photograph for the silhouette
output/
    whooping_crane_migration.mp4  the video
    crane_silhouette.png          the silhouette shown next to the title
    basemap.png                   the background map, saved so later runs are faster
```

The scripts are numbered in the order they are run. Each one starts with a description of what it does, how to run it, and what it needs and produces, and is commented step by step.

**Note on the shaded relief.** The relief image itself, `data/SR_50M.tif` (about 58 MB), is not in this repository because it is too large. Nothing needs to be done about it: `03_render.py` unpacks it from `data/SR_50M.zip` the first time it draws the map.

## Requirements

- Python 3 (developed with Python 3.13 on Windows 11)
- Python packages: `numpy`, `scipy`, `Pillow`, `imageio-ffmpeg`
- An internet connection for `01_download.py`
- The Segoe UI fonts that come with Windows. `03_render.py` loads them from `C:/Windows/Fonts/`; on another system, change the `FONTS` folder and the font file names near the top of the script.

```
pip install numpy scipy Pillow imageio-ffmpeg
```

No separate installation of ffmpeg is needed: `imageio-ffmpeg` supplies it.

## How to reproduce the video

Run the three scripts in order from the project folder.

**1. Download the data**

```
python scripts/01_download.py data
```

Downloads the sightings from GBIF into `data/cranes.csv` and the Natural Earth layers into `data/`. Files that already exist are skipped, so the script can be re-run if it is interrupted. To refresh the sightings, delete `data/cranes.csv` first. GBIF limits how fast it can be queried, so the script waits and retries when a request is refused.

**2. Trace the crane silhouette**

```
python scripts/02_crane_silhouette.py data/photo output
```

Reads `data/photo/p2.jpg` and writes `output/crane_silhouette.png`. The photograph is not downloaded by `01_download.py`; it is the public-domain USDA image "Whooping Crane in flight in Texas" from Wikimedia Commons.

**3. Render the video**

```
python scripts/03_render.py data output
```

Writes `output/whooping_crane_migration.mp4` (1,200 frames, so the full render takes a while). To check the design without rendering the whole video, save still frames for chosen days of the year:

```
python scripts/03_render.py data output --test 20 108 200 300
```

This writes `output/test_020.png`, `output/test_108.png`, and so on. The background map is saved as `output/basemap.png` the first time it is drawn; delete that file to rebuild it after changing the map.

## Method in brief

1. **Sightings.** All georeferenced records of *Grus americana* in the eBird Observation Dataset are taken from the GBIF occurrence search (taxon key 2474941). The video uses the 28,534 records from 2010 to 2025.
2. **Map.** Natural Earth 1:50 million layers and shaded relief, drawn in an Albers equal-area conic projection (central meridian 97°W, standard parallels 30°N and 58°N).
3. **Gold layer.** Each sighting is shown within 7 days of its date, brightest on the day itself. Very busy places are toned down so they do not turn into white blobs.
4. **Blue trails.** For records on the central flyway (west of 94°W, between 30.5°N and 57°N), sighting date is fitted against latitude, separately for spring and fall. A smooth curve through the middle of those sightings gives the route. A set of moving points (420 for the central flyway, 60 for the eastern migratory flock) follows that route on that schedule, each with its own small shift in timing and position, and leaves a fading trail.
5. **Clock.** Days on which the trails move a lot get more frames than days on which they are still.

The fitted values (pace, dates, spread) are reported in `FINDINGS.md`.

## Limits

- eBird records are sightings by volunteer observers, not counts of the population. Brightness reflects where birdwatchers go as much as where cranes are.
- The blue trails are a model fitted to the sightings. They are not GPS tracks and do not represent individual birds.
- Breeding-season coverage is very thin (12 records from the Northwest Territories, none from Wisconsin).
- Individual records were not verified.

## Data sources and credits

- **Occurrence data:** EOD – eBird Observation Dataset, Cornell Lab of Ornithology, accessed through [GBIF.org](https://www.gbif.org) on 23 December 2026 (https://doi.org/10.15468/aomfnb). GBIF lists the dataset under the [Creative Commons Attribution 4.0 license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/), so `data/cranes.csv`, which is an extract of it, may be shared provided the dataset is credited. The extract used here is registered as a GBIF derived dataset: https://doi.org/10.15468/dd.6s8jmt. Full citations below. Every row of `data/cranes.csv` comes from this one dataset (GBIF dataset key `4fa7b334-ce0d-4e88-aaae-2e0c138d049e`), and the `gbif_key` column holds GBIF's identifier for each record, so any row can be traced back to its source. Use of the data is also subject to the [GBIF data user agreement](https://www.gbif.org/terms/data-user).
- **Basemap:** [Natural Earth](https://www.naturalearthdata.com), public domain.
- **Crane silhouette:** traced from a public-domain U.S. Department of Agriculture photograph, "Whooping Crane in flight in Texas" (Wikimedia Commons).
- **Inspiration:** the style of the video was inspired by the animal migration videos produced by [GeoPanda](https://www.facebook.com/geopandamaps), in particular "Blue Whales: California to the Costa Rica Dome".

## How to cite

Morais, P. (2026). *Whooping Crane Migration: one year on the flyway* [video and code]. University of Texas Marine Science Institute.

The exact set of records used here (`data/cranes.csv`) is registered with GBIF as a derived dataset, and should be cited when using the data or the video:

> GBIF.org derived dataset, registered 24 December 2026. https://doi.org/10.15468/dd.6s8jmt

Please also cite the source dataset, as given by GBIF:

> Imani J, Audette C, Auer T, Barker S, Barry J, Charnoky M, Crowley C, Curtis J, Davies I, Davis C, Diaz R, Feinberg S, Fink D, Ganger J, Garrett J, Hanks C, Hayes M, Hochachka W, Iliff M, Jordan A, Ligocki S, Long T, Morris W, Morrow S, Oldham L, Padilla Obregon F, Robinson O, Rodewald A, Schloss M, Sims B, Smith A, Smith J, Smith M, Stillman A, Stokowski M, Strimas-Mackey M, Sullivan B, Tedeschi A, Weber D, Wolf H, Wood C (2026). EOD – eBird Observation Dataset. Cornell Lab of Ornithology. Sampling event dataset https://doi.org/10.15468/aomfnb accessed via GBIF.org on 2026-12-23.

## License

Copyright (c) 2026 Pedro Morais.

- **Code** (the scripts in `scripts/`): [MIT License](LICENSE). You may use, change and share the code, provided the copyright and license notice are kept.
- **Video, silhouette and text** (`output/whooping_crane_migration.mp4`, `output/crane_silhouette.png`, `README.md`, `FINDINGS.md`): [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). You may share and adapt them, provided you give credit.

These licenses cover only the author's own work. The eBird sightings, the Natural Earth map layers and the source photograph remain under the terms of their own providers, listed under "Data sources and credits".
