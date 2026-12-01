import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL(
  '../netbox_otnfaults/static/netbox_otnfaults/js/modes/location_mode.js', import.meta.url,
), 'utf8');

class Bounds {
  points = [];
  extend(point) { this.points.push(Array.from(point)); }
  isEmpty() { return this.points.length === 0; }
}

class Popup {
  setHTML(html) { this.html = html; return this; }
}

class Marker {
  setLngLat(point) { this.point = Array.from(point); return this; }
  setPopup(popup) { this.popup = popup; return this; }
  addTo(map) { map.markers.push(this.point); map.popup = this.popup; return this; }
  togglePopup() {}
}

function openLocationMap(highlightPathData, targetLat = 0, targetLng = 125) {
  const layers = new Map();
  const sources = new Map();
  const map = {
    markers: [],
    on() {},
    getLayer: (id) => layers.get(id),
    fitBounds: (bounds) => { map.bounds = bounds; },
  };
  const mapBase = {
    addGeoJsonSource: (id, data) => sources.set(id, data),
    addLayer: (layer) => layers.set(layer.id, layer),
    setHomeBounds: (bounds) => { mapBase.homeBounds = bounds; },
  };
  const config = {
    mode: 'location', targetLat, targetLng,
    highlightPathData,
    highlightSitesData: [
      { id: 1, lng: 125, lat: 1, color: '#dc3545' },
      { id: 2, lng: 126, lat: 2, color: '#0d6efd' },
    ],
  };
  let plugin;
  runInNewContext(source, {
    window: { initOTNMap: (locationMode) => { plugin = locationMode; } },
    maplibregl: { LngLatBounds: Bounds, Marker, Popup },
  });
  plugin.init({ map, mapBase, config });
  return { plugin, layers, sources, map, mapBase };
}

test('fault map displays valid paths, stations and the GPS marker together', () => {
  const feature = {
    type: 'Feature',
    geometry: { type: 'MultiLineString', coordinates: [[[125, 1], [128, 3]], [[128, 3], [126, 2]]] },
  };
  const { layers, sources, map, mapBase } = openLocationMap({
    type: 'FeatureCollection',
    features: [null, { type: 'Feature', geometry: null }, { type: 'Feature' }, feature],
  });

  assert.deepEqual(Array.from(sources.get('highlight-path').features), [feature]);
  assert.equal(layers.get('highlight-path-layer').layout.visibility, 'visible');
  assert.ok(layers.has('highlight-sites-layer'));
  assert.deepEqual(map.markers, [[125, 0]]);
  assert.ok(map.bounds.points.some(([lng, lat]) => lng === 128 && lat === 3));
  assert.ok(map.bounds.points.some(([lng, lat]) => lng === 125 && lat === 0));
  assert.equal(mapBase.homeBounds, map.bounds);
});

test('missing path geometry leaves the site and GPS markers usable', () => {
  const { plugin, layers, map } = openLocationMap({
    type: 'FeatureCollection', features: [{ type: 'Feature', geometry: null }],
  });

  assert.doesNotThrow(() => plugin._extendBoundsWithGeometry(map.bounds, null));
  assert.equal(layers.has('highlight-path-layer'), false);
  assert.ok(layers.has('highlight-sites-layer'));
  assert.deepEqual(map.markers, [[125, 0]]);
});

test('target popup shows six decimal places and the marker uses the original coordinates', () => {
  const rounded = openLocationMap(null, 44.16000273333333, -125.42230812345677).map;
  assert.match(rounded.popup.html, /44\.160003, -125\.422308<\/div>/);
  assert.deepEqual(rounded.markers, [[-125.42230812345677, 44.16000273333333]]);

  const padded = openLocationMap(null, 0, 125.42).map;
  assert.match(padded.popup.html, /0\.000000, 125\.420000<\/div>/);
});
