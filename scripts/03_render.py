"""
================================================================================
 WHOOPING CRANE MIGRATION
 One year on the flyway: an animated map of whooping crane sightings

 Script      : 03_render.py  -  draws every frame and encodes the video
 Created by  : Pedro Morais, Ph.D.
 Affiliation : University of Texas Marine Science Institute
 Date        : 24 December 2026
================================================================================

WHAT THIS SCRIPT DOES
    It turns the sightings downloaded by 01_download.py into a 40-second vertical
    video (1080 x 1920) that runs through one calendar year, January to December.

WHAT YOU SEE IN THE VIDEO
    Gold dots    Real data. Each eBird sighting (2010-2025, all years pooled into one
                 calendar year) glows for about a week around its date.
    Blue trails  INFERRED, not tracked birds. Their timing comes from a straight-line
                 fit of sighting date against latitude along the central flyway, and
                 their route follows the centreline of migration-season sightings.
                 The summer ends (Wood Buffalo National Park, Necedah NWR) are the
                 known breeding areas, because eBird has almost no records there.
    Clock        The dial runs slowly while the trails are moving and quickly while
                 the birds are settled, so the two migrations fill most of the video.

HOW TO RUN IT
    python 03_render.py <data_dir> <out_dir>                  full video
    python 03_render.py <data_dir> <out_dir> --test 20 108    still frames only, for
                                                              the given days of the year

WHAT IT NEEDS
    <data_dir>/cranes.csv                     sightings (from 01_download.py)
    <data_dir>/ne_50m_*.geojson, SR_50M.zip   Natural Earth basemap (from 01_download.py)
    <out_dir>/crane_silhouette.png            crane silhouette (from 02_crane_silhouette.py)
    Python packages: numpy, scipy, Pillow, imageio-ffmpeg. Fonts: Segoe UI (Windows).

WHAT IT PRODUCES
    <out_dir>/whooping_crane_migration.mp4    the video
    <out_dir>/basemap.png                     the background map, saved so later runs
                                              are faster (delete it to rebuild the map)

HOW THE SCRIPT IS ORGANISED
    1. Settings                    5. Clock speed
    2. Map projection              6. Glowing layers for one frame
    3. Background map              7. Text, labels, crane, clock
    4. Sightings and trail model   8. Put a frame together, write the video
"""
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates

# ==============================================================================
# 1. SETTINGS
# ==============================================================================
DATA, OUT = sys.argv[1], sys.argv[2]   # folders given on the command line
os.makedirs(OUT, exist_ok=True)

W, H = 1080, 1920                      # frame size in pixels (vertical video)
FPS, SECONDS = 30, 40                  # frames per second, length of the video
NF = FPS * SECONDS                     # total number of frames (1,200)

# A fixed "seed" makes the random choices below (where each trail starts, how it
# wobbles) come out the same on every run, so the video is reproducible.
rng = np.random.default_rng(7)

FONTS = "C:/Windows/Fonts/"


def font(name, size):
    """Load one of the Windows fonts at a given pixel size."""
    return ImageFont.truetype(FONTS + name, size)


# ==============================================================================
# 2. MAP PROJECTION
# ------------------------------------------------------------------------------
# A projection turns longitude/latitude on the globe into x/y on a flat picture.
# This is the Albers equal-area conic projection, the usual choice for maps of
# North America: areas keep their true proportions and shapes look natural.
# ==============================================================================
LON0 = -97.0                           # central meridian: the map is upright along this longitude
LAT_S, LAT_N = 14.0, 67.5              # latitudes at the bottom and top edge of the frame
P1, P2, P0 = np.radians(30.0), np.radians(58.0), np.radians(44.0)  # standard parallels, origin latitude

# Constants of the Albers formulas (standard textbook definitions).
N_ = (np.sin(P1) + np.sin(P2)) / 2
C_ = np.cos(P1) ** 2 + 2 * N_ * np.sin(P1)
RHO0 = np.sqrt(C_ - 2 * N_ * np.sin(P0)) / N_


def albers(lon, lat):
    """Longitude/latitude (degrees) -> flat map coordinates (in Earth radii)."""
    rho = np.sqrt(C_ - 2 * N_ * np.sin(np.radians(lat))) / N_
    th = N_ * np.radians(np.asarray(lon) - LON0)
    return rho * np.sin(th), RHO0 - rho * np.cos(th)


# Scale: how many pixels one unit of map coordinate takes, so that LAT_S..LAT_N fills the frame height.
_ys, _yn = albers(LON0, LAT_S)[1], albers(LON0, LAT_N)[1]
SCALE = H / (_yn - _ys)

# Slide the frame east so that Wood Buffalo (far west) and Florida (far east) both fit inside it.
XOFF = (albers(-117.5, 60.0)[0] + albers(-78.0, 26.5)[0]) / 2


