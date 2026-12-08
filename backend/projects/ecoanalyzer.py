"""Native EcoAnalyzer image service adapted from Punith-0/Image-Processing-.

Preserves index formulas, adaptive classification, enhancement and overlay.
Input decoding now uses one explicit BGR convention; image alpha is never NIR.
No Streamlit dependency, filesystem persistence or network requests.
"""
from __future__ import annotations

import base64
import io
from pathlib import Path
import warnings

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 2_000_000
SUPPORTED = {'.jpg', '.jpeg', '.png', '.tif', '.tiff'}


def _dimensions(width, height):
    if width < 1 or height < 1 or width * height > MAX_PIXELS:
        raise ValueError('Use an image with at most 2,000,000 pixels; resize larger imagery before uploading.')


def read_image(data: bytes, filename: str, nir=False, band_order='rgb'):
    """Decode uploaded bytes into BGR or BGR+NIR. TIFF order is explicit.

    `nir=True` confirms that TIFF band 4 is near infrared. For normal photographs
    channel 4 is transparency and is discarded. This avoids the upstream RGBA
    misclassification while retaining its spectral formulas.
    """
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Upload a non-empty image of 12 MB or smaller.')
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError('Use a JPG, PNG or TIFF image.')
    if band_order not in ('rgb', 'bgr'):
        raise ValueError('Choose rgb or bgr TIFF band order.')
    notes = []
    if ext in ('.tif', '.tiff'):
        try:
            from rasterio.io import MemoryFile
        except ImportError:
            raise ValueError('GeoTIFF support needs the rasterio package on this server. JPG and PNG analysis is available.') from None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', category=UserWarning)
                with MemoryFile(data) as memory:
                    with memory.open() as src:
                        _dimensions(src.width, src.height)
                        needed = 4 if nir else 3
                        if src.count < needed:
                            raise ValueError(f'This TIFF needs at least {needed} bands for the selected mode.')
                        arr = np.moveaxis(src.read(list(range(1, needed + 1))), 0, -1)
                        if src.nodata is not None:
                            notes.append('The source specifies a nodata value. This inherited algorithm treats all pixels as data; crop nodata areas before interpretation.')
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError('The TIFF could not be decoded. Check its format and band layout.') from exc
        if band_order == 'rgb':
            order = [2, 1, 0, 3] if nir else [2, 1, 0]
            arr = arr[:, :, order]
        notes.append('TIFF bands use your selected order; band 4 is NIR only when explicitly confirmed.')
    else:
        if nir:
            raise ValueError('NIR mode requires a TIFF with a confirmed near-infrared fourth band. PNG alpha is not a spectral band.')
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ('JPEG', 'PNG'):
                    raise ValueError('Image content must match a JPG or PNG format.')
                _dimensions(*image.size)
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                arr = np.asarray(image.convert('RGB'))[:, :, ::-1].copy()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValueError('The image is unreadable or invalid.') from exc
    if not np.isfinite(arr).all():
        raise ValueError('The image contains non-finite pixel values. Clean these before analysis.')
    if not nir:
        notes.append('RGB mode uses green/red proxy indices. These are not measured NIR-based NDVI or NDWI and do not establish vegetation health or water extent.')
    return arr, notes


def compute_indices(image):
    """Original index formulas, operating on canonical BGR(+NIR) arrays."""
    image = np.asarray(image, dtype=float)
    if image.ndim != 3 or image.shape[2] not in (3, 4):
        raise ValueError('Expected a three-band BGR or four-band BGR+NIR image.')
    b, g, r = (image[:, :, i] for i in range(3))
    nir = image[:, :, 3] if image.shape[2] == 4 else None
    signal = nir if nir is not None else g
    ndvi = (signal - r) / (signal + r + 1e-5)
    ndwi = (g - nir) / (g + nir + 1e-5) if nir is not None else ndvi.copy()
    gndvi = (nir - g) / (nir + g + 1e-5) if nir is not None else ndvi.copy()
    gndvi = cv2.GaussianBlur(gndvi, (5, 5), 0)
    savi = 1.5 * ((signal - r) / (signal + r + .5 + 1e-5))
    with np.errstate(invalid='ignore'):
        msavi = (2 * signal + 1 - np.sqrt((2 * signal + 1) ** 2 - 8 * (signal - r))) / 2
    if nir is not None:
        nn, rr, bb = (v / (v.max() + 1e-5) for v in (nir, r, b))
        evi = np.clip(2.5 * ((nn - rr) / (nn + 6 * rr - 7.5 * bb + 1 + 1e-5)), -1, 1)
    else:
        gg, rr = (v / (v.max() + 1e-5) for v in (g, r))
        evi = np.clip((gg - rr) / (gg + rr + 1e-5), -1, 1)
    return {'ndvi': ndvi, 'ndwi': ndwi, 'gndvi': gndvi, 'savi': savi,
            'msavi': msavi, 'evi': evi, 'ndmi': ndvi.copy()}


