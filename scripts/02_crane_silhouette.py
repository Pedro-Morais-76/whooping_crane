"""
================================================================================
 WHOOPING CRANE MIGRATION
 One year on the flyway: an animated map of whooping crane sightings

 Script      : 02_crane_silhouette.py  -  draws the crane silhouette
 Created by  : Pedro Morais, Ph.D.
 Affiliation : University of Texas Marine Science Institute
 Date        : 24 December 2026
================================================================================

WHAT THIS SCRIPT DOES
    It turns a photograph of a whooping crane in flight into the silhouette shown
    next to the title of the video: a solid shape on a transparent background, in
    the colours of the video. The white plumage becomes pale blue, the black
    wingtips and legs become blue, and the red crown becomes gold.

    It works in two steps:
      a) find the bird in the photo: which pixels are bird, which of those are
         black feathers, and which are the red crown;
      b) draw those three shapes in the video's colours.

    Run this before 03_render.py, which reads the silhouette it produces.

HOW TO RUN IT
    python 02_crane_silhouette.py <photo_dir> <out_dir>

WHAT IT NEEDS
    <photo_dir>/p2.jpg    the public-domain USDA photograph "Whooping Crane in
                          flight in Texas" (Wikimedia Commons): one crane against
                          a plain blue sky
    Python packages: numpy, scipy, Pillow.

WHAT IT PRODUCES
    <out_dir>/crane_silhouette.png
"""
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

SRC, OUT = sys.argv[1], sys.argv[2]   # photo folder and output folder, given on the command line

# Colours (red, green, blue), matching the video.
ICE = np.array([214, 234, 255], np.float32)    # pale blue: the bird's white plumage
BLUE = np.array([70, 140, 240], np.float32)    # blue: black feathers and the glow
GOLD = np.array([255, 190, 86], np.float32)    # gold: the red crown


# ==============================================================================
# Step a) Find the bird in the photo
# ------------------------------------------------------------------------------
# A "mask" is an image of yes/no values the same size as the photo: yes where a
# pixel belongs to the thing of interest (for example the bird), no elsewhere.
# ==============================================================================
def keep_big(m, n=1, min_frac=0.0):
    """Keep only the n largest separate pieces of a mask (dropping specks and stray patches).

    min_frac: also drop pieces smaller than this share of the whole photo.
    """
    lab, k = ndi.label(m)   # number each separate piece
    if k == 0:
        return m
    sizes = ndi.sum(m, lab, range(1, k + 1))
    order = np.argsort(-sizes)[:n]
    ids = [i + 1 for i in order if sizes[i] >= m.size * min_frac]
    return np.isin(lab, ids)


def sky_model(a, tol=12):
    """Separate the bird from the sky. Returns a mask of everything that is not sky.

    The shaded underside of a white bird is about as bright as the sky, so brightness
    alone cannot separate them. Instead the sky is described as a smooth surface (its
    colour changes gently across the photo), and a pixel counts as sky only if it
    matches that surface AND connects to the edge of the photo. Everything the sky
    cannot reach is bird.
    """
    H0, W0 = a.shape[:2]
    yy, xx = np.mgrid[0:H0, 0:W0]
    x, y = xx / W0 - 0.5, yy / H0 - 0.5
    A = np.stack([x ** i * y ** j for i in range(5) for j in range(5 - i)], -1)   # terms of a smooth (degree-4) surface
    skym = (xx < 60) | (xx > W0 - 60) | (yy < 60) | (yy > H0 - 60)                # first guess: the photo's border is sky
    sm = ndi.gaussian_filter(a, (1.2, 1.2, 0))                                    # lightly blurred photo, to ignore grain
    for _ in range(6):   # fit the surface to the sky pixels, find more sky with it, and repeat
        sky = np.zeros_like(a)
        for c in range(3):   # one fit each for red, green and blue (every 7th pixel is enough)
            coef, *_ = np.linalg.lstsq(A[skym][::7], a[..., c][skym][::7], rcond=None)
            sky[..., c] = A @ coef
        dist = np.sqrt(((sm - sky) ** 2).sum(-1))            # how different each pixel is from the fitted sky
        skym = ndi.binary_erosion(dist < 9, iterations=6)    # sky = close match, kept well away from the bird
    lab, _ = ndi.label(dist <= tol)
    ids = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))   # sky-like areas touching the border
    return ~np.isin(lab, ids[ids > 0])