def proj(lon, lat):
    """Longitude/latitude -> pixel position in the frame (x to the right, y downward)."""
    x, y = albers(lon, lat)
    return W / 2 + (x - XOFF) * SCALE, H - (y - _ys) * SCALE


def unproj(px, py):
    """The reverse: pixel position -> longitude/latitude. Used to look up the relief image."""
    x = (px - W / 2) / SCALE + XOFF
    y = (H - py) / SCALE + _ys
    rho = np.sqrt(x ** 2 + (RHO0 - y) ** 2)
    th = np.arctan2(x, RHO0 - y)
    lat = np.degrees(np.arcsin(np.clip((C_ - (rho * N_) ** 2) / (2 * N_), -1, 1)))
    return LON0 + np.degrees(th) / N_, lat


# ==============================================================================
# 3. BACKGROUND MAP
# ------------------------------------------------------------------------------
# The dark map behind everything: shaded relief on land, dark ocean, a light
# coastline, and faint rivers, state lines and country borders. It never changes,
# so it is drawn once and saved as basemap.png.
# ==============================================================================
def geo(name):
    """Read one Natural Earth layer (a GeoJSON file) and return its list of features."""
    return json.load(open(os.path.join(DATA, name + ".geojson"), encoding="utf-8"))["features"]


def rings(feature):
    """Yield the coordinate lists of a feature, whatever its geometry type.

    A polygon is a list of rings (outline first, then any holes). Lines are wrapped
    in a one-item list so that both kinds can be handled the same way.
    """
    g = feature["geometry"]
    if g is None:
        return
    t, c = g["type"], g["coordinates"]
    if t == "Polygon":
        yield c
    elif t == "MultiPolygon":
        yield from c
    elif t == "LineString":
        yield [c]
    elif t == "MultiLineString":
        yield from ([l] for l in c)


def in_region(ring):
    """True if any point of the shape is in or near North America (others are skipped)."""
    a = np.asarray(ring)[:, :2]
    return ((a[:, 0] > -135) & (a[:, 0] < -60) & (a[:, 1] > 8) & (a[:, 1] < 75)).any()


def clip_region(a):
    """Limit longitudes to the western hemisphere so far-away points cannot wrap around the map."""
    a = np.asarray(a)[:, :2].copy()
    a[:, 0] = np.clip(a[:, 0], -178, -20)
    return a


def build_basemap():
    """Draw the background map, or load it if it was already drawn."""
    cache = os.path.join(OUT, "basemap.png")
    if os.path.exists(cache):
        return np.asarray(Image.open(cache).convert("RGB"), dtype=np.float32)

    SS = 2  # shapes are drawn at twice the size and then reduced, which smooths their edges

    # --- Shaded relief: a grey image of the world's terrain (Natural Earth "SR_50M").
    tif = os.path.join(DATA, "SR_50M.tif")
    if not os.path.exists(tif):
        zipfile.ZipFile(os.path.join(DATA, "SR_50M.zip")).extract("SR_50M.tif", DATA)
    Image.MAX_IMAGE_PIXELS = None  # the relief image is large; allow Pillow to open it
    rel = np.asarray(Image.open(tif).convert("L"), dtype=np.float32)
    # For every pixel of the frame, find its longitude/latitude and read the relief there.
    py, px = np.mgrid[0:H, 0:W].astype(np.float32)
    lon, lat = unproj(px + 0.5, py + 0.5)
    k = rel.shape[1] / 360.0  # relief pixels per degree
    r = map_coordinates(rel, [(90 - lat) * k, (lon + 180) * k], order=1, mode="nearest") / 255.0
    r = gaussian_filter(r, 0.7)

    def poly_mask(name):
        """Image that is 1 inside the polygons of a layer (e.g. land) and 0 outside."""
        im = Image.new("L", (W * SS, H * SS), 0)
        d = ImageDraw.Draw(im)
        for f in geo(name):
            for poly in rings(f):
                if not in_region(poly[0]):
                    continue
                for i, ring in enumerate(poly):  # ring 0 is the outline, later rings are holes
                    a = clip_region(ring)
                    x, y = proj(a[:, 0], a[:, 1])
                    d.polygon(list(zip(x * SS, y * SS)), fill=255 if i == 0 else 0)
        return np.asarray(im.resize((W, H), Image.LANCZOS), dtype=np.float32) / 255.0

    def line_mask(name, width):
        """Image that is 1 along the lines of a layer (e.g. rivers, borders) and 0 elsewhere."""
        im = Image.new("L", (W * SS, H * SS), 0)
        d = ImageDraw.Draw(im)
        for f in geo(name):
            for (line,) in rings(f):
                if not in_region(line):
                    continue
                a = clip_region(line)
                x, y = proj(a[:, 0], a[:, 1])
                d.line(list(zip(x * SS, y * SS)), fill=255, width=width)
        return np.asarray(im.resize((W, H), Image.LANCZOS), dtype=np.float32) / 255.0

    # --- Land, with lakes cut out of it.
    land = poly_mask("ne_50m_land")
    lakes = poly_mask("ne_50m_lakes")
    land = land * (1 - lakes)

    # --- Colour the land from dark to light slate-blue according to the relief.
    lo, hi = np.percentile(r[land > 0.5], [2, 99.5])
    rc = np.clip((r - lo) / (hi - lo), 0, 1) ** 1.25   # stretch the contrast
    ocean = np.array([4, 8, 18], np.float32)
    dark = np.array([21, 29, 47], np.float32)
    light = np.array([82, 97, 124], np.float32)
    landcol = dark + rc[..., None] * (light - dark)
    img = ocean + land[..., None] * (landcol - ocean)

    # --- Coast: a soft glow in the water near land, plus a crisp light line along the shore.
    halo = gaussian_filter(land, 14) * (1 - land)
    img += halo[..., None] * np.array([10, 18, 34], np.float32)
    coast = np.clip(gaussian_filter(land, 1.3) * (1 - land) * 3.0, 0, 1)
    img += coast[..., None] * np.array([70, 92, 130], np.float32)

    # --- Rivers (darker), state/province lines (faint), country borders (a little stronger).
    rivers = line_mask("ne_50m_rivers_lake_centerlines", 2) * land
    img += rivers[..., None] * (np.array([8, 16, 34], np.float32) - img) * 0.55
    states = line_mask("ne_50m_admin_1_states_provinces_lines", 2)
    img += states[..., None] * np.array([150, 170, 205], np.float32) * 0.10
    borders = line_mask("ne_50m_admin_0_boundary_lines_land", 3)
    img += borders[..., None] * np.array([170, 190, 225], np.float32) * 0.26

    # --- Darken the edges (vignette) and the strips behind the title and season name.
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = 1 - 0.35 * np.clip(((xx - W / 2) / (W / 2)) ** 2 * 0.8 + ((yy - H / 2) / (H / 2)) ** 2 * 0.5, 0, 1)
    band = 1 - 0.30 * np.clip((yy - 1600) / 300, 0, 1) - 0.25 * np.clip((230 - yy) / 230, 0, 1)
    img = np.clip(img * (v * band)[..., None], 0, 255)

    Image.fromarray(img.astype(np.uint8)).save(cache)
    return img.astype(np.float32)


