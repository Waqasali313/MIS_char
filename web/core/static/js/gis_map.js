// Interactive Leaflet.js GIS Map for District Police Charsadda
let gisMap = null;
let mapState = null;
let currentBase = (window.MAP_INIT && window.MAP_INIT.savedBase) || 'map';
let selectedUnitId = (window.MAP_INIT && window.MAP_INIT.selectedUnitId) ? Number(window.MAP_INIT.selectedUnitId) : null;

let satTileLayer = null;
let vectorBaseGroup = null;
let vectorOverlayGroup = null;
let boundaryGroup = null;
let roadsGroup = null;
let markersGroup = null;
let routeGroup = null;
let animGroup = null;
let pinMarker = null;
let currentPin = null; // {lat, lon}
let pinMode = false;
let currentRoute = null;
let animTimer = null;
let lastRoadZoomBand = null;
let legendControl = null;

const TEHSIL_FILL = {
  'Tangi Tehsil': '#e3e8d2',
  'Shabqadar Tehsil': '#f3dfc6',
  'Charsadda Tehsil': '#f5edd6',
};
const NEIGHBOURS = [
  ['MALAKAND', 34.47, 71.70],
  ['MOHMAND', 34.32, 71.47],
  ['MARDAN', 34.30, 71.93],
  ['PESHAWAR', 34.07, 71.58],
  ['NOWSHERA', 34.06, 71.93],
];
const STATUS_COL = { full: '#1b7f3b', some: '#e0a100', many: '#c0392b', none: '#8a94a6' };
const AREA_COLS = ['#8dd3c7', '#ffffb3', '#bebada', '#fb8072', '#80b1d3', '#fdb462', '#b3de69', '#fccde5', '#d9d9d9', '#bc80bd', '#ccebc5', '#ffed6f'];
const ROAD_STYLE = {
  motorway: { col: '#a8382d', w: 3.5 },
  trunk: { col: '#d9622b', w: 3.0 },
  primary: { col: '#e08a3c', w: 2.4 },
  secondary: { col: '#c9a227', w: 1.8 },
  tertiary: { col: '#9a9a93', w: 1.4 },
  unclassified: { col: '#b3b3ab', w: 1.1 },
  track: { col: '#b8a98c', w: 1.1 },
  residential: { col: '#c4c4bc', w: 0.9 },
  living_street: { col: '#c4c4bc', w: 0.9 },
  service: { col: '#cfcfc8', w: 0.8 },
  unknown: { col: '#c4c4bc', w: 0.9 },
};

document.addEventListener('DOMContentLoaded', async () => {
  gisMap = L.map('charsaddaMap', { zoomControl: false, doubleClickZoom: false }).setView([34.22, 71.70], 11);
  vectorBaseGroup = L.layerGroup().addTo(gisMap);
  vectorOverlayGroup = L.layerGroup().addTo(gisMap);
  boundaryGroup = L.layerGroup().addTo(gisMap);
  roadsGroup = L.layerGroup().addTo(gisMap);
  markersGroup = L.layerGroup().addTo(gisMap);
  routeGroup = L.layerGroup().addTo(gisMap);
  animGroup = L.layerGroup().addTo(gisMap);

  L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(gisMap);

  legendControl = L.control({ position: 'topleft' });
  legendControl.onAdd = () => {
    const div = L.DomUtil.create('div', 'map-legend');
    div.id = 'mapLegendBox';
    div.innerHTML = `
      <div style="font-weight:700;margin-bottom:4px;">Staffing (posted vs sanctioned)</div>
      <div><span style="color:#1b7f3b;">●</span> No vacancy</div>
      <div><span style="color:#e0a100;">●</span> Vacancy up to 25%</div>
      <div><span style="color:#c0392b;">●</span> Vacancy above 25%</div>
      <div><span style="color:#8a94a6;">●</span> Sanction not entered</div>
      <div style="color:#5d6676;font-size:11px;margin-top:3px;">Large = PS (incl. posts) · small = PP · hollow = CP</div>
      <div><span style="color:#7b1f2e;">★</span> District headquarters (DPO Office)</div>
    `;
    return div;
  };
  legendControl.addTo(gisMap);

  gisMap.on('mousemove', (e) => {
    document.getElementById('coordReadout').textContent = `${e.latlng.lat.toFixed(5)} N, ${e.latlng.lng.toFixed(5)} E`;
  });
  gisMap.on('click', (e) => {
    hideCtxMenu();
    if (pinMode) {
      pinMode = false;
      document.getElementById('charsaddaMap').style.cursor = '';
      setPin(e.latlng.lat, e.latlng.lng);
    } else {
      selectUnit(null);
    }
  });
  gisMap.on('contextmenu', (e) => {
    e.originalEvent.preventDefault();
    showEmptyContextMenu(e.originalEvent.clientX, e.originalEvent.clientY, e.latlng.lat, e.latlng.lng);
  });
  gisMap.on('moveend zoomend', () => {
    renderRoads();
  });

  await loadMapState();
  setBaseMode(currentBase, false);
  fitDistrict();
  if (selectedUnitId) selectUnit(selectedUnitId);
});

