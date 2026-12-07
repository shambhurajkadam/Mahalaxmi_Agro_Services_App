// Listens to the shop's live database changes (Supabase Realtime) and tells the page what changed.
// It never carries a login: visitors use the public key and only receive rows they may see.
import { useEffect, useRef } from "react";
import { createClient } from "@supabase/supabase-js";

export function RealtimeBridge({ url, apiKey, tables, onChange, onStatus }) {
  const handlers = useRef({ onChange, onStatus });
  handlers.current = { onChange, onStatus };

  useEffect(() => {
    if (!url || !apiKey) return undefined;
    const names = String(tables || "").split(",").map((t) => t.trim()).filter(Boolean);
    const client = createClient(url, apiKey, {
      auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
      realtime: { params: { eventsPerSecond: 10 } },
    });

    let pending = new Set();
    let timer = null;
    const flush = () => {
      timer = null;
      const list = Array.from(pending).join(",");
      pending = new Set();
      if (list && handlers.current.onChange) handlers.current.onChange(list);
    };
    // Several changes in a burst (for example a save touching 3 tables) become one refresh.
    const bump = (name) => {
      pending.add(name);
      if (!timer) timer = setTimeout(flush, 350);
    };

    // The page itself shows the connection state (the pill and the offline note are chosen by
    // CSS from this attribute), because a phone without signal cannot ask the server about it.
    const root = typeof document !== "undefined" ? document.documentElement : null;
    const show = (state) => { if (root) root.setAttribute("data-live", state); };
    show("wait");

    let last = "";
    let everLive = false;
    let offline = typeof navigator !== "undefined" && navigator.onLine === false;
    const report = (status) => {
      // While the phone has no internet the library keeps reporting errors; they must not hide "Offline".
      if (offline && status !== "OFFLINE") return;
      if (status === last) return;
      last = status;
      show(status === "SUBSCRIBED" ? "live" : status === "OFFLINE" ? "off" : "wait");
      if (status === "SUBSCRIBED") {
        // After any interruption, read everything again: events during the gap were missed.
        if (everLive) bump("*");
        everLive = true;
      }
      if (handlers.current.onStatus) handlers.current.onStatus(status);
    };

    let channel = client.channel("shop-live");
    names.forEach((table) => {
      channel = channel.on("postgres_changes", { event: "*", schema: "public", table }, () => bump(table));
    });
    channel.subscribe((status) => report(status));

    const goOnline = () => {
      offline = false;
      report("RECONNECTING");
      try { client.realtime.connect(); } catch (e) { /* the library retries on its own */ }
    };
    const goOffline = () => { offline = true; report("OFFLINE"); };
    // A phone that slept missed events: look again when the page comes back to the front.
    const onVisible = () => { if (document.visibilityState === "visible") bump("*"); };
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    document.addEventListener("visibilitychange", onVisible);
    if (typeof navigator !== "undefined" && navigator.onLine === false) report("OFFLINE");

    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
      document.removeEventListener("visibilitychange", onVisible);
      if (timer) clearTimeout(timer);
      if (root) root.removeAttribute("data-live");
      try { client.removeChannel(channel); client.realtime.disconnect(); } catch (e) { /* page is closing */ }
    };
  }, [url, apiKey, tables]);

  return null;
}