# ==============================================================================
# 4. SIGHTINGS AND TRAIL MODEL
# ==============================================================================
def load():
    """Read the sightings and keep those from 2010 onward.

    Returns four lists of equal length: day of the year (1-365), latitude,
    longitude, and the number of cranes counted in each sighting.
    """
    rows = list(csv.DictReader(open(os.path.join(DATA, "cranes.csv"), encoding="utf-8")))
    y = np.array([int(r["year"]) for r in rows])
    # Day of the year in a non-leap year; 29 February is treated as 28 February.
    doy = np.array([dt.date(2001, int(r["month"]), min(int(r["day"]), 28) if r["month"] == "2" else int(r["day"]))
                    .timetuple().tm_yday for r in rows], dtype=np.float32)
    lat = np.array([float(r["lat"]) for r in rows])
    lon = np.array([float(r["lon"]) for r in rows])
    cnt = np.array([float(r["count"]) for r in rows])
    k = y >= 2010
    return doy[k], lat[k], lon[k], cnt[k]


DOY, LAT, LON, CNT = load()

# West of 94 W is the natural Aransas-Wood Buffalo flock on the central flyway.
# East of it are the reintroduced flocks (eastern migratory, Florida, Louisiana).
CEN = LON < -94

# Key places as (latitude, longitude).
ARANSAS = (28.25, -96.85)   # Aransas NWR, Texas: wintering grounds of the natural flock
WBNP = (59.9, -112.9)       # Wood Buffalo National Park: nesting grounds (known, not from eBird)
NECEDAH = (44.05, -90.17)   # Necedah NWR, Wisconsin: summer home of the eastern flock (known, not from eBird)
WHEELER = (34.55, -86.95)   # Wheeler NWR, Alabama: main eastern wintering site


def fit_timing(lo, hi):
    """Fit a straight line "day of year = a * latitude + b" to central-flyway sightings.

    lo, hi : first and last day of the year of the migration season to use.
    Returns a (days per degree of latitude), b, and the typical scatter in days.
    This line says on which date the migration typically passes each latitude.
    """
    s = CEN & (DOY >= lo) & (DOY <= hi) & (LAT > 30.5) & (LAT < 57)
    a, b = np.polyfit(LAT[s], DOY[s], 1)
    sd = float((DOY[s] - (a * LAT[s] + b)).std())
    return a, b, sd


SPR = fit_timing(70, 150)    # spring, northbound: mid-March to end of May
FAL = fit_timing(255, 345)   # fall, southbound: mid-September to mid-December
print("spring fit doy=%.2f*lat+%.1f sd %.1f | fall fit doy=%.2f*lat+%.1f sd %.1f" % (SPR + FAL))