def classify(ndvi):
    mean, std = float(np.mean(ndvi)), float(np.std(ndvi))
    thresholds = {'water': max(-1., mean - std), 'soil': mean, 'grass': min(1., mean + std)}
    water, soil, grass = thresholds['water'] - .05, thresholds['soil'] + .05, thresholds['grass'] + .05
    region = np.zeros((*ndvi.shape, 3), dtype=np.uint8)
    region[ndvi < water] = [255, 0, 0]
    region[(ndvi >= water) & (ndvi < soil)] = [42, 42, 165]
    region[(ndvi >= soil) & (ndvi < grass)] = [144, 238, 144]
    region[ndvi >= grass] = [0, 100, 0]
    return region, thresholds


def enhance(image):
    img = image[:, :, :3].copy()
    if img.dtype != np.uint8:
        img = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(l)
    enhanced = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    return cv2.convertScaleAbs(enhanced, alpha=1.2, beta=20)


def png_bytes(image):
    success, output = cv2.imencode('.png', image)
    if not success:
        raise ValueError('The PNG result could not be encoded.')
    return output.tobytes()


def png_data_uri(image):
    return 'data:image/png;base64,' + base64.b64encode(png_bytes(image)).decode('ascii')


def _statistics(index):
    finite = index[np.isfinite(index)]
    if not finite.size:
        return {'min': None, 'max': None, 'mean': None, 'std': None}
    return {key: round(float(fn(finite)), 6) for key, fn in
            [('min', np.min), ('max', np.max), ('mean', np.mean), ('std', np.std)]}


def analyze_image(data: bytes, filename: str, nir=False, band_order='rgb'):
    """Return JSON-safe metrics, histogram, thresholds and downloadable PNGs."""
    image, notes = read_image(data, filename, nir, band_order)
    indices = compute_indices(image)
    ndvi, ndwi = indices['ndvi'], indices['ndwi']
    if not np.isfinite(ndvi).all() or not np.isfinite(ndwi).all():
        raise ValueError('The selected bands produce undefined NDVI or NDWI values. Check their scale and remove invalid pixels before analysis.')
    region, thresholds = classify(ndvi)
    water, veg = np.zeros_like(region), np.zeros_like(region)
    water[ndwi > .1] = [255, 0, 0]
    veg[ndvi > .4] = [0, 255, 0]
    overlay = cv2.addWeighted(region, .7, water, .6, 0)
    overlay = cv2.addWeighted(overlay, .7, veg, .6, 0)
    colors = {'water_%': [255, 0, 0], 'soil_%': [42, 42, 165],
              'grass_%': [144, 238, 144], 'dense_veg_%': [0, 100, 0]}
    metrics = {key: round(float(np.mean(np.all(region == color, axis=2)) * 100), 2)
               for key, color in colors.items()}
    metrics.update({'ndvi': round(float(np.mean(ndvi)), 4), 'ndwi': round(float(np.mean(ndwi)), 4)})
    vals = ndvi[(ndvi >= -1) & (ndvi <= 1)].flatten()
    hist, bins = np.histogram(vals, bins=50)
    notes.append('Land classes use image-relative thresholds from the original project; percentages describe these heuristic classes, not validated land-cover accuracy.')
    notes.append('NDMI is an inherited approximation using red instead of a missing SWIR band.')
    if any(not np.isfinite(v).all() for v in indices.values()):
        notes.append('Some index values are undefined for this pixel range and are excluded from those summary statistics.')
    return {'filename': Path(filename).name, 'width': int(image.shape[1]), 'height': int(image.shape[0]),
            'mode': 'NIR' if nir else 'RGB approximation', 'metrics': metrics,
            'indices': {name: _statistics(value) for name, value in indices.items()},
            'thresholds': thresholds, 'histogram': {'counts': hist.tolist(), 'bins': bins.tolist()},
            'original_png': png_data_uri(enhance(image)), 'result_png': png_data_uri(overlay),
            'classification_png': png_data_uri(region), 'warnings': notes}


def analyze_images(files, nir=False, band_order='rgb'):
    """Accept an iterable of (filename, bytes), preserving independent file errors."""
    files = list(files)
    if not 1 <= len(files) <= 8:
        raise ValueError('Choose between one and eight images per batch.')
    if sum(len(data) for _, data in files) > 24 * 1024 * 1024:
        raise ValueError('Keep the complete image batch within 24 MB.')
    results = []
    for filename, data in files:
        try:
            results.append(analyze_image(data, filename, nir, band_order))
        except ValueError as exc:
            results.append({'filename': Path(filename).name, 'error': str(exc)})
    return {'results': results}