async function loadMapState() {
  mapState = await apiFetch('/api/map/state/');
  renderGlance();
  fillRouteChoices();
  renderBaseLayers();
  renderAreas();
  renderMarkers();
  renderRoads(true);
}

function fitDistrict() {
  if (!mapState || !mapState.layers || !mapState.layers.district_boundary) return;
  const coords = mapState.layers.district_boundary[0].coords.map(c => [c[1], c[0]]);
  gisMap.fitBounds(L.latLngBounds(coords), { padding: [24, 24] });
}

function setBaseMode(mode, persist = true) {
  currentBase = mode;
  document.querySelectorAll('#baseSwitch button').forEach(b => {
    b.classList.toggle('active', b.dataset.base === mode);
  });
  if (satTileLayer) {
    gisMap.removeLayer(satTileLayer);
    satTileLayer = null;
  }
  const src = mapState && mapState.sat_source;
  if (mode !== 'map' && src && src.url) {
    satTileLayer = L.tileLayer(src.url, {
      maxZoom: src.max_zoom || 18,
      attribution: src.attribution || 'Imagery: Esri, Vantor, Earthstar Geographics and the GIS User Community',
    }).addTo(gisMap);
    satTileLayer.bringToBack();
  }
  renderBaseLayers();
  renderRoads(true);
  if (persist) {
    apiFetch('/api/map/base/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base: mode }),
    }).catch(() => {});
  }
}