def fit_centerline():
    """Find the route: the typical longitude of migration-season sightings at each latitude.

    Sightings are grouped into 2-degree latitude bands; the middle longitude of each
    band is taken, and a smooth curve is fitted through them. Aransas and Wood Buffalo
    are added with extra weight so the curve ends at the right places.
    Returns a function: latitude -> longitude of the flyway centreline.
    """
    s = CEN & (((DOY >= 70) & (DOY <= 150)) | ((DOY >= 255) & (DOY <= 345))) & (LAT > 30.5) & (LAT < 57)
    la, lo, w = [], [], []
    for a in np.arange(30.5, 57, 2.0):
        t = s & (LAT >= a) & (LAT < a + 2.0)
        if t.sum() >= 5:
            la.append(a + 1.0), lo.append(np.median(LON[t])), w.append(1.0)
    for p in (ARANSAS, WBNP):
        la.append(p[0]), lo.append(p[1]), w.append(6.0)
    return np.poly1d(np.polyfit(la, lo, 4, w=w))


CLINE = fit_centerline()


def make_particles(n, winter_mask, summer, s_sd, cline, width):
    """Create n "particles", the moving points that draw the blue trails.

    Each particle gets its own winter spot, summer spot, timing and sideways offset,
    so together they form a band of trails instead of a single line.

    winter_mask : which sightings may serve as winter spots (picked at random,
                  favouring sightings with more cranes)
    summer      : (lat, lon) of the breeding area; s_sd is the scatter around it
    cline       : function giving the route's longitude at each latitude
    width       : how far (degrees of longitude) trails spread sideways mid-route
    """
    idx = np.where(winter_mask)[0]
    pick = rng.choice(idx, n, p=CNT[idx] / CNT[idx].sum())
    return dict(
        wlat=LAT[pick] + rng.normal(0, 0.04, n), wlon=LON[pick] + rng.normal(0, 0.04, n),   # winter spot
        slat=summer[0] + rng.normal(0, s_sd[0], n), slon=summer[1] + rng.normal(0, s_sd[1], n),  # summer spot
        # How many days earlier or later than typical this particle travels, in spring and in fall.
        es=np.clip(rng.normal(0, SPR[2], n), -24, 24), ef=np.clip(rng.normal(0, FAL[2], n), -22, 22),
        xs=rng.normal(0, 1, n), xf=rng.normal(0, 1, n),                # sideways offset, spring and fall
        ph=rng.uniform(0, 2 * np.pi, (2, n)), per=rng.uniform(6, 11, (2, n)),  # gentle wobble: phase, period
        cline=cline, width=width,
    )


WIN = (DOY >= 335) | (DOY <= 59)   # winter sightings: December to February
PARTS = [
    # Natural flock: 420 particles between the Texas coast and Wood Buffalo.
    make_particles(420, CEN & WIN & (LAT < 29.5), WBNP, (0.35, 0.8), CLINE, 1.25),
    # Eastern migratory flock: 60 particles between its winter sightings and Necedah,
    # along a straight line from Wheeler NWR to Necedah NWR.
    make_particles(60, (~CEN) & WIN & (LAT > 30.3) & (LAT < 40.5) & (LON < -84), NECEDAH, (0.3, 0.5),
                   lambda la: WHEELER[1] + (la - WHEELER[0]) / (NECEDAH[0] - WHEELER[0]) * (NECEDAH[1] - WHEELER[1]),
                   0.7),
]

# ==============================================================================
# 5. CLOCK SPEED
# ------------------------------------------------------------------------------
# CUM[k] is the frame number at which day k of the year begins. It starts as an
# even split and is replaced further down by retime(), which gives more frames to
# the days on which the trails are moving.
# ==============================================================================
CUM = np.arange(366) / 365.0 * NF


def wclock(d):
    """Video time, measured in days, at calendar day d.

    The small wobble of the particles is driven by this instead of the calendar,
    so it looks equally calm whether the clock is running fast or slowly.
    """
    d = np.asarray(d, dtype=np.float64)
    return np.interp(d % 365, np.arange(366), CUM / NF * 365.0) + 365.0 * np.floor(d / 365)


