"""Satellite image tiles for the district map.

Tiles are standard 256-px Web-Mercator tiles (z/x/y). They are downloaded in background threads, kept in memory
and in a disk cache (so places already viewed also show without internet), and placed on the map by the exact
longitude/latitude of their corners - so stations, roads and boundaries stay on the right spot of the photo.

Default source: Esri World Imagery (online). An administrator can instead point the app at another tile address
or at a folder of tiles on the PC / network (Settings -> Satellite imagery...), e.g. imagery from the GIS branch.
"""
import io
import json
import math
import os
import queue
import threading
import time
import urllib.request
from collections import OrderedDict

try:
    from PIL import Image
except ImportError:          # the app still runs; the satellite option then explains how to install Pillow
    Image = None

ESRI = dict(name='Esri World Imagery',
            url='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
            max_zoom=18,
            attribution='Imagery: Esri, Vantor, Earthstar Geographics and the GIS User Community')
USER_AGENT = 'CharsaddaPoliceStaff/3.1 (desktop)'
CACHE_LIMIT_MB = 400          # oldest tiles are removed above this size
MEM_TILES = 600
TILE = 256


# ---------------------------------------------------------------------------- tile maths (Web Mercator)
def tile_xy(lon, lat, z):
    """Fractional tile coordinates of a point."""
    n = 2 ** z
    lat = max(-85.05, min(85.05, lat))
    return (lon + 180.0) / 360.0 * n, (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n


def tile_lon(x, z):
    return x / 2 ** z * 360.0 - 180.0


def tile_lat(y, z):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2 ** z))))


def zoom_for(px_per_deg_lon, max_zoom):
    """Tile zoom whose pixels are about as fine as the screen (rounded up a little for sharpness)."""
    z = math.log2(max(px_per_deg_lon, 1e-6) * 360.0 / TILE)
    return int(max(3, min(max_zoom, math.ceil(z - 0.25))))


# ---------------------------------------------------------------------------- source settings
def load_source(db):
    try:
        s = json.loads(db.get_setting('sat_source') or '{}')
    except ValueError:
        s = {}
    if not s.get('url'):
        return dict(ESRI, key='esri')
    s.setdefault('name', 'Custom imagery'); s.setdefault('attribution', s['name'])
    s['max_zoom'] = int(s.get('max_zoom') or 18)
    s['key'] = 'custom_' + str(abs(hash(s['url'])) % 10 ** 8)
    return s


def is_local(url):
    return not url.lower().startswith(('http://', 'https://'))


# ---------------------------------------------------------------------------- cache + downloader
class TileCache:
    def __init__(self, cache_root, source, workers=4):
        self.source = source
        self.dir = None if is_local(source['url']) else os.path.join(cache_root, source['key'])
        self.mem = OrderedDict()                 # (z, x, y) -> PIL image
        self.lock = threading.Lock()
        self.wanted = []                         # newest view first
        self.inflight = set()
        self.failed = {}                         # key -> time of failure (retry after 60 s)
        self.missing = set()                     # tiles the source does not have
        self.done = queue.Queue()
        self.errors = 0; self.last_error = ''; self.ok = 0
        self.stop = False
        self._cv = threading.Condition(self.lock)
        for _ in range(workers):
            threading.Thread(target=self._work, daemon=True).start()

    # -- paths
    def _disk(self, k):
        z, x, y = k
        if self.dir is None:                    # tiles in a local folder: read them where they are
            return self.source['url'].format(z=z, x=x, y=y)
        return os.path.join(self.dir, str(z), str(x), f'{y}.jpg')

    def cached(self, k):
        """Image from memory or disk, or None. Never downloads."""
        im = self.mem.get(k)
        if im is not None:
            self.mem.move_to_end(k); return im
        p = self._disk(k)
        if os.path.isfile(p):
            try:
                im = Image.open(p); im.load(); im = im.convert('RGB')
            except Exception:
                return None
            self._remember(k, im)
            return im
        return None

    def _remember(self, k, im):
        self.mem[k] = im
        while len(self.mem) > MEM_TILES:
            self.mem.popitem(last=False)

    def want(self, keys):
        """Replace the download list with the tiles of the current view (closest to the centre first)."""
        now = time.time()
        with self.lock:
            self.wanted = [k for k in keys if k not in self.inflight and k not in self.missing
                           and now - self.failed.get(k, 0) > 60]
            self._cv.notify_all()

    def _work(self):
        while not self.stop:
            with self.lock:
                while not self.wanted and not self.stop:
                    self._cv.wait(1.0)
                if self.stop:
                    return
                k = self.wanted.pop(0)
                if k in self.inflight:
                    continue
                self.inflight.add(k)
            try:
                if self.dir is None:
                    self.missing.add(k)          # local folder: a file that is not there will not appear later
                else:
                    self._download(k)
            finally:
                with self.lock:
                    self.inflight.discard(k)

    def _download(self, k):
        z, x, y = k
        url = self.source['url'].format(z=z, x=x, y=y)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read()
            im = Image.open(io.BytesIO(data)); im.load()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                self.missing.add(k)
            else:
                self.failed[k] = time.time()
            self.errors += 1; self.last_error = f'HTTP {e.code}'
            return
        except Exception as e:                   # offline, timeout, not an image
            self.failed[k] = time.time(); self.errors += 1; self.last_error = type(e).__name__
            return
        p = self._disk(k)
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + '.part'
            with open(tmp, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, p)
        except OSError:
            pass
        self.ok += 1
        self.done.put(k)

    def take_done(self):
        """Keys downloaded since the last call (called from the Tk thread)."""
        out = []
        while True:
            try:
                out.append(self.done.get_nowait())
            except queue.Empty:
                return out

    def busy(self):
        with self.lock:
            return len(self.wanted) + len(self.inflight)

    def close(self):
        self.stop = True
        with self.lock:
            self._cv.notify_all()


def cache_size(cache_root):
    total = n = 0
    for d, _, files in os.walk(cache_root):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f)); n += 1
            except OSError:
                pass
    return total, n


def prune_cache(cache_root, limit_mb=CACHE_LIMIT_MB):
    """Delete the oldest tiles when the cache is larger than limit_mb."""
    files = []
    for d, _, fs in os.walk(cache_root):
        for f in fs:
            p = os.path.join(d, f)
            try:
                st = os.stat(p); files.append((st.st_mtime, st.st_size, p))
            except OSError:
                pass
    total = sum(s for _, s, _ in files); limit = limit_mb * 1024 * 1024
    if total <= limit:
        return 0
    files.sort(); removed = 0
    for _, s, p in files:
        if total <= limit * 0.8:
            break
        try:
            os.remove(p); total -= s; removed += 1
        except OSError:
            pass
    return removed


def clear_cache(cache_root):
    import shutil
    if os.path.isdir(cache_root):
        shutil.rmtree(cache_root, ignore_errors=True)
