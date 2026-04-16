#!/usr/bin/env python3
"""
shapefile_to_html.py
Usage:
    python shapefile_to_html.py <shapefile_directory> [--output output.html]

Reads all .shp files in the given directory (and sub-directories),
reprojects them to WGS-84, and writes a single self-contained HTML file with:
  - Multiple switchable base maps (CARTO, OSM, Google, Topo, Esri)
  - Overlay layer toggles (one per shapefile)
  - Draw tools: polygon, polyline, rectangle, marker
  - Area & distance measurement (Turf.js)
  - Elevation lookup at any point or along a drawn line (Open-Meteo API)
  - Download drawn features as GeoJSON, KML, or WKT

Dependencies:
    pip install geopandas
"""

import argparse
import sys
from pathlib import Path

try:
    import geopandas as gpd
except ImportError:
    sys.exit("geopandas is required.  Install with:  pip install geopandas")

COLOURS = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#bfef45", "#fabed4", "#469990",
    "#dcbeff", "#9a6324", "#fffac8", "#800000", "#aaffc3",
]


def find_shapefiles(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.shp"))


def load_layer(shp_path: Path) -> dict:
    gdf = gpd.read_file(shp_path)
    if gdf.crs is None:
        print(f"  [warn] {shp_path.name}: no CRS defined, assuming EPSG:4326")
    elif gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    geojson_str = gdf.to_json()
    geom_type = gdf.geometry.geom_type.iloc[0] if not gdf.empty else "Unknown"
    return {"name": shp_path.stem, "geojson": geojson_str, "geometry_type": geom_type}


def build_html(layers: list[dict], output_path: Path) -> None:

    # ── embed GeoJSON data ────────────────────────────────────────────────────
    layer_data_js = "\n  ".join(
        f"const layerData_{i} = {l['geojson']};"
        for i, l in enumerate(layers)
    )

    # ── build Leaflet overlay layer inits ─────────────────────────────────────
    layer_inits = []
    for i, layer in enumerate(layers):
        colour = COLOURS[i % len(COLOURS)]
        geom = layer["geometry_type"].lower()
        if "point" in geom:
            layer_inits.append(
                f"const lyr_{i} = L.geoJSON(layerData_{i}, {{"
                f"  pointToLayer: (f,ll) => L.circleMarker(ll, {{"
                f"    radius:6, fillColor:'{colour}', color:'#fff', weight:1, fillOpacity:0.85"
                f"  }}), onEachFeature"
                f"}}).addTo(map);"
            )
        else:
            layer_inits.append(
                f"const lyr_{i} = L.geoJSON(layerData_{i}, {{"
                f"  style: () => ({{color:'{colour}', weight:2.5, opacity:0.9,"
                f"    fillColor:'{colour}', fillOpacity:0.25}}), onEachFeature"
                f"}}).addTo(map);"
            )
    layer_init_js  = "\n  ".join(layer_inits)
    layer_vars_arr = ", ".join(f"lyr_{i}" for i in range(len(layers)))

    # ── base-layer radio items ────────────────────────────────────────────────
    base_layers = [
        ("carto-light",   "CARTO Light",        True),
        ("carto-dark",    "CARTO Dark",          False),
        ("osm",           "OpenStreetMap",       False),
        ("google-hybrid", "Google Hybrid",       False),
        ("google-sat",    "Google Satellite",    False),
        ("google-streets","Google Streets",      False),
        ("topo",          "OpenTopoMap",         False),
        ("esri-imagery",  "Esri World Imagery",  False),
        ("esri-topo",     "Esri World Topo",     False),
    ]
    base_radio_html = "\n      ".join(
        f'<li><label><input type="radio" name="basemap" value="{k}"'
        f'{" checked" if default else ""} onchange="switchBase(this.value)">'
        f'<span class="base-icon"></span>{label}</label></li>'
        for k, label, default in base_layers
    )

    # ── overlay checkbox items ────────────────────────────────────────────────
    overlay_html = "\n      ".join(
        f'<li><label>'
        f'<input type="checkbox" checked data-layer="{i}" onchange="toggleLayer(this)">'
        f'<span class="swatch" style="background:{COLOURS[i % len(COLOURS)]}"></span>'
        f'{layer["name"].replace(chr(34), "&quot;")}'
        f'</label></li>'
        for i, layer in enumerate(layers)
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Shapefile Viewer</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<link rel="stylesheet" href="https://unpkg.com/leaflet-draw@1.0.4/dist/leaflet.draw.css"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{display:flex;height:100vh;font-family:'Segoe UI',Arial,sans-serif;font-size:13px;background:#0d1b2a;color:#d0dde8}}

/* ── sidebar ── */
#sidebar{{width:250px;min-width:200px;background:#112233;display:flex;flex-direction:column;box-shadow:3px 0 12px rgba(0,0,0,.6);z-index:1000}}
#sb-head{{padding:13px 14px 10px;background:#0a1f35;border-bottom:1px solid #0d2a42;flex-shrink:0}}
#sb-head h2{{font-size:14px;font-weight:700;letter-spacing:.05em;color:#7ecfff}}
#sb-head p{{font-size:10px;color:#5a8aaa;margin-top:2px}}
#sb-body{{overflow-y:auto;flex:1}}
#sb-foot{{padding:8px 13px;font-size:10px;color:#3a6080;border-top:1px solid #1a3050;flex-shrink:0}}

/* ── section headers ── */
.sec{{padding:6px 13px 4px;font-size:10px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:#4a7a9a;background:#0d1b2a;border-bottom:1px solid #1a3050;display:flex;align-items:center;justify-content:space-between}}
.sec button{{font-size:10px;background:#1a3a55;border:none;color:#7ecfff;padding:2px 7px;border-radius:3px;cursor:pointer}}
.sec button:hover{{background:#2a5a7a}}

/* ── list rows ── */
ul.row-list{{list-style:none;padding:3px 0;border-bottom:2px solid #091525}}
ul.row-list li{{padding:5px 13px;border-bottom:1px solid #162840}}
ul.row-list li:last-child{{border-bottom:none}}
ul.row-list li:hover{{background:#162840}}
ul.row-list label{{display:flex;align-items:center;gap:7px;cursor:pointer;user-select:none}}
ul.row-list input[type=checkbox],ul.row-list input[type=radio]{{accent-color:#4da6d8;width:13px;height:13px;cursor:pointer;flex-shrink:0}}
.swatch{{display:inline-block;width:10px;height:10px;border-radius:50%;border:1px solid rgba(255,255,255,.3);flex-shrink:0}}
.base-icon{{display:inline-block;width:10px;height:10px;border-radius:2px;background:linear-gradient(135deg,#4da6d8 50%,#1a5a7a 50%);flex-shrink:0}}

/* ── tool buttons ── */
.tool-grid{{display:grid;grid-template-columns:1fr 1fr;gap:5px;padding:8px 10px;border-bottom:2px solid #091525}}
.tool-btn{{display:flex;flex-direction:column;align-items:center;gap:3px;padding:7px 4px;background:#162840;border:1px solid #1e3a55;border-radius:5px;cursor:pointer;color:#a0c4dd;font-size:10px;transition:all .15s;user-select:none}}
.tool-btn:hover{{background:#1e3a55;color:#7ecfff}}
.tool-btn.active{{background:#0d4070;border-color:#4da6d8;color:#7ecfff;box-shadow:0 0 6px rgba(77,166,216,.4)}}
.tool-btn .icon{{font-size:18px;line-height:1}}

/* ── measurement display ── */
.meas-block{{padding:8px 13px;border-bottom:2px solid #091525}}
.meas-row{{display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid #162840;font-size:11px}}
.meas-row:last-child{{border-bottom:none}}
.meas-label{{color:#5a8aaa}}
.meas-value{{color:#a8e4ff;font-weight:600;text-align:right}}

/* ── drawn features ── */
#drawn-list{{list-style:none;padding:0;border-bottom:2px solid #091525}}
.drawn-item{{padding:7px 10px;border-bottom:1px solid #162840}}
.drawn-item:hover{{background:#162840}}
.drawn-hdr{{display:flex;align-items:center;gap:6px;margin-bottom:4px}}
.drawn-hdr .dtype{{font-weight:700;color:#a8d8f0;font-size:11px;flex:1}}
.drawn-hdr .dstats{{font-size:10px;color:#7aa8c0}}
.drawn-hdr .d-del{{margin-left:auto;background:none;border:none;color:#5a7a9a;cursor:pointer;font-size:13px;line-height:1;padding:0 2px}}
.drawn-hdr .d-del:hover{{color:#e6194b}}
.dl-row{{display:flex;gap:4px;flex-wrap:wrap}}
.dl-btn{{font-size:10px;padding:3px 8px;border:1px solid #2a5070;background:#162840;color:#7ecfff;border-radius:3px;cursor:pointer;transition:background .12s}}
.dl-btn:hover{{background:#1e4a6a}}
.dl-all-row{{padding:8px 10px;display:flex;gap:6px;flex-wrap:wrap;border-bottom:2px solid #091525}}
.dl-all-btn{{flex:1;padding:6px;border:1px solid #2a5070;background:#0d3050;color:#7ecfff;border-radius:4px;cursor:pointer;font-size:11px;text-align:center;transition:background .12s}}
.dl-all-btn:hover{{background:#1a4a6a}}
.empty-hint{{padding:10px 13px;font-size:11px;color:#3a6080;font-style:italic}}

/* ── map ── */
#map{{flex:1}}

/* ── popup ── */
.leaflet-popup-content{{max-height:260px;overflow-y:auto;min-width:180px}}
.popup-table{{border-collapse:collapse;width:100%;font-size:12px}}
.popup-table tr:nth-child(even){{background:#f0f4f8}}
.popup-table td{{padding:3px 6px;border:1px solid #ddd;vertical-align:top}}
.popup-table td:first-child{{font-weight:600;white-space:nowrap;color:#333}}
.popup-meas{{font-size:12px;line-height:1.7;padding:2px 0}}
.popup-meas b{{color:#0a5a8a}}

/* ── elevation badge (click mode) ── */
.elev-badge{{background:#0d3050;border:2px solid #4da6d8;color:#7ecfff;border-radius:4px;padding:2px 6px;font-size:11px;font-weight:700;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.5)}}

/* ── Leaflet draw toolbar tweaks ── */
.leaflet-draw-toolbar a{{background-color:#112233 !important;border-color:#1e3a55 !important}}
.leaflet-draw-toolbar a:hover{{background-color:#1e3a55 !important}}
</style>
</head>
<body>

<div id="sidebar">
  <div id="sb-head">
    <h2>Shapefile Viewer</h2>
    <p>{len(layers)} overlay layer(s) loaded</p>
  </div>

  <div id="sb-body">

    <!-- BASE MAP -->
    <div class="sec">Base Map</div>
    <ul class="row-list">
      {base_radio_html}
    </ul>

    <!-- OVERLAY LAYERS -->
    <div class="sec">Overlay Layers</div>
    <ul class="row-list">
      {overlay_html}
    </ul>

    <!-- TOOLS -->
    <div class="sec">Tools</div>
    <div class="tool-grid">
      <div class="tool-btn" id="btn-elev" onclick="toggleElevMode()">
        <span class="icon">&#x1F4CD;</span>Elevation
      </div>
      <div class="tool-btn" id="btn-clear-elev" onclick="clearElevMarkers()" title="Clear elevation markers">
        <span class="icon">&#x1F9F9;</span>Clear Pins
      </div>
    </div>

    <!-- MEASUREMENTS -->
    <div class="sec">Last Measurement</div>
    <div class="meas-block">
      <div class="meas-row"><span class="meas-label">Area</span><span class="meas-value" id="m-area">—</span></div>
      <div class="meas-row"><span class="meas-label">Perimeter / Length</span><span class="meas-value" id="m-dist">—</span></div>
      <div class="meas-row"><span class="meas-label">Elevation (click)</span><span class="meas-value" id="m-elev">—</span></div>
      <div class="meas-row"><span class="meas-label">Elev min / max</span><span class="meas-value" id="m-elev-range">—</span></div>
    </div>

    <!-- DRAWN FEATURES -->
    <div class="sec">
      Drawn Features
      <button onclick="clearAllDrawn()">Clear All</button>
    </div>
    <ul id="drawn-list">
      <li class="empty-hint" id="drawn-empty">Use the draw tools on the map &#x2197;</li>
    </ul>
    <div class="dl-all-row">
      <div class="dl-all-btn" onclick="downloadAllGeoJSON()">&#x2B07; All GeoJSON</div>
      <div class="dl-all-btn" onclick="downloadAllKML()">&#x2B07; All KML</div>
    </div>

  </div><!-- /sb-body -->
  <div id="sb-foot">GeoJSON/KML open in QGIS &bull; WKT for PostGIS/SQL</div>
</div><!-- /sidebar -->

<div id="map"></div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet-draw@1.0.4/dist/leaflet.draw.js"></script>
<script src="https://unpkg.com/@turf/turf@6/turf.min.js"></script>

<script>
// ═══════════════════════════════════════════════════════════════════════════
//  EMBEDDED GEOJSON DATA
// ═══════════════════════════════════════════════════════════════════════════
{layer_data_js}

// ═══════════════════════════════════════════════════════════════════════════
//  BASE TILE LAYERS
// ═══════════════════════════════════════════════════════════════════════════
const baseTiles = {{
  "carto-light":    L.tileLayer('https://{{s}}.basemaps.cartocdn.com/light_all/{{z}}/{{x}}/{{y}}{{r}}.png',
    {{ maxZoom:20, subdomains:'abcd', attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a> &copy; <a href="https://carto.com/attributions">CARTO</a>' }}),
  "carto-dark":     L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png',
    {{ maxZoom:20, subdomains:'abcd', attribution:'&copy; OSM &copy; CARTO' }}),
  "osm":            L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',
    {{ maxZoom:19, attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }}),
  "google-hybrid":  L.tileLayer('https://mt{{s}}.google.com/vt/lyrs=y&x={{x}}&y={{y}}&z={{z}}',
    {{ maxZoom:20, subdomains:'0123', attribution:'&copy; Google Maps' }}),
  "google-sat":     L.tileLayer('https://mt{{s}}.google.com/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}',
    {{ maxZoom:20, subdomains:'0123', attribution:'&copy; Google Maps' }}),
  "google-streets": L.tileLayer('https://mt{{s}}.google.com/vt/lyrs=m&x={{x}}&y={{y}}&z={{z}}',
    {{ maxZoom:20, subdomains:'0123', attribution:'&copy; Google Maps' }}),
  "topo":           L.tileLayer('https://{{s}}.tile.opentopomap.org/{{z}}/{{x}}/{{y}}.png',
    {{ maxZoom:17, attribution:'&copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)' }}),
  "esri-imagery":   L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}',
    {{ maxZoom:20, attribution:'Tiles &copy; Esri' }}),
  "esri-topo":      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{{z}}/{{y}}/{{x}}',
    {{ maxZoom:20, attribution:'Tiles &copy; Esri' }}),
}};

// ═══════════════════════════════════════════════════════════════════════════
//  MAP INITIALISATION
// ═══════════════════════════════════════════════════════════════════════════
const map = L.map('map', {{
  zoomControl: false,
  layers: [baseTiles["carto-light"]]
}});
L.control.zoom({{ position:'bottomright' }}).addTo(map);

// ── drawn items layer ──────────────────────────────────────────────────────
const drawnItems = new L.FeatureGroup().addTo(map);

// ── draw control ───────────────────────────────────────────────────────────
const drawControl = new L.Control.Draw({{
  position: 'topright',
  draw: {{
    polygon:   {{ showArea:true,   shapeOptions:{{ color:'#ff8c42', weight:2.5 }} }},
    polyline:  {{ showLength:true, shapeOptions:{{ color:'#ff8c42', weight:2.5 }} }},
    rectangle: {{ showArea:true,   shapeOptions:{{ color:'#ff8c42', weight:2.5 }} }},
    circle:    {{ shapeOptions:{{ color:'#ff8c42' }} }},
    marker:    true,
    circlemarker: false
  }},
  edit: {{ featureGroup: drawnItems, edit: true, remove: true }}
}});
map.addControl(drawControl);

// ═══════════════════════════════════════════════════════════════════════════
//  POPUP HELPER (overlay shapefiles)
// ═══════════════════════════════════════════════════════════════════════════
function onEachFeature(feature, layer) {{
  if (!feature.properties) return;
  const rows = Object.entries(feature.properties)
    .filter(([,v]) => v !== null && v !== '')
    .map(([k,v]) => `<tr><td>${{k}}</td><td>${{v}}</td></tr>`)
    .join('');
  if (rows) layer.bindPopup(`<table class="popup-table">${{rows}}</table>`, {{maxWidth:320}});
}}

// ═══════════════════════════════════════════════════════════════════════════
//  OVERLAY LAYERS (shapefiles)
// ═══════════════════════════════════════════════════════════════════════════
{layer_init_js}
const allLayers = [{layer_vars_arr}];

const group = L.featureGroup(allLayers);
if (group.getLayers().length) {{
  try {{ map.fitBounds(group.getBounds().pad(0.05)); }} catch(e) {{ map.setView([0,0],2); }}
}} else {{ map.setView([0,0],2); }}

// ═══════════════════════════════════════════════════════════════════════════
//  BASE LAYER SWITCHER
// ═══════════════════════════════════════════════════════════════════════════
function switchBase(key) {{
  Object.values(baseTiles).forEach(t => map.removeLayer(t));
  baseTiles[key].addTo(map);
  allLayers.forEach(l => {{ if (map.hasLayer(l)) l.bringToFront(); }});
  drawnItems.bringToFront();
}}

// ═══════════════════════════════════════════════════════════════════════════
//  OVERLAY TOGGLE
// ═══════════════════════════════════════════════════════════════════════════
function toggleLayer(cb) {{
  const lyr = allLayers[parseInt(cb.dataset.layer)];
  if (cb.checked) {{ map.addLayer(lyr); lyr.bringToFront(); }}
  else map.removeLayer(lyr);
}}

// ═══════════════════════════════════════════════════════════════════════════
//  MEASUREMENT HELPERS
// ═══════════════════════════════════════════════════════════════════════════
function fmtArea(sqm) {{
  if (sqm >= 1e6)  return (sqm/1e6).toFixed(4) + ' km²';
  if (sqm >= 1e4)  return (sqm/1e4).toFixed(3) + ' ha';
  return sqm.toFixed(1) + ' m²';
}}
function fmtDist(m) {{
  return m >= 1000 ? (m/1000).toFixed(3) + ' km' : m.toFixed(1) + ' m';
}}

// ═══════════════════════════════════════════════════════════════════════════
//  ELEVATION (Open-Meteo — free, no API key)
// ═══════════════════════════════════════════════════════════════════════════
async function fetchElev(lat, lng) {{
  try {{
    const r = await fetch(`https://api.open-meteo.com/v1/elevation?latitude=${{lat}}&longitude=${{lng}}`);
    const d = await r.json();
    return d.elevation[0];
  }} catch(e) {{ return null; }}
}}

async function fetchLineElev(latlngs) {{
  // flatten multi-segment lines, sample up to 100 points
  const flat = latlngs.flat ? latlngs.flat(Infinity) : latlngs;
  const step = Math.max(1, Math.floor(flat.length / 100));
  const pts  = flat.filter((_,i) => i % step === 0);
  if (!pts.length) return null;
  const lats = pts.map(p => p.lat).join(',');
  const lngs = pts.map(p => p.lng).join(',');
  try {{
    const r = await fetch(`https://api.open-meteo.com/v1/elevation?latitude=${{lats}}&longitude=${{lngs}}`);
    const d = await r.json();
    const e = d.elevation;
    let gain = 0, loss = 0;
    for (let i=1;i<e.length;i++) {{
      const diff = e[i]-e[i-1];
      if (diff>0) gain+=diff; else loss+=Math.abs(diff);
    }}
    return {{ min:Math.min(...e).toFixed(1), max:Math.max(...e).toFixed(1),
              gain:gain.toFixed(1), loss:loss.toFixed(1) }};
  }} catch(e) {{ return null; }}
}}

// ═══════════════════════════════════════════════════════════════════════════
//  ELEVATION CLICK TOOL
// ═══════════════════════════════════════════════════════════════════════════
let elevMode = false;
const elevMarkers = [];

function toggleElevMode() {{
  elevMode = !elevMode;
  document.getElementById('btn-elev').classList.toggle('active', elevMode);
  map.getContainer().style.cursor = elevMode ? 'crosshair' : '';
}}

function clearElevMarkers() {{
  elevMarkers.forEach(m => map.removeLayer(m));
  elevMarkers.length = 0;
  document.getElementById('m-elev').textContent = '—';
}}

map.on('click', async function(e) {{
  if (!elevMode) return;
  const {{lat, lng}} = e.latlng;
  const elev = await fetchElev(lat, lng);
  const label = elev !== null ? elev + ' m' : 'N/A';
  document.getElementById('m-elev').textContent = label;
  const m = L.marker([lat, lng], {{
    icon: L.divIcon({{
      className: '',
      html: `<div class="elev-badge">${{label}}</div>`,
      iconAnchor: [0, 0]
    }})
  }}).addTo(map);
  m.bindPopup(`<b>Elevation</b><br>${{label}}<br><small>${{lat.toFixed(5)}}, ${{lng.toFixed(5)}}</small>`);
  elevMarkers.push(m);
}});

// ═══════════════════════════════════════════════════════════════════════════
//  DRAW EVENT HANDLERS
// ═══════════════════════════════════════════════════════════════════════════
let drawnCounter = 0;
const drawnMap = new Map();   // id → {{ layer, type }}

map.on(L.Draw.Event.CREATED, async function(e) {{
  const layer = e.layer;
  const type  = e.layerType;
  drawnItems.addLayer(layer);
  drawnItems.bringToFront();

  const id = drawnCounter++;
  layer._drawId = id;

  let statsHtml = '';
  let areaStr = '—', distStr = '—', elevRange = '—';

  if (type === 'polygon' || type === 'rectangle') {{
    const gj   = layer.toGeoJSON();
    const sqm  = turf.area(gj);
    const perim = turf.length(turf.polygonToLine(gj), {{units:'meters'}});
    areaStr = fmtArea(sqm);
    distStr = fmtDist(perim) + ' (perimeter)';
    statsHtml = `<span class="popup-meas"><b>Area:</b> ${{areaStr}}<br><b>Perimeter:</b> ${{fmtDist(perim)}}</span>`;
    document.getElementById('m-area').textContent = areaStr;
    document.getElementById('m-dist').textContent = fmtDist(perim);
    // elevation at centroid
    const c = turf.centroid(gj).geometry.coordinates;
    const elev = await fetchElev(c[1], c[0]);
    if (elev !== null) {{
      statsHtml += `<br><span class="popup-meas"><b>Centroid elev:</b> ${{elev}} m</span>`;
      elevRange = elev + ' m (centroid)';
      document.getElementById('m-elev-range').textContent = elevRange;
    }}
  }} else if (type === 'polyline') {{
    const gj  = layer.toGeoJSON();
    const len = turf.length(gj, {{units:'meters'}});
    distStr   = fmtDist(len);
    statsHtml = `<span class="popup-meas"><b>Length:</b> ${{distStr}}</span>`;
    document.getElementById('m-dist').textContent = distStr;
    document.getElementById('m-area').textContent = '—';
    const ei = await fetchLineElev(layer.getLatLngs());
    if (ei) {{
      elevRange = `${{ei.min}} – ${{ei.max}} m`;
      statsHtml += `<br><span class="popup-meas"><b>Elev range:</b> ${{ei.min}} – ${{ei.max}} m<br>`
                 + `<b>Ascent:</b> +${{ei.gain}} m &nbsp;<b>Descent:</b> -${{ei.loss}} m</span>`;
      document.getElementById('m-elev-range').textContent = elevRange;
    }}
  }} else if (type === 'marker') {{
    const {{lat, lng}} = layer.getLatLng();
    const elev = await fetchElev(lat, lng);
    if (elev !== null) {{
      statsHtml  = `<span class="popup-meas"><b>Elevation:</b> ${{elev}} m</span>`;
      elevRange  = elev + ' m';
      document.getElementById('m-elev').textContent = elev + ' m';
      document.getElementById('m-elev-range').textContent = elevRange;
    }}
  }} else if (type === 'circle') {{
    const r   = layer.getRadius();
    const sqm = Math.PI * r * r;
    areaStr   = fmtArea(sqm);
    distStr   = fmtDist(2 * Math.PI * r) + ' (circumference)';
    statsHtml = `<span class="popup-meas"><b>Radius:</b> ${{fmtDist(r)}}<br><b>Area:</b> ${{areaStr}}</span>`;
    document.getElementById('m-area').textContent = areaStr;
    document.getElementById('m-dist').textContent = distStr;
  }}

  if (statsHtml) layer.bindPopup(statsHtml, {{maxWidth:280}}).openPopup();

  drawnMap.set(id, {{layer, type}});
  addDrawnItem(id, type, areaStr, distStr, elevRange);
}});

map.on(L.Draw.Event.DELETED, function(e) {{
  e.layers.eachLayer(function(layer) {{
    if (layer._drawId !== undefined) {{
      drawnMap.delete(layer._drawId);
      document.getElementById(`di-${{layer._drawId}}`)?.remove();
    }}
  }});
  if (!drawnMap.size) document.getElementById('drawn-empty').style.display='';
}});

map.on(L.Draw.Event.EDITED, function(e) {{
  // re-calc would require async; just mark as edited
  e.layers.eachLayer(function(layer) {{
    const el = document.getElementById(`di-${{layer._drawId}}`);
    if (el) el.querySelector('.dtype').textContent += ' (edited)';
  }});
}});

// ═══════════════════════════════════════════════════════════════════════════
//  DRAWN FEATURES SIDEBAR LIST
// ═══════════════════════════════════════════════════════════════════════════
const typeLabel = {{ polygon:'Polygon', polyline:'Polyline', rectangle:'Rectangle',
                     marker:'Marker', circle:'Circle' }};
const typeIcon  = {{ polygon:'⬡', polyline:'〰', rectangle:'▭', marker:'📍', circle:'◯' }};

function addDrawnItem(id, type, areaStr, distStr, elevRange) {{
  document.getElementById('drawn-empty').style.display = 'none';
  const li = document.createElement('li');
  li.className = 'drawn-item';
  li.id = `di-${{id}}`;

  const stats = [areaStr!=='—'?`Area: ${{areaStr}}`:'', distStr!=='—'?distStr:'', elevRange!=='—'?`Elev: ${{elevRange}}`:'']
                 .filter(Boolean).join(' · ') || 'No measurements';

  li.innerHTML = `
    <div class="drawn-hdr">
      <span class="dtype">${{typeIcon[type]||'◈'}} ${{typeLabel[type]||type}}</span>
      <span class="dstats">${{stats}}</span>
      <button class="d-del" onclick="removeDrawnItem(${{id}})" title="Remove">✕</button>
    </div>
    <div class="dl-row">
      <button class="dl-btn" onclick="dlGeoJSON(${{id}})">GeoJSON</button>
      <button class="dl-btn" onclick="dlKML(${{id}})">KML</button>
      <button class="dl-btn" onclick="dlWKT(${{id}})">WKT</button>
    </div>`;
  document.getElementById('drawn-list').appendChild(li);
}}

function removeDrawnItem(id) {{
  const entry = drawnMap.get(id);
  if (entry) {{ drawnItems.removeLayer(entry.layer); drawnMap.delete(id); }}
  document.getElementById(`di-${{id}}`)?.remove();
  if (!drawnMap.size) document.getElementById('drawn-empty').style.display = '';
}}

function clearAllDrawn() {{
  drawnItems.clearLayers();
  drawnMap.clear();
  document.getElementById('drawn-list').querySelectorAll('.drawn-item').forEach(el=>el.remove());
  document.getElementById('drawn-empty').style.display = '';
}}

// ═══════════════════════════════════════════════════════════════════════════
//  DOWNLOAD HELPERS
// ═══════════════════════════════════════════════════════════════════════════
function saveFile(content, filename, mime) {{
  const blob = new Blob([content], {{type: mime}});
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}}

// ── single feature downloads ───────────────────────────────────────────────
function dlGeoJSON(id) {{
  const {{layer}} = drawnMap.get(id);
  saveFile(JSON.stringify(layer.toGeoJSON(), null, 2), `feature_${{id}}.geojson`, 'application/geo+json');
}}
function dlKML(id) {{
  const {{layer}} = drawnMap.get(id);
  saveFile(geojsonToKML(layer.toGeoJSON()), `feature_${{id}}.kml`, 'application/vnd.google-earth.kml+xml');
}}
function dlWKT(id) {{
  const {{layer}} = drawnMap.get(id);
  saveFile(geojsonToWKT(layer.toGeoJSON().geometry), `feature_${{id}}.wkt`, 'text/plain');
}}

// ── all features downloads ─────────────────────────────────────────────────
function downloadAllGeoJSON() {{
  if (!drawnMap.size) return alert('No drawn features yet.');
  const fc = drawnItems.toGeoJSON();
  saveFile(JSON.stringify(fc, null, 2), 'drawn_features.geojson', 'application/geo+json');
}}
function downloadAllKML() {{
  if (!drawnMap.size) return alert('No drawn features yet.');
  const fc = drawnItems.toGeoJSON();
  saveFile(geojsonToKML(fc), 'drawn_features.kml', 'application/vnd.google-earth.kml+xml');
}}

// ═══════════════════════════════════════════════════════════════════════════
//  GeoJSON → KML CONVERTER
// ═══════════════════════════════════════════════════════════════════════════
function geojsonToKML(gj) {{
  const features = gj.type === 'FeatureCollection' ? gj.features : [gj];
  const placemarks = features.map((f, i) => {{
    const name  = (f.properties && (f.properties.name || f.properties.NAME)) || `Feature ${{i+1}}`;
    const desc  = f.properties ? Object.entries(f.properties)
                    .filter(([,v]) => v!==null && v!=='')
                    .map(([k,v]) => `${{k}}: ${{v}}`).join('&#10;') : '';
    const geom  = f.geometry || f;
    let gKML = '';

    if (geom.type === 'Point') {{
      const [x,y,z] = geom.coordinates;
      gKML = `<Point><coordinates>${{x}},${{y}},${{z||0}}</coordinates></Point>`;

    }} else if (geom.type === 'LineString') {{
      const c = geom.coordinates.map(([x,y,z]) => `${{x}},${{y}},${{z||0}}`).join(' ');
      gKML = `<LineString><tessellate>1</tessellate><coordinates>${{c}}</coordinates></LineString>`;

    }} else if (geom.type === 'Polygon') {{
      const outer = geom.coordinates[0].map(([x,y,z]) => `${{x}},${{y}},${{z||0}}`).join(' ');
      const holes = geom.coordinates.slice(1).map(ring => {{
        const c = ring.map(([x,y,z]) => `${{x}},${{y}},${{z||0}}`).join(' ');
        return `<innerBoundaryIs><LinearRing><coordinates>${{c}}</coordinates></LinearRing></innerBoundaryIs>`;
      }}).join('');
      gKML = `<Polygon><outerBoundaryIs><LinearRing><coordinates>${{outer}}</coordinates></LinearRing></outerBoundaryIs>${{holes}}</Polygon>`;

    }} else if (geom.type === 'MultiPolygon') {{
      const polys = geom.coordinates.map(poly => {{
        const outer = poly[0].map(([x,y,z]) => `${{x}},${{y}},${{z||0}}`).join(' ');
        return `<Polygon><outerBoundaryIs><LinearRing><coordinates>${{outer}}</coordinates></LinearRing></outerBoundaryIs></Polygon>`;
      }}).join('');
      gKML = `<MultiGeometry>${{polys}}</MultiGeometry>`;
    }}

    return `  <Placemark>
    <name>${{name}}</name>
    <description>${{desc}}</description>
    ${{gKML}}
  </Placemark>`;
  }}).join('');

  return `<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
<name>Drawn Features</name>
${{placemarks}}
</Document>
</kml>`;
}}

// ═══════════════════════════════════════════════════════════════════════════
//  GeoJSON → WKT CONVERTER
// ═══════════════════════════════════════════════════════════════════════════
function coordsToWKT(coords) {{
  return coords.map(([x,y]) => `${{x}} ${{y}}`).join(', ');
}}
function geojsonToWKT(geom) {{
  if (!geom) return '';
  switch (geom.type) {{
    case 'Point':
      return `POINT (${{geom.coordinates[0]}} ${{geom.coordinates[1]}})`;
    case 'LineString':
      return `LINESTRING (${{coordsToWKT(geom.coordinates)}})`;
    case 'Polygon': {{
      const rings = geom.coordinates.map(r => `(${{coordsToWKT(r)}})`).join(', ');
      return `POLYGON (${{rings}})`;
    }}
    case 'MultiPolygon': {{
      const polys = geom.coordinates.map(p => `(${{p.map(r=>`(${{coordsToWKT(r)}})` ).join(', ')}})`).join(', ');
      return `MULTIPOLYGON (${{polys}})`;
    }}
    case 'MultiLineString': {{
      const lines = geom.coordinates.map(l => `(${{coordsToWKT(l)}})`).join(', ');
      return `MULTILINESTRING (${{lines}})`;
    }}
    default: return JSON.stringify(geom);
  }}
}}
</script>
</body>
</html>
"""

    # write_bytes avoids Windows CRLF translation which would break JS string literals
    output_path.write_bytes(html.encode("utf-8"))
    print(f"\nHTML written to: {output_path.resolve()}")


# ═══════════════════════════════════════════════════════════════════════════
#  CLI ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(
        description="Convert all shapefiles in a directory to a single interactive HTML map."
    )
    parser.add_argument(
        "directory",
        help="Path to the folder containing .shp files (searched recursively)",
    )
    parser.add_argument(
        "--output", "-o",
        default="map_output.html",
        help="Output HTML file path (default: map_output.html)",
    )
    args = parser.parse_args()

    directory = Path(args.directory)
    if not directory.is_dir():
        sys.exit(f"Error: '{directory}' is not a valid directory.")

    print(f"Scanning: {directory.resolve()}")
    shp_files = find_shapefiles(directory)
    if not shp_files:
        sys.exit("No .shp files found.")

    print(f"Found {len(shp_files)} shapefile(s):")
    layers = []
    for shp in shp_files:
        print(f"  Loading  {shp.name} ...", end=" ", flush=True)
        try:
            layer = load_layer(shp)
            layers.append(layer)
            print(f"OK  ({layer['geometry_type']})")
        except Exception as exc:
            print(f"SKIP  ({exc})")

    if not layers:
        sys.exit("No layers could be loaded.")

    build_html(layers, Path(args.output))


if __name__ == "__main__":
    main()