def positions(p, d):
    """Where every particle of group p is on day(s) d.

    Returns longitude, latitude and "s", the share of the route completed
    (0 = at the wintering site, 1 = at the breeding site).
    """
    # Latitude the migration has reached on day d according to the fitted lines
    # (spring line before day 205, fall line after), shifted by each particle's own timing.
    lat_reg = np.where(d < 205, (d - SPR[1] - p["es"]) / SPR[0], (d - FAL[1] - p["ef"]) / FAL[0])
    # Turn that into progress between this particle's winter and summer spots, limited to 0..1.
    s = np.clip((lat_reg - p["wlat"]) / (p["slat"] - p["wlat"]), 0, 1)
    s = 0.65 * s + 0.35 * (0.5 - 0.5 * np.cos(np.pi * s))   # ease in and out, so starts and stops are gentle
    lat = p["wlat"] + s * (p["slat"] - p["wlat"])
    # Longitude: follow the centreline, blended so the particle leaves from its own winter
    # spot and arrives at its own summer spot, plus a sideways offset that is widest mid-route.
    x = np.where(d < 205, p["xs"], p["xf"])
    lon = (p["cline"](lat) + (1 - s) * (p["wlon"] - p["cline"](p["wlat"])) + s * (p["slon"] - p["cline"](p["slat"]))
           + x * p["width"] * np.sin(np.pi * s) ** 0.8)
    # A small, slow wobble so settled birds shimmer instead of sitting perfectly still.
    wd = wclock(d)
    lon = lon + 0.13 * np.sin(2 * np.pi * wd / p["per"][0] + p["ph"][0])
    lat = lat + 0.08 * np.cos(2 * np.pi * wd / p["per"][1] + p["ph"][1])
    return lon, lat, s


def retime():
    """Decide how many frames each day of the year gets.

    For every day, measure how far the particles move on average. Busy days
    (migration) get up to about five times as many frames as quiet days.
    Returns the new CUM table described above.
    """
    days = np.arange(0, 366.0)[:, None]
    moved = np.zeros(365)
    n = 0
    for p in PARTS:
        lat = positions(p, days)[1]
        moved += np.abs(np.diff(lat, axis=0)).sum(axis=1)
        n += lat.shape[1]
    act = gaussian_filter1d(moved / n, 6, mode="wrap")   # smooth over about two weeks
    rate = 0.22 + act / act.max()                        # 0.22 = share of screen time a quiet day still gets
    cum = np.concatenate([[0.0], np.cumsum(rate)])
    return cum / cum[-1] * NF


CUM = retime()

# Report how the 40 seconds are shared between the seasons.
print("screen time (s): Jan1-Mar10 %.1f | Mar11-May31 %.1f | Jun1-Sep10 %.1f | Sep11-Dec10 %.1f | Dec11-Dec31 %.1f"
      % tuple((CUM[b] - CUM[a]) / FPS for a, b in ((0, 69), (69, 151), (151, 253), (253, 344), (344, 365))))


def day_of_frame(f):
    """Which day of the year (with decimals) frame number f shows."""
    return float(np.interp(f, CUM, np.arange(366)))


# ==============================================================================
# 6. GLOWING LAYERS FOR ONE FRAME
# ------------------------------------------------------------------------------
# Points are first "splatted" into an empty image (each point adds brightness to
# the pixel it falls on), then blurred: a small blur gives the bright core, a wide
# blur gives the soft glow around it.
# ==============================================================================
def splat(px, py, w):
    """Add weight w of each point to the pixel at (px, py); points outside the frame are ignored."""
    ix, iy = np.round(px).astype(np.int64), np.round(py).astype(np.int64)
    k = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H)
    return np.bincount(iy[k] * W + ix[k], weights=w[k], minlength=W * H).reshape(H, W).astype(np.float32)


SPX, SPY = proj(LON, LAT)                   # pixel position of every sighting
SW = 0.6 + 0.4 * np.log1p(CNT)              # brightness of a sighting: more cranes, a little brighter
TAU = np.linspace(0, 6.5, 130)[:, None]     # a trail shows the last 6.5 days of a particle's path, in 130 steps
FADE = ((1 - TAU / 6.5) ** 1.6) * np.ones((1, 1))   # the trail gets fainter toward its tail