def find_bird():
    """Return three masks: the whole bird, its black feathers and legs, and its red crown."""
    a = np.asarray(Image.open(os.path.join(SRC, "p2.jpg")).convert("RGB"), dtype=np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]     # red, green and blue of every pixel
    lum = 0.299 * r + 0.587 * g + 0.114 * b       # brightness of every pixel

    # The bird: the largest non-sky piece, with specks removed and holes filled.
    body = ndi.binary_fill_holes(keep_big(ndi.binary_opening(sky_model(a), iterations=1)))
    dark = (ndi.gaussian_filter(lum, 1.5) < 78) & body   # the truly black wingtips and legs

    # Around the black wingtips and legs the mask keeps slivers of sky between the feathers.
    # There, keep only pixels that are clearly darker or clearly brighter than the sky.
    skylum = np.median(lum[~ndi.binary_dilation(body, iterations=10)])                 # typical brightness of the sky
    zone = ndi.binary_dilation(keep_big(dark, n=4, min_frac=0.0005), iterations=16)    # the area around the dark parts
    feather = (lum < skylum - 34) | (lum > skylum + 22)
    body = body & (~zone | ndi.binary_opening(feather, iterations=1))
    body = keep_big(body)

    # Close to the main black wingtip, count everything that is not clearly white as
    # black, so that no pale rim is left around it.
    tip = ndi.binary_dilation(keep_big(dark, n=1), iterations=16)
    dark = (dark | (tip & ~(lum > skylum + 22))) & body

    red = (r > g + 22) & (r > b + 14) & (lum < 140) & body   # the red crown
    return body, dark, keep_big(red)


# ==============================================================================
# Step b) Draw the silhouette
# ==============================================================================
def draw(body, dark, red, target=1200, pad=90):
    """Turn the three masks into a solid silhouette with a transparent background.

    target : length in pixels of the silhouette's longer side
    pad    : empty margin around the bird, leaving room for the glow
    """
    # Find the box around the bird and the factor needed to enlarge it to the target size.
    ys, xs = np.where(body)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    k = target / max(y1 - y0, x1 - x0)

    def prep(m):
        """Cut a mask down to the bird's box, enlarge it, and add the margin."""
        c = m[y0:y1, x0:x1].astype(np.float32)
        im = Image.fromarray(c).resize((int(round((x1 - x0) * k)), int(round((y1 - y0) * k))), Image.BILINEAR)
        return np.pad(np.asarray(im), pad, mode="constant")

    def soft(m, s=2.5):
        """Soft-edged version of a shape."""
        return ndi.gaussian_filter(m.astype(np.float32), s)

    # Enlarged masks, then smoothed (blur and cut off again) so the edges are clean curves.
    B, D, R = prep(body), prep(dark), prep(red)
    sB = ndi.gaussian_filter(B, 2.5) > 0.5            # whole bird
    sD = (ndi.gaussian_filter(D, 3.5) > 0.5) & sB     # black feathers and legs
    sR = (ndi.gaussian_filter(R, 3.0) > 0.35) & sB    # crown

    # A soft glow around the bird, made from its outline (the shape minus a shrunken copy of itself).
    outline = np.clip(ndi.gaussian_filter((sB ^ ndi.binary_erosion(sB, iterations=12)).astype(np.float32), 1.3) * 1.5, 0, 1)
    glow = np.clip(ndi.gaussian_filter(outline, 16) * 1.6, 0, 1)

    # Colour of the bird at every pixel: pale blue, changing to blue over the black
    # feathers and to gold over the crown. Using one shape whose colour changes, and
    # not separate shapes on top of each other, leaves no pale rim around the dark feathers.
    m = soft(ndi.binary_dilation(sD, iterations=4) & ~(ndi.gaussian_filter(B - D, 3.0) > 0.8), 1.5)[..., None]
    g = soft(sR)[..., None]
    col = (ICE * (1 - m) + BLUE * 0.9 * m) * (1 - g) + GOLD * g

    # Stack two layers, front to back: the bird, then the glow behind it. Each layer
    # only shows where the one in front left room. "alpha" is how solid each pixel
    # is (0 = see-through).
    rgb = np.zeros(B.shape + (3,), np.float32)
    alpha = np.zeros(B.shape, np.float32)
    for w, c in ((soft(sB, 1.5) * 0.96, col), (glow * 0.5, BLUE)):
        w = w * (1 - alpha)
        rgb += w[..., None] * c
        alpha += w
    rgb = rgb / np.maximum(alpha, 1e-6)[..., None]
    return Image.fromarray(np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8), "RGBA")


# ==============================================================================
# Make and save the silhouette
# ==============================================================================
os.makedirs(OUT, exist_ok=True)
path = os.path.join(OUT, "crane_silhouette.png")
draw(*find_bird()).save(path)
print("saved", path)
