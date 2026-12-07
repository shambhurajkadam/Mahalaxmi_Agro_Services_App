// Google Maps for Mahalaxmi Agro Services.
//   ShopMap        interactive map with the shop pin; in "editable" mode the owner clicks or drags the pin,
//                  or searches an address, and the new place is reported back to the page.
//   DirectionsLink a link to Google Maps directions. It uses the visitor's GPS position as the start ONLY when the
//                  browser allows it; otherwise it opens directions to the shop without a start point.
// The Google key is a browser key (restricted to this site's address in Google Cloud). It arrives from the
// server at run time; it is never stored in the app's files. Problems are reported to the page, which then
// shows the plain Google Maps embed so the visitor still sees the shop.
import { useEffect, useRef } from "react";

let loader = null;

function loadMaps(key, lang) {
  if (typeof window === "undefined") return Promise.reject(new Error("no-window"));
  if (window.google && window.google.maps && window.google.maps.importLibrary) return Promise.resolve(window.google.maps);
  if (loader && loader.key === key) return loader.promise;
  const promise = new Promise((resolve, reject) => {
    window.__masMapsReady = () => resolve(window.google.maps);
    // Google calls this when the key is wrong, not allowed for this address, or the API is not switched on.
    const previous = window.gm_authFailure;
    window.gm_authFailure = () => {
      try { window.dispatchEvent(new CustomEvent("mas-maps-auth-failed")); } catch (e) { /* old browser */ }
      if (typeof previous === "function") previous();
    };
    const s = document.createElement("script");
    s.id = "mas-google-maps";
    s.async = true;
    s.src =
      "https://maps.googleapis.com/maps/api/js?key=" + encodeURIComponent(key) +
      "&v=weekly&loading=async&region=IN&language=" + encodeURIComponent(lang || "en") + "&callback=__masMapsReady";
    s.onerror = () => {
      loader = null;
      s.remove();
      reject(new Error("load-failed"));
    };
    document.head.appendChild(s);
    setTimeout(() => reject(new Error("timeout")), 25000); // no effect once it has resolved
  });
  loader = { key, promise };
  return promise;
}

const num = (v) => {
  const n = parseFloat(String(v === undefined || v === null ? "" : v).trim());
  return Number.isFinite(n) ? n : null;
};
const toLL = (p) => (p ? { lat: typeof p.lat === "function" ? p.lat() : p.lat, lng: typeof p.lng === "function" ? p.lng() : p.lng } : null);