def glow(a, sigma):
    """Wide, soft blur. Done on a quarter-size copy of the image because that is much faster."""
    small = a.reshape(H // 4, 4, W // 4, 4).sum(axis=(1, 3))
    small = gaussian_filter(small, sigma / 4)
    return np.asarray(Image.fromarray(small).resize((W, H), Image.BILINEAR)) / 16.0


def layers(d):
    """Brightness images (values 0..1) for day d: sightings and trails, each with core and glow."""
    # --- Gold: sightings within 7 days of d (counting across New Year), brightest on the day itself.
    dd = np.abs((DOY - d + 182.5) % 365 - 182.5)
    k = dd < 7
    hs = splat(SPX[k], SPY[k], (1 - dd[k] / 7) * SW[k])
    hs = np.log1p(hs * 2.0)   # tone down very busy spots (Aransas in winter) so they do not turn into white blobs
    s_core = 1 - np.exp(-gaussian_filter(hs, 1.9) * 11.0)
    s_glow = 1 - np.exp(-glow(hs, 9) * 30.0)

    # --- Blue: the inferred trails.
    ht = np.zeros((H, W), np.float32)   # trail bodies
    hh = np.zeros((H, W), np.float32)   # trail heads (the particles' current positions)
    for p in PARTS:
        lon, lat, s = positions(p, d - TAU)   # each particle's path over the last 6.5 days
        px, py = proj(lon, lat)
        # Trails fade out as they reach the wintering site, where the real (gold) records
        # take over. They stay lit at the summer end, where eBird has almost no records.
        vis = np.clip(s / 0.06, 0, 1) ** 1.5
        ht += splat(px.ravel(), py.ravel(), (FADE * vis).ravel())
        hh += splat(px[0], py[0], vis[0])
    t_core = 1 - np.exp(-gaussian_filter(ht, 1.0) * 1.5)
    t_head = 1 - np.exp(-gaussian_filter(hh, 1.3) * 7.0)
    t_glow = 1 - np.exp(-glow(ht, 7) * 2.2)
    return s_core, s_glow, t_core, t_head, t_glow


# Colours (red, green, blue) of the glowing layers.
C_SIGHT = np.array([255, 188, 84], np.float32)    # sightings, core: gold
C_SGLOW = np.array([190, 104, 20], np.float32)    # sightings, glow: amber
C_TRAIL = np.array([150, 205, 255], np.float32)   # trails, core: ice blue
C_TGLOW = np.array([40, 105, 220], np.float32)    # trails, glow: deeper blue
C_WHITE = np.array([255, 255, 255], np.float32)   # trail heads and the very brightest sighting cores


# ==============================================================================
# 7. TEXT, LABELS, CRANE, CLOCK
# ------------------------------------------------------------------------------
# Everything that does not change from frame to frame is drawn once on a
# transparent sheet (static_overlay). The season, caption and clock hand change
# with the date and are drawn on each frame (dynamic).
# ==============================================================================
RIGHT = 1042          # x position of the right-hand edge shared by the title and the season block
DIAL_C = (918, 308)   # centre of the clock: wholly over land, east of Hudson Bay
DIAL_R = 92           # radius of the clock
CRANE_BOX = (140, 1476, 420, 1672)   # left, top, right, bottom of the crane silhouette: wholly over Mexico


def text_spaced(d, xy, s, f, fill, spacing=0, anchor="l"):
    """Draw text with extra space between the letters. anchor: "l" left, "m" centred, "r" right."""
    widths = [d.textlength(ch, font=f) for ch in s]
    total = sum(widths) + spacing * (len(s) - 1)
    x = xy[0] - (total if anchor == "r" else total / 2 if anchor == "m" else 0)
    for ch, wd in zip(s, widths):
        d.text((x, xy[1]), ch, font=f, fill=fill)
        x += wd + spacing


def static_overlay():
    """Draw all fixed text and artwork on a transparent sheet the size of the frame."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # --- Country and sea names: faint, widely spaced capitals, positioned by (latitude, longitude).
    fc = font("seguisb.ttf", 24)
    for name, la, lo in (("CANADA", 55.5, -100.0), ("UNITED STATES", 42.7, -107.5), ("MEXICO", 28.5, -104.6),
                         ("GULF OF MEXICO", 25.2, -90.5)):
        x, y = proj(lo, la)
        text_spaced(d, (x, y), name, fc, (200, 215, 240, 95), spacing=9, anchor="m")

    # --- Place labels: name, optional second line, (latitude, longitude), side of the marker for the text.
    fp, fs = font("seguisb.ttf", 25), font("segoeui.ttf", 20)
    places = [
        ("Wood Buffalo NP", "nesting grounds", WBNP, "r"),
        ("Aransas NWR", "wintering grounds", ARANSAS, "r"),
        ("Saskatoon", None, (52.13, -106.67), "l"),
        ("Bismarck", None, (46.81, -100.78), "l"),
        ("Platte River", None, (40.75, -99.2), "l"),
        ("Quivira NWR", None, (38.15, -98.49), "l"),
        ("Necedah NWR", "reintroduced flock", NECEDAH, "r"),
        ("Florida flock", "reintroduced, resident", (27.9, -81.5), "l"),
        ("Wheeler NWR", None, WHEELER, "l"),
    ]
    for name, sub, (la, lo), side in places:
        x, y = proj(lo, la)
        d.ellipse((x - 5, y - 5, x + 5, y + 5), outline=(255, 255, 255, 235), width=2)   # small ring marker
        tw = d.textlength(name, font=fp)
        gap = 34 if name == "Aransas NWR" else 13   # Aransas needs more room for its bright winter glow
        tx = x + gap if side == "r" else x - gap - tw
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (2, 2), (-2, -2)):   # dark halo so text reads over the map
            d.text((tx + dx, y - 19 + dy), name, font=fp, fill=(4, 8, 18, 150))
        d.text((tx, y - 19), name, font=fp, fill=(255, 255, 255, 240))
        if sub:
            d.text((tx, y + 11), sub, font=fs, fill=(200, 215, 240, 210))

    # --- Crane silhouette, scaled to fit its box, with the species name underneath.
    x0, y0, x1, y1 = CRANE_BOX
    panel = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    art = Image.open(os.path.join(OUT, "crane_silhouette.png")).convert("RGBA")
    k = min((x1 - x0 - 24) / art.size[0], (y1 - y0 - 16) / art.size[1])
    art = art.resize((int(art.size[0] * k), int(art.size[1] * k)), Image.LANCZOS)
    panel.alpha_composite(art, ((x1 - x0 - art.size[0]) // 2, (y1 - y0 - art.size[1]) // 2))
    ov.alpha_composite(panel, (x0, y0))
    cx = (x0 + x1) / 2   # the label is centred under the bird
    # Common name in spaced capitals, matching the subtitle so it reads as part of the
    # title and not as a place on the map.
    text_spaced(d, (cx, y1 + 12), "WHOOPING CRANE", font("segoeuib.ttf", 21), (205, 220, 245, 240), spacing=3, anchor="m")
    # Scientific name in italics, followed by the authority in upright type.
    f_sci, f_auth = font("seguisbi.ttf", 18), font("seguisb.ttf", 18)
    sci, auth = "Grus americana", " (Linnaeus, 1758)"
    tw = d.textlength(sci, font=f_sci) + d.textlength(auth, font=f_auth)
    d.text((cx - tw / 2, y1 + 52), sci, font=f_sci, fill=(190, 208, 238, 230), anchor="lm")
    d.text((cx - tw / 2 + d.textlength(sci, font=f_sci), y1 + 52), auth, font=f_auth, fill=(190, 208, 238, 230), anchor="lm")

    # --- Title and subtitle, bottom right.
    ft = font("seguibl.ttf", 74)
    d.text((RIGHT, 1688), "WHOOPING", font=ft, fill=(255, 255, 255, 250), anchor="rm")
    d.text((RIGHT, 1762), "CRANES", font=ft, fill=(255, 255, 255, 250), anchor="rm")
    text_spaced(d, (RIGHT - 2, 1812), "ONE YEAR ON THE FLYWAY", font("segoeuib.ttf", 21), (205, 220, 245, 240),
                spacing=3, anchor="r")

    # --- Legend, left edge over the U.S. Southwest, beside the trails it explains.
    fb, fr, lx = font("segoeuib.ttf", 27), font("seguisb.ttf", 24), 44

    def halo_text(y, s, f, fill):
        """Left-aligned text with a thin dark halo."""
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            d.text((lx + dx, y + dy), s, font=f, fill=(4, 8, 18, 170), anchor="lm")
        d.text((lx, y), s, font=f, fill=fill, anchor="lm")

    halo_text(1120, "Gold dots", fb, (255, 204, 110, 255))
    halo_text(1153, "eBird sightings,", fr, (235, 240, 250, 240))
    halo_text(1183, "2010\u20132025", fr, (235, 240, 250, 240))
    halo_text(1236, "Blue trails", fb, (160, 210, 255, 255))
    halo_text(1269, "inferred movement,", fr, (235, 240, 250, 240))
    halo_text(1299, "not tracked birds", fr, (235, 240, 250, 240))

    # --- Credits, two centred lines at the bottom.
    fcr = font("segoeui.ttf", 22)
    for cy, line in ((1866, "Data: eBird Observation Dataset via GBIF.org"),
                     (1896, "Basemap: Natural Earth  \u00b7  Crane silhouette after a USDA photo")):
        d.text((W / 2, cy), line, font=fcr, fill=(180, 194, 222, 215), anchor="mm")

    # --- Clock face (the parts that do not move): faint ring, month letters, tick marks.
    #     Drawn at twice the size and reduced, for smooth curves.
    SS = 2
    tile = Image.new("RGBA", (2 * (DIAL_R + 40) * SS,) * 2, (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    c = (DIAL_R + 40) * SS
    td.ellipse((c - DIAL_R * SS, c - DIAL_R * SS, c + DIAL_R * SS, c + DIAL_R * SS), outline=(255, 255, 255, 70), width=3)
    fm = font("seguisb.ttf", 17 * SS)
    for i, ch in enumerate("JFMAMJJASOND"):
        ang = np.radians((i + 0.5) * 30 - 90)   # each month takes 30 degrees; January starts at the top
        td.text((c + (DIAL_R + 20) * SS * np.cos(ang), c + (DIAL_R + 20) * SS * np.sin(ang)), ch, font=fm,
                fill=(215, 226, 245, 215), anchor="mm")
        a0 = np.radians(i * 30 - 90)
        td.line((c + (DIAL_R - 6) * SS * np.cos(a0), c + (DIAL_R - 6) * SS * np.sin(a0),
                 c + (DIAL_R + 6) * SS * np.cos(a0), c + (DIAL_R + 6) * SS * np.sin(a0)), fill=(255, 255, 255, 130), width=3)
    tile = tile.resize((tile.size[0] // SS,) * 2, Image.LANCZOS)
    ov.alpha_composite(tile, (DIAL_C[0] - DIAL_R - 40, DIAL_C[1] - DIAL_R - 40))
    return ov


MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
F_SEASON, F_PHASE = font("seguibl.ttf", 58), font("seguisb.ttf", 25)
F_MON, F_DAY = font("seguibl.ttf", 44), font("segoeuib.ttf", 30)


def season_phase(date):
    """Season name (by calendar month) and the caption under it (by what the cranes are doing)."""
    m = date.month
    season = "WINTER" if m in (12, 1, 2) else "SPRING" if m <= 5 else "SUMMER" if m <= 8 else "FALL"
    doy = date.timetuple().tm_yday
    if doy < 78 or doy >= 346:      # 12 December to 18 March
        phase = "Wintering on the Texas coast"
    elif doy < 140:                 # 19 March to 19 May
        phase = "Northbound, about 2,500 miles"
    elif doy < 258:                 # 20 May to 14 September
        phase = "Nesting in the far north"
    else:                           # 15 September to 11 December
        phase = "Southbound with their young"
    return season, phase


def dynamic(img, d):
    """Draw the parts that change with the date onto a finished frame."""
    date = dt.date(2001, 1, 1) + dt.timedelta(days=int(d) % 365)
    dr = ImageDraw.Draw(img)

    # Season and caption, right-aligned on the same edge as the title.
    season, phase = season_phase(date)
    text_spaced(dr, (RIGHT, 62), season, F_SEASON, (255, 255, 255), spacing=5, anchor="r")
    dr.text((RIGHT, 143), phase, font=F_PHASE, fill=(200, 216, 244), anchor="rm")

    # Month and day in the middle of the clock.
    dr.text((DIAL_C[0], DIAL_C[1] - 16), MONTHS[date.month - 1], font=F_MON, fill=(255, 255, 255), anchor="mm")
    dr.text((DIAL_C[0], DIAL_C[1] + 30), str(date.day), font=F_DAY, fill=(215, 226, 245), anchor="mm")

    # Bright arc from 1 January to today, with a dot at its end (drawn at twice the size, then reduced).
    SS, R = 2, DIAL_R
    size = 2 * (R + 12) * SS
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    c = size // 2
    end = d / 365 * 360 - 90   # angle for today; -90 degrees is the top of the dial
    td.arc((c - R * SS, c - R * SS, c + R * SS, c + R * SS), -90, end, fill=(255, 255, 255, 255), width=4 * SS)
    a = np.radians(end)
    mx, my = c + R * SS * np.cos(a), c + R * SS * np.sin(a)
    td.ellipse((mx - 8 * SS, my - 8 * SS, mx + 8 * SS, my + 8 * SS), fill=(255, 255, 255, 255))
    tile = tile.resize((size // SS, size // SS), Image.LANCZOS)
    img.paste(tile, (DIAL_C[0] - R - 12, DIAL_C[1] - R - 12), tile)


# ==============================================================================
# 8. PUT A FRAME TOGETHER, WRITE THE VIDEO
# ==============================================================================
BASE = build_basemap()     # background map (an array of colours)
OVER = static_overlay()    # fixed text and artwork (a transparent sheet)


def frame(d):
    """Build the complete picture for day d of the year."""
    s_core, s_glow, t_core, t_head, t_glow = layers(d)
    img = BASE.copy()
    # Light adds up: each glowing layer is added on top of the map in its own colour.
    img += t_glow[..., None] * C_TGLOW * 0.55          # trail glow
    img += s_glow[..., None] * C_SGLOW * 0.75          # sighting glow
    img += t_core[..., None] * C_TRAIL * 0.85          # trail bodies
    img += t_head[..., None] * C_WHITE * 0.9           # trail heads
    img += s_core[..., None] * C_SIGHT                 # sighting cores
    img += (s_core ** 4)[..., None] * C_WHITE * 0.12   # a touch of white in the very brightest sightings
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    im.alpha_composite(OVER)   # fixed text and artwork on top
    im = im.convert("RGB")
    dynamic(im, d)             # season, caption and clock hand
    return im


# --- Test mode: save still frames for the days listed after --test, then stop.
if "--test" in sys.argv:
    for d in [v for v in sys.argv[sys.argv.index("--test") + 1:] if v.replace(".", "").isdigit()]:
        frame(float(d)).save(os.path.join(OUT, "test_%03d.png" % int(float(d))))
    sys.exit()

# --- Full video: build the frames one by one and hand each to ffmpeg, the program
#     that compresses them into an MP4 file (H.264, the format phones and social
#     media expect).
import imageio_ffmpeg

out = os.path.join(OUT, "whooping_crane_migration.mp4")
ff = subprocess.Popen(
    [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
     "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",   # what we send in
     "-c:v", "libx264", "-preset", "slow", "-crf", "17",                                       # high-quality H.264
     "-pix_fmt", "yuv420p", "-movflags", "+faststart", out],                                   # plays everywhere
    stdin=subprocess.PIPE)
for f in range(NF):
    ff.stdin.write(frame(day_of_frame(f)).tobytes())
    if f % 100 == 0:
        print("frame", f, "/", NF, flush=True)
ff.stdin.close()
print("ffmpeg exit", ff.wait(), out)
