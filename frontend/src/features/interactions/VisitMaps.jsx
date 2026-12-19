import React, { lazy, Suspense, useContext, useState } from "react";
import { FeatureFlags } from "../../app/FeatureFlags";
import { api, write } from "../../app/api";

const MapCanvas = lazy(() => import("./VisitMapCanvas"));
const located = r => r.interaction_type === "visit" && Number.isFinite(r.visit_latitude) && Number.isFinite(r.visit_longitude);
const point = r => [r.visit_latitude, r.visit_longitude].join(",");

function MapPanel({ visits }) {
  const [open, setOpen] = useState(false);
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Show visit map</summary>
    {open && <Suspense fallback={<p>Loading map…</p>}><MapCanvas visits={visits} /></Suspense>}
  </details>;
}

export function VisitTools({ record }) {
  const flags = useContext(FeatureFlags);
  const [clinic, setClinic] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  if (!located(record)) return null;
  const path = "interactions/" + record.id + "/map/";
  async function lookup(distance) {
    setBusy(true);
    setMessage("");
    try {
      if (distance) {
        const result = await write(path + "distance", { address: clinic.trim() });
        setMessage("Driving distance to clinic · " + (result.distance_m / 1000).toFixed(2) + " km · Google Maps");
      } else {
        const result = await api(path + "address");
        setMessage(result.address + " · Google Maps");
      }
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }
  return <>
    {flags.visit_map && <MapPanel visits={[record]} />}
    {flags.visit_address && <button disabled={busy} onClick={() => lookup(false)}>Look up visit address</button>}
    {flags.visit_road_distance && <fieldset><legend>Driving distance from check-in</legend>
      <label>Clinic street address<input maxLength={300} value={clinic} disabled={busy}
        onChange={e => { setClinic(e.target.value); setMessage(""); }} /></label>
      <button disabled={busy || clinic.trim().length < 3} onClick={() => lookup(true)}>Calculate distance</button>
    </fieldset>}
    <div role="status">{busy ? "Looking up location…" : message}</div>
  </>;
}

export function VisitOverview({ rows }) {
  const flags = useContext(FeatureFlags);
  const visits = rows.filter(located);
  const [stops, setStops] = useState([]);
  if ((!flags.visit_team_map && !flags.visit_route_planner) || !visits.length) return null;
  const params = new URLSearchParams({api: "1", travelmode: "driving"});
  if (stops.length) params.set("destination", point(stops.at(-1)));
  if (stops.length > 1) params.set("waypoints", stops.slice(0,-1).map(point).join("|"));
  return <section className="card"><h3>Located visits on this page</h3>
    {flags.visit_team_map && <MapPanel visits={visits} />}
    {flags.visit_route_planner && <details><summary>Plan driving route</summary>
      <p>Select up to four visits in travel order. Navigation starts at your current location.</p>
      {visits.map(row => {
        const index = stops.findIndex(s => s.id === row.id);
        return <button type="button" key={row.id} aria-pressed={index >= 0}
          disabled={index < 0 && stops.length >= 4}
          onClick={() => setStops(index >= 0 ? stops.filter(s => s.id !== row.id) : [...stops,row])}>
          {index >= 0 && ("Stop " + (index + 1) + " · ")}Visit {row.id} · {row.subject}
        </button>;
      })}
      {stops.length > 0 && <p><a href={"https://www.google.com/maps/dir/?" + params}
        target="_blank" rel="noopener noreferrer">Open route in Google Maps</a></p>}
    </details>}
  </section>;
}