export function ShopMap({ apiKey, mapId, lat, lng, name, address, phone, lang, editable, query, queryNonce, ariaLabel, onStatus, onPick }) {
  const host = useRef(null);
  const handlers = useRef({});
  handlers.current = { onStatus, onPick };
  const state = useRef({ map: null, marker: null, info: null, geocoder: null, advanced: false, ready: false });
  const latest = useRef({});
  const report = (s) => { if (handlers.current.onStatus) handlers.current.onStatus(s); };
  const lat0 = num(lat);
  const lng0 = num(lng);
  latest.current = { name, address, phone, editable: !!editable, lat: lat0, lng: lng0 };

  // 1. Load Google Maps and draw the map (again only if the key, style or mode changes).
  useEffect(() => {
    if (!apiKey) { report("nokey"); return undefined; }
    let dead = false;
    const onAuth = () => { if (!dead) report("auth_failed"); };
    window.addEventListener("mas-maps-auth-failed", onAuth);
    const S = state.current;

    const showInfo = () => {
      if (!S.info || !S.marker) return;
      const L = latest.current;
      const box = document.createElement("div");
      box.style.cssText = "font:600 14px/1.4 system-ui,sans-serif;color:#1f2a1f;max-width:240px";
      const title = document.createElement("div");
      title.textContent = L.name || "";
      title.style.cssText = "font-weight:800;font-size:15px;margin-bottom:2px";
      box.appendChild(title);
      if (L.address) { const a = document.createElement("div"); a.textContent = L.address; a.style.fontWeight = "500"; box.appendChild(a); }
      if (L.phone) { const p = document.createElement("div"); p.textContent = L.phone; p.style.fontWeight = "500"; box.appendChild(p); }
      S.info.setContent(box);
      S.info.open({ map: S.map, anchor: S.marker });
    };

    const place = (ll, fromMap) => {
      if (!S.map || !ll) return;
      if (S.marker) {
        if (S.advanced) S.marker.position = ll; else S.marker.setPosition(ll);
      }
      S.map.panTo(ll);
      if (fromMap && handlers.current.onPick) {
        const done = (addr, pid) => handlers.current.onPick(ll.lat.toFixed(6), ll.lng.toFixed(6), addr || "", pid || "");
        if (S.geocoder) {
          S.geocoder.geocode({ location: ll }, (res, status) => {
            if (status === "OK" && res && res[0]) done(res[0].formatted_address, res[0].place_id); else done("", "");
          });
        } else done("", "");
      }
    };
    S.place = place;

    loadMaps(apiKey, lang)
      .then(async (maps) => {
        const { Map, InfoWindow } = await maps.importLibrary("maps");
        let Marker = null;
        try { const m = await maps.importLibrary("marker"); Marker = m.AdvancedMarkerElement || null; } catch (e) { Marker = null; }
        let Geocoder = null;
        try { const g = await maps.importLibrary("geocoding"); Geocoder = g.Geocoder || null; } catch (e) { Geocoder = null; }
        if (dead || !host.current) return;
        const L = latest.current; // the newest values: the pin may have changed while Google Maps was loading
        const hasPin = L.lat !== null && L.lng !== null;
        const center = hasPin ? { lat: L.lat, lng: L.lng } : { lat: 19.7515, lng: 75.7139 }; // Maharashtra, until a pin exists
        const map = new Map(host.current, {
          center,
          zoom: hasPin ? 16 : 6,
          mapId: mapId || "DEMO_MAP_ID",
          gestureHandling: L.editable ? "greedy" : "cooperative",
          mapTypeControl: false,
          streetViewControl: false,
          fullscreenControl: true,
          clickableIcons: false,
        });
        S.map = map;
        S.geocoder = Geocoder ? new Geocoder() : null;
        S.info = new InfoWindow();
        if (Marker) {
          S.advanced = true;
          S.marker = new Marker({ map: hasPin ? map : null, position: center, title: L.name || "", gmpDraggable: L.editable });
        } else {
          S.advanced = false;
          S.marker = new maps.Marker({ map: hasPin ? map : null, position: center, title: L.name || "", draggable: L.editable });
        }
        const click = () => showInfo();
        if (S.advanced) S.marker.addEventListener("gmp-click", click); else S.marker.addListener("click", click);
        if (L.editable) {
          S.marker.addListener("dragend", () => place(toLL(S.advanced ? S.marker.position : S.marker.getPosition()), true));
          map.addListener("click", (e) => {
            if (!e.latLng) return;
            if (S.marker) { if (S.advanced) S.marker.map = map; else S.marker.setMap(map); }
            place(toLL(e.latLng), true);
          });
        }
        S.ready = true;
        report("ready");
      })
      .catch(() => { if (!dead) report("load_failed"); });

    return () => {
      dead = true;
      window.removeEventListener("mas-maps-auth-failed", onAuth);
      const S2 = state.current;
      try { if (S2.marker) { if (S2.advanced) S2.marker.map = null; else S2.marker.setMap(null); } } catch (e) { /* page is closing */ }
      S2.map = null; S2.marker = null; S2.info = null; S2.geocoder = null; S2.ready = false;
      if (host.current) host.current.innerHTML = "";
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiKey, mapId, !!editable]);

  // 2. The pin moved on the page (GPS button, typed numbers, a saved change on another phone).
  useEffect(() => {
    const S = state.current;
    if (!S.ready || !S.map || lat0 === null || lng0 === null) return;
    const ll = { lat: lat0, lng: lng0 };
    if (S.marker) { if (S.advanced) { S.marker.position = ll; S.marker.map = S.map; } else { S.marker.setPosition(ll); S.marker.setMap(S.map); } }
    S.map.panTo(ll);
    if (S.map.getZoom && S.map.getZoom() < 15) S.map.setZoom(16);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lat0, lng0, state.current.ready]);

  // 3. The owner asked to find an address on the map.
  useEffect(() => {
    const S = state.current;
    if (!editable || !queryNonce || !query) return;
    if (!S.ready || !S.geocoder) { report("geocode_error"); return; }
    S.geocoder.geocode({ address: query, region: "IN" }, (res, status) => {
      if (status === "OK" && res && res[0] && res[0].geometry) {
        const ll = toLL(res[0].geometry.location);
        if (S.marker) { if (S.advanced) S.marker.map = S.map; else S.marker.setMap(S.map); }
        if (S.place) S.place(ll, false);
        S.map.setZoom(17);
        if (handlers.current.onPick) handlers.current.onPick(ll.lat.toFixed(6), ll.lng.toFixed(6), res[0].formatted_address || "", res[0].place_id || "");
      } else {
        report(status === "ZERO_RESULTS" ? "geocode_none" : "geocode_error");
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryNonce]);

  return <div ref={host} className="shop-map" role="application" aria-label={ariaLabel || name || "Map"} />;
}

export function DirectionsLink({ href, destination, className, children, onResult, id }) {
  const handlers = useRef({});
  handlers.current = { onResult };

  const click = (event) => {
    // Let a modified click (open in new tab, etc.) behave normally.
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1) return;
    event.preventDefault();
    const note = (m) => { if (handlers.current.onResult) handlers.current.onResult(m); };
    const go = (origin, how) => {
      const url =
        "https://www.google.com/maps/dir/?api=1&destination=" + encodeURIComponent(destination || "") +
        (origin ? "&origin=" + encodeURIComponent(origin) : "") + "&travelmode=driving";
      note(how);
      if (win && !win.closed) { try { win.location.href = url; return; } catch (e) { /* fall through */ } }
      window.location.href = url;
    };
    // Open the tab now (a click is required for that); it is pointed at the route once the position is known.
    let win = null;
    try { win = window.open("about:blank", "_blank"); if (win) win.opener = null; } catch (e) { win = null; }
    if (!navigator.geolocation) { go("", "no_gps"); return; }
    const ask = () =>
      navigator.geolocation.getCurrentPosition(
        (p) => go(p.coords.latitude.toFixed(6) + "," + p.coords.longitude.toFixed(6), "gps"),
        (e) => go("", e && e.code === 1 ? "denied" : "no_gps"),
        { enableHighAccuracy: true, timeout: 9000, maximumAge: 60000 }
      );
    // If the visitor already said "no" in the browser, do not ask again.
    if (navigator.permissions && navigator.permissions.query) {
      navigator.permissions.query({ name: "geolocation" }).then(
        (r) => { if (r.state === "denied") go("", "denied"); else ask(); },
        () => ask()
      );
    } else ask();
  };

  return (
    <a id={id} href={href} className={className} target="_blank" rel="noopener noreferrer" onClick={click}>
      {children}
    </a>
  );
}