function renderBaseLayers() {
  if (!mapState) return;
  vectorBaseGroup.clearLayers();
  vectorOverlayGroup.clearLayers();
  const layers = mapState.layers;
  const showLayers = currentBase !== 'sat';

  if (currentBase === 'map') {
    document.getElementById('charsaddaMap').style.background = '#e9eef0';
    (layers.tehsil || []).forEach(t => {
      L.polygon(t.coords.map(c => [c[1], c[0]]), {
        color: 'transparent', fillColor: TEHSIL_FILL[t.name] || '#eee', fillOpacity: 0.9, interactive: false,
      }).addTo(vectorBaseGroup);
    });
    (layers.watercourse || []).forEach(w => {
      L.polyline(w.coords.map(c => [c[1], c[0]]), { color: '#86bcd0', weight: 1, interactive: false }).addTo(vectorBaseGroup);
    });
    NEIGHBOURS.forEach(([nm, la, lo]) => {
      L.marker([la, lo], {
        interactive: false,
        icon: L.divIcon({ className: '', html: `<div style="color:#9aa2a8;font-weight:700;font-size:12px;">${nm}</div>` }),
      }).addTo(vectorBaseGroup);
    });
  } else {
    document.getElementById('charsaddaMap').style.background = '#30363b';
  }

  if (showLayers) {
    (layers.river || []).forEach(r => {
      L.polyline(r.coords.map(c => [c[1], c[0]]), {
        color: currentBase === 'map' ? '#2a7dab' : '#6cc3f0',
        weight: r.name === 'Jindi River' ? 2 : 3,
        interactive: false,
      }).addTo(vectorOverlayGroup);
    });
    (layers.tehsil_boundary || []).forEach(tb => {
      L.polyline(tb.coords.map(c => [c[1], c[0]]), {
        color: currentBase === 'map' ? '#7c7f60' : '#ffffff',
        weight: 1.5, dashArray: '6 4', interactive: false,
      }).addTo(vectorOverlayGroup);
    });
    (layers.tehsil || []).forEach(t => {
      const xs = t.coords.map(c => c[0]), ys = t.coords.map(c => c[1]);
      const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
      const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
      const col = currentBase === 'map' ? '#6f7457' : '#ffffff';
      L.marker([cy, cx], {
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<div style="color:${col};font-weight:700;font-size:12px;text-shadow:0 0 3px ${currentBase === 'map' ? '#fff' : '#000'};white-space:nowrap;">${t.name.toUpperCase()}</div>`,
        }),
      }).addTo(vectorOverlayGroup);
    });
    [['settlement', 3], ['tehsil_hq', 5], ['district_hq', 6]].forEach(([kind, r]) => {
      (layers[kind] || []).forEach(pt => {
        const ll = [pt.coords[1], pt.coords[0]];
        L.circleMarker(ll, {
          radius: r, color: '#fff', weight: 1, fillOpacity: 1,
          fillColor: kind === 'district_hq' ? '#8c2232' : '#1e2b2a', interactive: false,
        }).bindTooltip(pt.name, { permanent: kind !== 'settlement', direction: 'right', className: 'map-label-tooltip' })
          .addTo(vectorOverlayGroup);
      });
    });
  }

  (layers.district_boundary || []).forEach(db => {
    const ll = db.coords.map(c => [c[1], c[0]]);
    if (currentBase === 'map') {
      L.polyline(ll, { color: '#8c2232', weight: 3, interactive: false }).addTo(vectorOverlayGroup);
    } else {
      L.polyline(ll, { color: '#1e1e1e', weight: 5, interactive: false }).addTo(vectorOverlayGroup);
      L.polyline(ll, { color: '#ffd400', weight: 2.5, interactive: false }).addTo(vectorOverlayGroup);
    }
  });
}

function toggleRoadsLayer() {
  renderRoads(true);
}

async function renderRoads(force = false) {
  if (!gisMap) return;
  const show = document.getElementById('chkRoads').checked && currentBase !== 'sat';
  if (!show) {
    roadsGroup.clearLayers();
    lastRoadZoomBand = null;
    return;
  }
  const z = gisMap.getZoom();
  const band = z < 12 ? 1 : (z < 13 ? 2 : (z < 14 ? 3 : 4));
  const b = gisMap.getBounds();
  const bbox = band >= 3 ? `${b.getWest().toFixed(4)},${b.getSouth().toFixed(4)},${b.getEast().toFixed(4)},${b.getNorth().toFixed(4)}` : '';
  const key = `${band}:${bbox}`;
  if (!force && lastRoadZoomBand === key) return;
  lastRoadZoomBand = key;
  try {
    const data = await apiFetch(`/api/map/roads/?z=${z}&bbox=${encodeURIComponent(bbox)}`);
    roadsGroup.clearLayers();
    Object.entries(data.roads || {}).forEach(([cls, lines]) => {
      const st = ROAD_STYLE[cls] || ROAD_STYLE.unknown;
      lines.forEach(pts => {
        L.polyline(pts, { color: st.col, weight: st.w, opacity: 0.85, interactive: false }).addTo(roadsGroup);
      });
    });
  } catch (e) {
    // ignore transient pan cancel
  }
}

function toggleAreasLayer() {
  const chk = document.getElementById('chkAreas');
  if (chk.checked && (!mapState || !mapState.areas || !mapState.areas.length)) {
    chk.checked = false;
    alert('No official police-station boundaries have been imported yet.\nAn administrator can import them using "Import boundaries…".\nBoundaries are never estimated by the app.');
    return;
  }
  renderAreas();
}

function renderAreas() {
  boundaryGroup.clearLayers();
  if (!mapState || !document.getElementById('chkAreas').checked) return;
  (mapState.areas || []).forEach((a, i) => {
    const col = AREA_COLS[i % AREA_COLS.length];
    const layer = L.geoJSON(a.geojson, {
      style: { color: '#444', weight: 1.5, fillColor: col, fillOpacity: 0.35 },
    }).bindTooltip(`${a.name} (${a.source || 'Imported'})`);
    layer.addTo(boundaryGroup);
  });
}

function markerIconFor(u, byStatus, isSel) {
  const col = byStatus ? (STATUS_COL[u.status] || '#8a94a6') : '#1f3a93';
  const ring = isSel ? 'filter: drop-shadow(0 0 4px #ff6a00);' : '';
  if (u.kind === 'Headquarters') {
    return L.divIcon({
      className: '',
      iconSize: [26, 26],
      iconAnchor: [13, 13],
      html: `<svg width="26" height="26" viewBox="0 0 26 26" style="${ring}">
        <polygon points="13,2 16,9.5 24,9.8 17.7,14.8 19.9,22.5 13,18 6.1,22.5 8.3,14.8 2,9.8 10,9.5"
          fill="#7b1f2e" stroke="#fff" stroke-width="1.5"/>
      </svg>`,
    });
  }
  const isPost = u.kind === 'Police post' || u.kind === 'Check post';
  const isCP = u.kind === 'Check post';
  const sz = isPost ? 14 : 19;
  const fill = isCP ? '#ffffff' : col;
  const stroke = isCP ? col : '#ffffff';
  const sw = isCP ? 2.2 : 1.5;
  return L.divIcon({
    className: '',
    iconSize: [sz, sz + 2],
    iconAnchor: [sz / 2, sz / 2],
    html: `<svg width="${sz}" height="${sz + 2}" viewBox="0 0 20 22" style="${ring}">
      <polygon points="2,2 18,2 18,12 10,20 2,12" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>
    </svg>`,
  });
}

function renderMarkers() {
  if (!mapState) return;
  markersGroup.clearLayers();
  const showPosts = document.getElementById('chkPosts').checked;
  const postNames = document.getElementById('chkPostNames').checked;
  const byStatus = document.getElementById('chkByStatus').checked;
  const legendBox = document.getElementById('mapLegendBox');
  if (legendBox) legendBox.style.display = byStatus ? 'block' : 'none';

  mapState.units.forEach(u => {
    const isPost = u.kind === 'Police post' || u.kind === 'Check post';
    if (isPost && !showPosts) return;
    const isSel = u.id === selectedUnitId;
    const m = L.marker([u.lat, u.lon], { icon: markerIconFor(u, byStatus, isSel) });
    const tip = (u.sanctioned || u.posted)
      ? `<strong>${u.name}</strong><br>Sanctioned ${u.sanctioned} • Posted ${u.posted} • Vacant ${u.vacant}`
      : `<strong>${u.name}</strong><br>No strength entered yet`;
    m.bindTooltip(tip, { direction: 'top' });

    if (u.kind === 'Headquarters' || u.kind === 'Police station' || postNames) {
      m.bindTooltip(u.name, { permanent: true, direction: 'right', className: 'map-label-tooltip', offset: [8, 0] });
    }
    m.on('click', (ev) => {
      L.DomEvent.stopPropagation(ev);
      if (pinMode) {
        pinMode = false;
        document.getElementById('charsaddaMap').style.cursor = '';
        setPin(u.lat, u.lon);
      } else {
        selectUnit(u.id);
      }
    });
    m.on('dblclick', (ev) => {
      L.DomEvent.stopPropagation(ev);
      window.location.href = `/sanctioned/?scope=${u.id}`;
    });
    m.on('contextmenu', (ev) => {
      L.DomEvent.stopPropagation(ev);
      ev.originalEvent.preventDefault();
      showUnitContextMenu(ev.originalEvent.clientX, ev.originalEvent.clientY, u);
    });
    m.addTo(markersGroup);
  });
}

function renderGlance() {
  const g = mapState.glance;
  const gaps = (g.top_gaps || []).map(x => `${x.short} ${x.vacant}`).join(', ');
  document.getElementById('glanceBox').innerHTML = `
    <div><strong>${g.n_ps}</strong> police stations &nbsp; <strong>${g.n_pp}</strong> PP / CP</div>
    <div>Sanctioned strength: <strong>${g.sanctioned}</strong></div>
    <div>Staff posted: <strong>${g.posted}</strong> &nbsp; (On duty: <strong>${g.on_duty}</strong>)</div>
    <div>Vacant posts: <strong class="${g.vacant ? 'text-danger' : ''}">${g.vacant}</strong></div>
    ${gaps ? `<div>Largest gaps: <strong class="text-danger">${gaps}</strong></div>` : ''}
    ${!g.sanctioned ? '<div class="text-muted">Sanctioned numbers not entered yet.</div>' : ''}
  `;
}

function selectUnit(uid) {
  selectedUnitId = uid;
  renderMarkers();
  const btn = document.getElementById('openUnitBtn');
  const box = document.getElementById('sideInfo');
  if (!uid) {
    btn.style.display = 'none';
    box.innerHTML = `<p class="text-muted">Click a police station or post on the map.<br><br>Right-click anywhere (or click <strong>📍 Nearest station</strong>) to find the closest police stations by road.</p>`;
    return;
  }
  const u = mapState.units.find(x => x.id === uid);
  if (!u) return;
  btn.style.display = 'inline-flex';
  btn.href = `/sanctioned/?scope=${u.id}`;
  let html = `
    <div style="font-size:15px;font-weight:700;color:#1f3a93;">${u.name}</div>
    <div class="text-muted" style="font-size:12px;margin-bottom:8px;">
      ${u.kind}${u.parent_name ? ' under ' + u.parent_name : ''}
      ${u.subdivision ? '<br>Sub-division: ' + u.subdivision : ''}
      <br>${u.lat.toFixed(5)}, ${u.lon.toFixed(5)}
    </div>
    ${(u.kind === 'Police station' && u.child_count) ? `<div class="text-muted" style="font-size:12px;">Figures include its ${u.child_count} PP/CP.</div>` : ''}
    <div style="margin:6px 0 10px; font-weight:700;" class="${u.vacant ? 'text-danger' : ''}">
      Sanctioned ${u.sanctioned} &nbsp; Posted ${u.posted} &nbsp; Vacant ${u.vacant}
    </div>
  `;
  if (u.ranks && u.ranks.length) {
    html += `<div class="rank-mini">Rank      posted / sanct.\n` +
      u.ranks.map(r => {
        const line = `${r.short.padEnd(9)}${String(r.posted).padStart(3)} /${String(r.sanctioned).padStart(3)}` +
          (r.vacant ? `  vacant ${r.vacant}` : '') + (r.excess ? `  excess ${r.excess}` : '');
        return `<span class="${r.vacant ? 'text-danger' : ''}">${line}</span>`;
      }).join('\n') + `</div>`;
  } else {
    html += `<div class="text-muted">No sanctioned strength or staff entered yet.</div>`;
  }
  box.innerHTML = html;
}

function fillRouteChoices() {
  const fromSel = document.getElementById('routeFrom');
  const toSel = document.getElementById('routeTo');
  const prevF = fromSel.value, prevT = toSel.value;
  const sorted = [...mapState.units].sort((a, b) => {
    const rank = u => u.kind === 'Headquarters' ? 0 : (u.kind === 'Police station' ? 1 : (u.kind === 'Office' ? 3 : 2));
    return rank(a) - rank(b) || a.name.localeCompare(b.name);
  });
  const opts = ['<option value="">(choose station / point)</option>']
    .concat(currentPin ? [`<option value="pin:${currentPin.lat},${currentPin.lon}">📍 Point on map</option>`] : [])
    .concat(sorted.map(u => `<option value="${u.id}">${u.name}</option>`));
  fromSel.innerHTML = opts.join('');
  toSel.innerHTML = opts.join('');
  if (prevF) fromSel.value = prevF;
  if (prevT) toSel.value = prevT;
}

function swapRoute() {
  const f = document.getElementById('routeFrom');
  const t = document.getElementById('routeTo');
  const tmp = f.value;
  f.value = t.value;
  t.value = tmp;
}

function togglePinMode() {
  pinMode = !pinMode;
  document.getElementById('charsaddaMap').style.cursor = pinMode ? 'crosshair' : '';
  document.getElementById('routeStatus').textContent = pinMode
    ? 'Click the spot on the map (e.g. the incident location).'
    : 'Pick two stations (or right-click a station on the map).';
}

async function setPin(lat, lon) {
  stopAnim();
  routeGroup.clearLayers();
  if (pinMarker) gisMap.removeLayer(pinMarker);
  currentPin = { lat, lon };
  pinMarker = L.marker([lat, lon]).addTo(gisMap);
  fillRouteChoices();
  document.getElementById('routeFrom').value = `pin:${lat},${lon}`;

  const showPosts = document.getElementById('chkPosts').checked ? '1' : '0';
  document.getElementById('routeStatus').textContent = 'Finding nearest stations…';
  try {
    const res = await apiFetch(`/api/map/nearest/?lat=${lat}&lon=${lon}&show_posts=${showPosts}`);
    document.getElementById('openUnitBtn').style.display = 'none';
    let html = `
      <div style="font-weight:700;color:#1f3a93;">Nearest by road from the map point</div>
      <div class="text-muted" style="font-size:12px;margin-bottom:6px;">${lat.toFixed(5)} N, ${lon.toFixed(5)} E</div>
    `;
    if (res.inside_unit) {
      html += `<div style="font-weight:700;margin-bottom:6px;">Inside the boundary of ${res.inside_unit.name} (imported boundary)</div>`;
    }
    if (res.snap_km > 0.3) {
      html += `<div class="text-danger" style="font-size:12px;margin-bottom:6px;">Nearest road is ${res.snap_km.toFixed(1)} km from the point (counted as a straight leg).</div>`;
    }
    html += `<div style="font-weight:700;margin:6px 0 4px;">Police stations (5 nearest)</div>`;
    res.police_stations.forEach((r, idx) => {
      html += `<button type="button" class="nearest-item" onclick="driveUnitToPin(${r.unit_id})">
        <strong>${idx + 1}. ${r.name}</strong><br>
        <span class="text-muted">${r.km.toFixed(1)} km • about ${r.minutes_text} (straight ${r.straight_km.toFixed(1)} km)</span>
      </button>`;
    });
    if (res.posts && res.posts.length) {
      html += `<div style="font-weight:700;margin:8px 0 4px;">Police / check posts (3 nearest)</div>`;
      res.posts.forEach((r, idx) => {
        html += `<button type="button" class="nearest-item" onclick="driveUnitToPin(${r.unit_id})">
          <strong>${idx + 1}. ${r.name}</strong><br>
          <span class="text-muted">${r.km.toFixed(1)} km • about ${r.minutes_text}</span>
        </button>`;
      });
    }
    html += `<div class="text-muted" style="font-size:11.5px;margin-top:4px;">Click any station above to drive from that station to the point.</div>`;
    document.getElementById('sideInfo').innerHTML = html;
    if (res.police_stations.length) {
      const top = res.police_stations[0];
      document.getElementById('routeStatus').textContent = `Nearest police station: ${top.name} – ${top.km.toFixed(1)} km by road, about ${top.minutes_text}`;
    }
  } catch (e) {
    document.getElementById('routeStatus').textContent = e.message;
  }
}

function driveUnitToPin(uid) {
  if (!currentPin) return;
  document.getElementById('routeFrom').value = String(uid);
  document.getElementById('routeTo').value = `pin:${currentPin.lat},${currentPin.lon}`;
  startDrive();
}

async function startDrive() {
  const fromVal = document.getElementById('routeFrom').value;
  const toVal = document.getElementById('routeTo').value;
  const metric = document.getElementById('routeMetricOverride').value;
  const compare = document.getElementById('chkCompareRoute').checked ? '1' : '0';
  if (!fromVal || !toVal) {
    alert('Choose a starting station and a destination.');
    return;
  }
  if (fromVal === toVal) {
    alert('Start and destination are the same – choose a different destination.');
    return;
  }
  try {
    const r = await apiFetch(`/api/map/route/?from=${encodeURIComponent(fromVal)}&to=${encodeURIComponent(toVal)}&metric=${encodeURIComponent(metric)}&compare=${compare}`);
    animateRoute(r);
  } catch (e) {
    alert(e.message);
  }
}

function stopAnim() {
  if (animTimer) { cancelAnimationFrame(animTimer); animTimer = null; }
  if (animGroup) animGroup.clearLayers();
}

function clearRoute() {
  stopAnim();
  if (routeGroup) routeGroup.clearLayers();
  if (pinMarker) { gisMap.removeLayer(pinMarker); pinMarker = null; }
  currentPin = null;
  currentRoute = null;
  fillRouteChoices();
  document.getElementById('routeStatus').textContent = 'Pick two stations (or right-click a station on the map).';
  if (!selectedUnitId) selectUnit(null);
}

function carSvgIcon(deg, flash) {
  const red = flash ? '#e02424' : '#7a1515';
  const blue = !flash ? '#1f6fff' : '#123a80';
  return L.divIcon({
    className: '',
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `<svg width="34" height="34" viewBox="-20 -20 40 40" style="transform: rotate(${deg}deg);">
      <polygon points="-15,-6 12,-6 15,-4 15,4 12,6 -15,6" fill="#fff" stroke="#1f3a93" stroke-width="2"/>
      <polygon points="-15,-6 12,-6 12,-3.5 -15,-3.5" fill="#1f3a93"/>
      <polygon points="-15,3.5 12,3.5 12,6 -15,6" fill="#1f3a93"/>
      <polygon points="4,-4.5 9,-4 9,4 4,4.5" fill="#2b3a4a"/>
      <polygon points="-3,-4.5 0,-4.5 0,0 -3,0" fill="${red}"/>
      <polygon points="-3,0 0,0 0,4.5 -3,4.5" fill="${blue}"/>
    </svg>`,
  });
}

function animateRoute(r) {
  stopAnim();
  routeGroup.clearLayers();
  currentRoute = r;
  const pts = r.points; // [[lat, lon], ...]
  if (!pts || pts.length < 2) return;

  if (r.comparison && r.comparison.points) {
    L.polyline(r.comparison.points, { color: '#1f3a93', weight: 4, dashArray: '6 6', opacity: 0.7 }).addTo(routeGroup);
  }
  L.polyline(pts, { color: '#ffffff', weight: 9, opacity: 0.9 }).addTo(routeGroup);
  L.polyline(pts, { color: '#ffc9a3', weight: 5, dashArray: r.on_roads ? null : '8 6' }).addTo(routeGroup);
  gisMap.fitBounds(L.latLngBounds(pts), { padding: [50, 50] });

  // Cumulative distances
  const cum = [0];
  for (let i = 1; i < pts.length; i++) {
    const a = L.latLng(pts[i - 1]), b = L.latLng(pts[i]);
    cum.push(cum[cum.length - 1] + a.distanceTo(b) / 1000);
  }
  const totalLen = cum[cum.length - 1] || r.total_km || 0.001;

  L.circleMarker(pts[0], { radius: 9, color: '#fff', weight: 2, fillColor: '#1b7f3b', fillOpacity: 1 }).bindTooltip('A: ' + r.from_name).addTo(routeGroup);
  L.circleMarker(pts[pts.length - 1], { radius: 9, color: '#fff', weight: 2, fillColor: '#c0392b', fillOpacity: 1 }).bindTooltip('B: ' + r.to_name).addTo(routeGroup);

  const trailLine = L.polyline([pts[0]], { color: '#ff6a00', weight: 5, dashArray: r.on_roads ? null : '8 6' }).addTo(animGroup);
  const carMarker = L.marker(pts[0], { icon: carSvgIcon(0, true), zIndexOffset: 1000 }).addTo(animGroup);

  const DURATION = 5000;
  const t0 = performance.now();

  function step(now) {
    const rawF = Math.min(1, (now - t0) / DURATION);
    const f = rawF * rawF * (3 - 2 * rawF);
    const targetD = f * totalLen;
    let idx = 0;
    while (idx < cum.length - 2 && cum[idx + 1] < targetD) idx++;
    const segLen = cum[idx + 1] - cum[idx];
    const t = segLen <= 0 ? 0 : (targetD - cum[idx]) / segLen;
    const p = pts[idx], q = pts[idx + 1];
    const cur = [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t];
    const deg = Math.atan2(-(q[0] - p[0]), (q[1] - p[1]) * Math.cos(p[0] * Math.PI / 180)) * 180 / Math.PI;
    const flash = Math.floor(now / 150) % 2 === 0 && rawF < 1;

    trailLine.setLatLngs(pts.slice(0, idx + 1).concat([cur]));
    carMarker.setLatLng(cur);
    carMarker.setIcon(carSvgIcon(deg, flash));

    if (rawF < 1) {
      document.getElementById('routeStatus').textContent = `Driving ${r.from_name} → ${r.to_name}   ${(f * r.total_km).toFixed(1)} / ${r.total_km.toFixed(1)} km`;
      animTimer = requestAnimationFrame(step);
    } else {
      animTimer = null;
      const via = r.via && r.via.length ? ` • via ${r.via.join(', ')}` : '';
      let summary = r.on_roads
        ? `${r.from_name} → ${r.to_name}: ${r.total_km.toFixed(1)} km by road • about ${r.minutes_text}${via} (straight line ${r.straight_km.toFixed(1)} km)`
        : `${r.from_name} → ${r.to_name}: ${r.straight_km.toFixed(1)} km straight line`;
      if (r.comparison) {
        const c = r.comparison;
        summary += ` | Alternate (${c.metric === 'min' ? 'fastest' : 'shortest'}): ${c.total_km.toFixed(1)} km, ${c.minutes_text}`;
      }
      document.getElementById('routeStatus').textContent = summary;
      carMarker.bindPopup(`<strong>Arrived</strong><br>${r.total_km.toFixed(1)} km by road • ${r.minutes_text}`).openPopup();
    }
  }
  animTimer = requestAnimationFrame(step);
}

// Context menu
function hideCtxMenu() {
  const m = document.getElementById('mapContextMenu');
  if (m) m.style.display = 'none';
}
document.addEventListener('click', hideCtxMenu);

function showCtxAt(x, y, items) {
  const m = document.getElementById('mapContextMenu');
  m.innerHTML = items.map(it => {
    if (it === '---') return '<div class="ctx-sep"></div>';
    return `<button type="button" ${it.disabled ? 'disabled' : ''}>${it.label}</button>`;
  }).join('');
  const btns = m.querySelectorAll('button');
  let bi = 0;
  items.forEach(it => {
    if (it === '---') return;
    const b = btns[bi++];
    if (!it.disabled && it.fn) b.onclick = () => { hideCtxMenu(); it.fn(); };
  });
  m.style.left = Math.min(x, window.innerWidth - 230) + 'px';
  m.style.top = Math.min(y, window.innerHeight - 200) + 'px';
  m.style.display = 'block';
}

function showUnitContextMenu(x, y, u) {
  const curFrom = document.getElementById('routeFrom').value;
  const curFromLabel = document.getElementById('routeFrom').selectedOptions[0]?.text || '…';
  showCtxAt(x, y, [
    { label: `Start from ${u.name}`, fn: () => { document.getElementById('routeFrom').value = String(u.id); } },
    {
      label: `Drive here from ${curFrom ? curFromLabel : '…'}`,
      disabled: !curFrom || curFrom === String(u.id),
      fn: () => { document.getElementById('routeTo').value = String(u.id); startDrive(); },
    },
    { label: 'Set as destination', fn: () => { document.getElementById('routeTo').value = String(u.id); } },
    '---',
    { label: 'Select on map', fn: () => selectUnit(u.id) },
    { label: 'Open this station →', fn: () => { window.location.href = `/sanctioned/?scope=${u.id}`; } },
  ]);
}

function showEmptyContextMenu(x, y, lat, lon) {
  const curFrom = document.getElementById('routeFrom').value;
  const validFrom = curFrom && !curFrom.startsWith('pin:');
  const curFromLabel = validFrom ? (document.getElementById('routeFrom').selectedOptions[0]?.text || '…') : '…';
  showCtxAt(x, y, [
    { label: '📍 Nearest police stations from here', fn: () => setPin(lat, lon) },
    {
      label: `🚓 Drive here from ${curFromLabel}`,
      disabled: !validFrom,
      fn: async () => {
        const saved = curFrom;
        await setPin(lat, lon);
        document.getElementById('routeFrom').value = saved;
        document.getElementById('routeTo').value = `pin:${lat},${lon}`;
        startDrive();
      },
    },
    {
      label: `📋 Copy coordinates (${lat.toFixed(5)}, ${lon.toFixed(5)})`,
      fn: () => { navigator.clipboard.writeText(`${lat.toFixed(5)}, ${lon.toFixed(5)}`); },
    },
  ]);
}

// Boundary Import
let pendingBoundaryData = null;

async function previewBoundaryFiles() {
  const inp = document.getElementById('boundaryFilesInput');
  if (!inp.files || !inp.files.length) {
    alert('Choose one or more boundary files first.');
    return;
  }
  const fd = new FormData();
  for (const f of inp.files) fd.append('files', f);
  try {
    const res = await apiFetch('/api/map/boundaries/preview/', { method: 'POST', body: fd });
    pendingBoundaryData = res;
    const opts = '<option value="">(skip)</option>' + res.police_stations.map(p => `<option value="${p.id}">${p.name}</option>`).join('');
    let html = `<table class="data-table"><thead><tr><th>Name in file</th><th>Police station</th></tr></thead><tbody>`;
    res.items.forEach(it => {
      html += `<tr><td>${it.file_name}</td><td><select class="bnd-match" data-idx="${it.index}">${opts}</select></td></tr>`;
    });
    html += `</tbody></table>`;
    document.getElementById('boundaryMatchTable').innerHTML = html;
    res.items.forEach(it => {
      const sel = document.querySelector(`.bnd-match[data-idx="${it.index}"]`);
      if (sel && it.matched_unit_id) sel.value = String(it.matched_unit_id);
    });
    document.getElementById('boundaryPreviewArea').style.display = 'block';
  } catch (e) {
    alert(e.message);
  }
}

async function saveImportedBoundaries() {
  const src = (document.getElementById('boundarySourceInput').value || '').trim();
  if (!src) {
    alert('Please record the source / authority of these boundaries.');
    return;
  }
  const assignments = Array.from(document.querySelectorAll('.bnd-match')).map(sel => ({
    index: Number(sel.dataset.idx),
    unit_id: sel.value ? Number(sel.value) : null,
  }));
  try {
    const res = await apiFetch('/api/map/boundaries/save/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source: src, assignments }),
    });
    closeModal('boundaryModal');
    await loadMapState();
    document.getElementById('chkAreas').checked = true;
    renderAreas();
    alert(`${res.count} police-station boundaries saved.`);
  } catch (e) {
    alert(e.message);
  }
}

async function deleteAllBoundaries() {
  if (!confirm('Remove all imported police-station boundaries from the map?')) return;
  try {
    await apiFetch('/api/map/boundaries/delete/', { method: 'POST' });
    await loadMapState();
    document.getElementById('chkAreas').checked = false;
    renderAreas();
    closeModal('boundaryModal');
  } catch (e) {
    alert(e.message);
  }
}
