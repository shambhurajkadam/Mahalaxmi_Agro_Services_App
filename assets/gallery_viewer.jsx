// Full-screen photo viewer for the farmer gallery.
// Move: swipe, arrow keys or the buttons. Zoom: pinch, mouse wheel, double-tap / double-click or the + / - buttons.
// Pan: drag while zoomed. Close: Esc, the close button or a tap on the dark background.
import { useCallback, useEffect, useRef, useState } from "react";

const MIN_SCALE = 1;
const MAX_SCALE = 5;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export function GalleryViewer({ items, openId, onClose, labels }) {
  const list = Array.isArray(items) ? items : [];
  const L = labels || {};
  const [currentId, setCurrentId] = useState("");
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const [loaded, setLoaded] = useState(false);
  const viewRef = useRef(view);
  viewRef.current = view;
  const stageRef = useRef(null);
  const imgRef = useRef(null);
  const closeRef = useRef(null);
  const pointers = useRef(new Map());
  const gest = useRef({ dist: 0, scale: 1, view: null, start: null, mid: null, tap: null, moved: false, t: 0 });
  const returnFocus = useRef(null);

  // Open / close from the page.
  useEffect(() => {
    if (openId) {
      returnFocus.current = typeof document !== "undefined" ? document.activeElement : null;
      setCurrentId(openId);
    } else {
      setCurrentId("");
    }
  }, [openId]);

  const index = list.findIndex((it) => it.id === currentId);
  const open = !!currentId && index >= 0;
  const item = open ? list[index] : null;

  // A photo that was removed or hidden while it was open: close instead of showing a stale picture.
  useEffect(() => {
    if (currentId && index < 0 && list.length >= 0) {
      const t = setTimeout(() => { if (onClose) onClose(); }, 0);
      return () => clearTimeout(t);
    }
    return undefined;
  }, [currentId, index, list.length]);

  const reset = useCallback(() => setView({ s: 1, x: 0, y: 0 }), []);
  useEffect(() => { reset(); setLoaded(false); }, [currentId, reset]);

  // Lock the page behind the viewer and put focus on the close button.
  useEffect(() => {
    if (!open) return undefined;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const t = setTimeout(() => { if (closeRef.current) closeRef.current.focus(); }, 30);
    return () => {
      clearTimeout(t);
      document.body.style.overflow = prev;
    };
  }, [open]);

  const close = useCallback(() => {
    if (onClose) onClose();
    const el = returnFocus.current;
    if (el && el.focus) setTimeout(() => { try { el.focus(); } catch (e) { /* element is gone */ } }, 0);
  }, [onClose]);

  const go = useCallback((step) => {
    if (!list.length) return;
    const i = list.findIndex((it) => it.id === currentId);
    const next = list[(i + step + list.length) % list.length];
    if (next) setCurrentId(next.id);
  }, [list, currentId]);

  // Keep the picture inside the screen (never lose it off the edge).
  const bound = useCallback((v) => {
    const st = stageRef.current; const im = imgRef.current;
    if (!st || !im) return v;
    const cw = st.clientWidth; const ch = st.clientHeight;
    const w = im.clientWidth; const h = im.clientHeight;
    const mx = Math.max(0, (w * v.s - cw) / 2);
    const my = Math.max(0, (h * v.s - ch) / 2);
    return { s: v.s, x: clamp(v.x, -mx, mx), y: clamp(v.y, -my, my) };
  }, []);

  // Zoom to `s`, keeping the point (px, py) (relative to the middle of the screen) where it is.
  const zoomAt = useCallback((s, px, py) => {
    const v = viewRef.current;
    const ns = clamp(s, MIN_SCALE, MAX_SCALE);
    const ratio = ns / v.s;
    const next = ns === MIN_SCALE ? { s: 1, x: 0, y: 0 } : bound({ s: ns, x: px - (px - v.x) * ratio, y: py - (py - v.y) * ratio });
    setView(next);
  }, [bound]);

  const center = () => {
    const r = stageRef.current.getBoundingClientRect();
    return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
  };

  // Mouse wheel (needs a non-passive listener so the page does not scroll).
  useEffect(() => {
    const st = stageRef.current;
    if (!open || !st) return undefined;
    const onWheel = (e) => {
      e.preventDefault();
      const { cx, cy } = center();
      zoomAt(viewRef.current.s * Math.exp(-e.deltaY * 0.0018), e.clientX - cx, e.clientY - cy);
    };
    st.addEventListener("wheel", onWheel, { passive: false });
    return () => st.removeEventListener("wheel", onWheel);
  }, [open, zoomAt]);

  // Keyboard.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "ArrowLeft") go(-1);
      else if (e.key === "ArrowRight") go(1);
      else if (e.key === "+" || e.key === "=") zoomAt(viewRef.current.s * 1.4, 0, 0);
      else if (e.key === "-" || e.key === "_") zoomAt(viewRef.current.s / 1.4, 0, 0);
      else if (e.key === "0") reset();
      else if (e.key === "Tab") {
        // Keep keyboard focus inside the viewer.
        const root = stageRef.current && stageRef.current.parentElement;
        const nodes = root ? Array.from(root.querySelectorAll("button")) : [];
        if (!nodes.length) return;
        const first = nodes[0]; const last = nodes[nodes.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close, go, zoomAt, reset]);

  // Neighbouring photos load in the background so swiping feels instant.
  useEffect(() => {
    if (!open || list.length < 2) return;
    [list[(index + 1) % list.length], list[(index - 1 + list.length) % list.length]].forEach((n) => {
      if (n && n.url) { const im = new Image(); im.src = n.url; }
    });
  }, [open, index, list]);

  const onPointerDown = (e) => {
    if (e.target.closest && e.target.closest("button")) return;
    const st = stageRef.current;
    try { st.setPointerCapture(e.pointerId); } catch (err) { /* not supported */ }
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const g = gest.current;
    if (pointers.current.size === 2) {
      const [a, b] = Array.from(pointers.current.values());
      g.dist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      g.scale = viewRef.current.s;
      g.view = { ...viewRef.current };
      g.mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      g.moved = true;
    } else {
      g.view = { ...viewRef.current };
      g.start = { x: e.clientX, y: e.clientY };
      g.moved = false;
      g.t = Date.now();
    }
  };

  const onPointerMove = (e) => {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const g = gest.current;
    if (pointers.current.size === 2) {
      const [a, b] = Array.from(pointers.current.values());
      const dist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const { cx, cy } = center();
      const ns = clamp(g.scale * (dist / g.dist), MIN_SCALE, MAX_SCALE);
      // The point that was under the fingers at the start stays under the fingers.
      const p0x = (g.mid.x - cx - g.view.x) / g.view.s;
      const p0y = (g.mid.y - cy - g.view.y) / g.view.s;
      setView(ns === MIN_SCALE ? { s: 1, x: 0, y: 0 } : bound({ s: ns, x: mid.x - cx - ns * p0x, y: mid.y - cy - ns * p0y }));
    } else if (g.start) {
      const dx = e.clientX - g.start.x; const dy = e.clientY - g.start.y;
      if (Math.hypot(dx, dy) > 8) g.moved = true;
      if (viewRef.current.s > 1.01) setView(bound({ s: viewRef.current.s, x: g.view.x + dx, y: g.view.y + dy }));
    }
  };

  const onPointerUp = (e) => {
    const g = gest.current;
    const had = pointers.current.has(e.pointerId);
    pointers.current.delete(e.pointerId);
    try { stageRef.current.releasePointerCapture(e.pointerId); } catch (err) { /* already released */ }
    if (!had) return;
    if (pointers.current.size === 1) {
      // One finger stays down after a pinch: carry on panning from where it is.
      const [rest] = Array.from(pointers.current.values());
      g.start = { x: rest.x, y: rest.y };
      g.view = { ...viewRef.current };
      return;
    }
    if (pointers.current.size > 0 || !g.start) return;
    const dx = e.clientX - g.start.x; const dy = e.clientY - g.start.y;
    const quick = Date.now() - g.t < 350;
    g.start = null;
    if (!g.moved && quick) {
      // A tap. Two taps close together zoom in or back out.
      const now = Date.now();
      const { cx, cy } = center();
      if (g.tap && now - g.tap.t < 320 && Math.hypot(e.clientX - g.tap.x, e.clientY - g.tap.y) < 36) {
        g.tap = null;
        if (viewRef.current.s > 1.05) reset(); else zoomAt(2.6, e.clientX - cx, e.clientY - cy);
      } else {
        g.tap = { t: now, x: e.clientX, y: e.clientY };
        // A tap on the dark background (not on the picture) closes the viewer.
        const im = imgRef.current;
        if (im && e.target !== im && e.target === stageRef.current) {
          const t = g.tap;
          setTimeout(() => { if (gest.current.tap === t) { gest.current.tap = null; close(); } }, 330);
        }
      }
      return;
    }
    if (viewRef.current.s <= 1.01 && Math.abs(dx) > 55 && Math.abs(dy) < 70) go(dx < 0 ? 1 : -1);
  };

  if (!open) return null;
  const many = list.length > 1;
  const zoomed = view.s > 1.05;
  const tf = { transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})` };
  const counter = (L.counter || "{i} / {n}").replace("{i}", String(index + 1)).replace("{n}", String(list.length));

  return (
    <div className="gv" role="dialog" aria-modal="true" aria-label={item.title || L.photo || "Photo"}>
      <div className="gv-top">
        <span className="gv-count" aria-live="polite">{counter}</span>
        <div className="gv-tools">
          <button type="button" className="gv-btn" onClick={() => zoomAt(viewRef.current.s / 1.5, 0, 0)} disabled={view.s <= 1.01} aria-label={L.zoomOut || "Zoom out"} title={L.zoomOut || "Zoom out"}>−</button>
          <button type="button" className="gv-btn" onClick={() => zoomAt(viewRef.current.s * 1.5, 0, 0)} disabled={view.s >= MAX_SCALE - 0.01} aria-label={L.zoomIn || "Zoom in"} title={L.zoomIn || "Zoom in"}>+</button>
          <button type="button" className="gv-btn gv-txt" onClick={reset} disabled={!zoomed} aria-label={L.reset || "Fit to screen"}>{L.reset || "Fit"}</button>
          <button type="button" className="gv-btn gv-x" ref={closeRef} onClick={close} aria-label={L.close || "Close"} title={L.close || "Close"}>×</button>
        </div>
      </div>
      <div className="gv-stage" ref={stageRef} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        {item.thumb ? <img className="gv-img gv-thumb" src={item.thumb} alt="" draggable={false} style={tf} /> : null}
        <img
          key={item.id}
          ref={imgRef}
          className="gv-img"
          src={item.url}
          alt={item.title || item.category || ""}
          draggable={false}
          style={{ ...tf, opacity: loaded ? 1 : 0 }}
          onLoad={() => setLoaded(true)}
        />
        {!loaded ? <div className="gv-spin" role="status" aria-label={L.loading || "Loading"} /> : null}
      </div>
      {many ? (
        <>
          <button type="button" className="gv-nav gv-prev" onClick={() => go(-1)} aria-label={L.prev || "Previous photo"} title={L.prev || "Previous photo"}>‹</button>
          <button type="button" className="gv-nav gv-next" onClick={() => go(1)} aria-label={L.next || "Next photo"} title={L.next || "Next photo"}>›</button>
        </>
      ) : null}
      {!zoomed && (item.title || item.description) ? (
        <div className="gv-cap">
          {item.title ? <div className="gv-title">{item.title}</div> : null}
          {item.description ? <div className="gv-desc">{item.description}</div> : null}
          <div className="gv-meta">{[item.category, item.date].filter(Boolean).join(" · ")}</div>
        </div>
      ) : null}
    </div>
  );
}
