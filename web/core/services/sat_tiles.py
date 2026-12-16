"""Satellite imagery source configuration and attribution for the Leaflet GIS map."""
import json
import math

ESRI = dict(
    name='Esri World Imagery',
    url='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    max_zoom=18,
    attribution='Imagery: Esri, Vantor, Earthstar Geographics and the GIS User Community',
)


def tile_xy(lon, lat, z):
    n = 2 ** z
    lat = max(-85.05, min(85.05, lat))
    return (lon + 180.0) / 360.0 * n, (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n


def tile_lon(x, z):
    return x / 2 ** z * 360.0 - 180.0


def tile_lat(y, z):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2 ** z))))


def is_local(url):
    return not (url or '').lower().startswith(('http://', 'https://'))


def load_source(db_or_json):
    raw = db_or_json.get_setting('sat_source') if hasattr(db_or_json, 'get_setting') else db_or_json
    try:
        s = json.loads(raw or '{}')
    except ValueError:
        s = {}
    if not s.get('url'):
        return dict(ESRI, key='esri')
    s.setdefault('name', 'Custom imagery')
    s.setdefault('attribution', s['name'])
    s['max_zoom'] = int(s.get('max_zoom') or 18)
    s['key'] = 'custom_' + str(abs(hash(s['url'])) % 10 ** 8)
    return s
