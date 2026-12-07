// A STAND-IN for the Google Maps JavaScript API, used only by the browser tests (the sandbox has no internet and no
// Google key). It records what the app asks for and lets a test click the map, drag the pin and run address searches.
// It proves the app's wiring (key delivery, loading, pin, info window, picking, search, errors) and nothing about Google.
(function () {
  const markers = [];
  window.__fakeMarkers = markers;
  class LatLng { constructor(a, b) { this._a = a; this._b = b; } lat() { return this._a; } lng() { return this._b; } }
  const ll = (p) => ({ lat: typeof p.lat === "function" ? p.lat() : p.lat, lng: typeof p.lng === "function" ? p.lng() : p.lng });
  class Map {
    constructor(el, o) {
      this.el = el; this._l = {}; this._c = ll(o.center); this._z = o.zoom;
      el.setAttribute("data-fake-map", "1");
      el.setAttribute("data-mapid", o.mapId || "");
      el.setAttribute("data-gesture", o.gestureHandling || "");
      this._sync();
      window.__fakeMap = this;
      el.addEventListener("click", (ev) => {
        const r = el.getBoundingClientRect();
        const lat = this._c.lat + (0.5 - (ev.clientY - r.top) / r.height) * 0.01;
        const lng = this._c.lng + ((ev.clientX - r.left) / r.width - 0.5) * 0.01;
        (this._l.click || []).forEach((f) => f({ latLng: new LatLng(lat, lng) }));
      });
    }
    _sync() { this.el.setAttribute("data-center", JSON.stringify(this._c)); this.el.setAttribute("data-zoom", String(this._z)); }
    addListener(n, f) { (this._l[n] = this._l[n] || []).push(f); }
    panTo(p) { this._c = ll(p); this._sync(); }
    setZoom(z) { this._z = z; this._sync(); }
    getZoom() { return this._z; }
  }
  class InfoWindow {
    setContent(n) { this.node = n; }
    open(o) {
      const el = o.map.el;
      let box = el.querySelector(".fake-info");
      if (!box) { box = document.createElement("div"); box.className = "fake-info"; el.appendChild(box); }
      box.innerHTML = ""; box.appendChild(this.node);
    }
  }
  class Adv {
    constructor(o) {
      this._m = o.map; this._p = o.position; this.title = o.title; this.drag = !!o.gmpDraggable; this._l = {};
      this.el = document.createElement("div"); this.el.className = "fake-marker"; this.el.setAttribute("data-draggable", String(this.drag));
      markers.push(this); this._paint();
    }
    _paint() {
      if (this.el.parentNode) this.el.parentNode.removeChild(this.el);
      if (this._m) { this._m.el.appendChild(this.el); this.el.setAttribute("data-pos", JSON.stringify(ll(this._p))); this.el.style.cssText = "position:absolute;left:50%;top:50%;width:14px;height:14px;background:red;border-radius:50%;pointer-events:none"; }
    }
    get position() { return this._p; } set position(v) { this._p = v; this._paint(); }
    get map() { return this._m; } set map(v) { this._m = v; this._paint(); }
    addListener(n, f) { (this._l[n] = this._l[n] || []).push(f); }
    addEventListener(n, f) { (this._l[n] = this._l[n] || []).push(f); }
  }
  class Geocoder {
    geocode(req, cb) {
      window.__geocodes = (window.__geocodes || []).concat([JSON.stringify(req)]);
      setTimeout(() => {
        if (req.address) {
          if (/nowhere/i.test(req.address)) return cb([], "ZERO_RESULTS");
          if (/denied/i.test(req.address)) return cb(null, "REQUEST_DENIED");
          return cb([{ formatted_address: "Found: " + req.address, place_id: "PLACE-FOUND", geometry: { location: new LatLng(17.7, 74.1) } }], "OK");
        }
        const p = ll(req.location);
        cb([{ formatted_address: "Near " + p.lat.toFixed(4) + "," + p.lng.toFixed(4), place_id: "PLACE-REV" }], "OK");
      }, 5);
    }
  }
  const libs = { maps: { Map, InfoWindow }, marker: { AdvancedMarkerElement: Adv }, geocoding: { Geocoder } };
  window.google = { maps: { importLibrary: (n) => Promise.resolve(libs[n]), LatLng } };
  window.__fakeMapsLoaded = true;
  if (window.__masMapsReady) window.__masMapsReady();
})();
