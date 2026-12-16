"""Download Overture Maps road segments (derived from OpenStreetMap) for District Charsadda using HTTP range reads."""
import io, re, sys, json, requests, pyarrow.parquet as pq, pyarrow as pa
BASE = 'https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/'
REL = sys.argv[1]; OUT = sys.argv[2]
X0, X1, Y0, Y1 = 71.44, 71.99, 34.02, 34.50
S = requests.Session()
def keys(prefix):
    out, tok = [], None
    while True:
        p = {'list-type': '2', 'prefix': prefix}
        if tok: p['continuation-token'] = tok
        x = S.get(BASE, params=p, timeout=60).text
        out += [(k, int(s)) for k, s in re.findall(r'<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>', x)]
        m = re.search(r'<NextContinuationToken>([^<]+)</NextContinuationToken>', x)
        if not m: return out
        tok = m.group(1)
class HF(io.RawIOBase):
    def __init__(s, url, size): s.url, s.size, s.pos = url, size, 0; s.cache = {}
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, off, wh=0):
        s.pos = off if wh == 0 else s.pos + off if wh == 1 else s.size + off; return s.pos
    def read(s, n=-1):
        if n < 0: n = s.size - s.pos
        if n == 0 or s.pos >= s.size: return b''
        end = min(s.size, s.pos + n) - 1
        for a in range(4):
            try:
                r = S.get(s.url, headers={'Range': f'bytes={s.pos}-{end}'}, timeout=120); r.raise_for_status(); break
            except Exception as e:
                if a == 3: raise
        d = r.content; s.pos += len(d); return d
    def readinto(s, b):
        d = s.read(len(b)); b[:len(d)] = d; return len(d)
cols = ['id', 'subtype', 'class', 'subclass', 'names', 'geometry', 'bbox', 'connectors', 'road_flags', 'sources']
tables = []
ks = keys(f'release/{REL}/theme=transportation/type=segment/')
print(len(ks), 'files', flush=True)
for k, size in ks:
    f = pq.ParquetFile(io.BufferedReader(HF(BASE + k, size), buffer_size=1 << 20))
    md = f.metadata; sch = md.schema.names
    idx = {n: i for i, n in enumerate(md.schema.to_arrow_schema().names)}
    leaf = {md.schema.column(i).path: i for i in range(md.num_columns)}
    hit = []
    for g in range(md.num_row_groups):
        rg = md.row_group(g); st = {p: rg.column(i).statistics for p, i in leaf.items() if p.startswith('bbox.')}
        try:
            if st['bbox.xmin'].min <= X1 and st['bbox.xmax'].max >= X0 and st['bbox.ymin'].min <= Y1 and st['bbox.ymax'].max >= Y0:
                hit.append(g)
        except Exception: hit.append(g)
    print(k.split('/')[-1][:10], md.num_row_groups, 'groups,', len(hit), 'candidate', flush=True)
    if len(hit) > 40: print('  too many candidates, skipped (stats missing?)'); continue
    for g in hit:
        t = f.read_row_group(g, columns=[c for c in cols if c in idx])
        b = t.column('bbox').combine_chunks()
        import pyarrow.compute as pc
        m = pc.and_(pc.and_(pc.less_equal(b.field('xmin'), X1), pc.greater_equal(b.field('xmax'), X0)),
                    pc.and_(pc.less_equal(b.field('ymin'), Y1), pc.greater_equal(b.field('ymax'), Y0)))
        t = t.filter(m)
        if t.num_rows: tables.append(t); print('   +', t.num_rows, flush=True)
if tables:
    T = pa.concat_tables(tables, promote_options='permissive'); pq.write_table(T, OUT); print('rows', T.num_rows)
