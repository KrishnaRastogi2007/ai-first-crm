import React, { useContext, useEffect, useRef, useState } from "react";
import { MapPin, LocateFixed } from "lucide-react";
import { FeatureFlags } from "../../app/FeatureFlags";
import "./VisitCheckIn.css";

const errors = {
  1: "Location access denied. Allow location in site settings and try again.",
  2: "Location unavailable. Turn on device location and try again.",
  3: "GPS timed out. Move to an open area and try again.",
};

export function useVisitCheckIn(kind, scope) {
  const flags = useContext(FeatureFlags);
  const enabled = flags.enable_gps_checkin && kind === "visit";
  const required = enabled && flags.gps_checkin_required_for_visit;
  const [state, setState] = useState({});
  const request = useRef(0);

  // Geolocation cannot be cancelled. Ignore late results after switching records.
  useEffect(() => {
    setState({});
    return () => { request.current += 1; };
  }, [enabled, scope]);

  function capture() {
    const id = ++request.current;
    function fail(error) {
      if (id === request.current) setState({ error });
    }
    if (!window.isSecureContext) return fail("Open the CRM over HTTPS to capture GPS.");
    if (!navigator.geolocation) return fail("This browser does not support location access.");
    setState({ loading: true });
    try {
      navigator.geolocation.getCurrentPosition(
        ({ coords, timestamp }) => {
          if (id !== request.current) return;
          const { latitude, longitude, accuracy } = coords;
          if (![latitude, longitude, accuracy].every(Number.isFinite) ||
              Math.abs(latitude) > 90 || Math.abs(longitude) > 180 || accuracy < 0) {
            return fail(errors[2]);
          }
          setState({ location: {
            visit_latitude: latitude,
            visit_longitude: longitude,
            visit_location_accuracy_m: accuracy,
            location_captured_at: new Date(timestamp || Date.now()).toISOString(),
          } });
        },
        error => fail(errors[error.code] || errors[2]),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
      );
    } catch {
      fail(errors[2]);
    }
  }

  const location = enabled ? state.location : null;
  return {
    payload: location ?? {},
    blocked: enabled && (state.loading || (required && !location)),
    control: enabled && (
      <section className="visit-gps" aria-label="Visit check-in">
        <strong><MapPin size={18} /> GPS check-in · {required ? "Required" : "Optional"}</strong>
        <div role="status">
          {location ? (
            <>Location Verified: {location.visit_latitude.toFixed(5)}, {location.visit_longitude.toFixed(5)}
              {" "}(±{Math.ceil(location.visit_location_accuracy_m)} m)</>
          ) : required ? "Capture your current location before saving this visit."
            : "You can save this visit without sharing your location."}
        </div>
        {state.error && <div role="alert">{state.error}</div>}
        <div className="visit-gps-actions">
          <button type="button" disabled={state.loading} onClick={capture}>
            <LocateFixed size={17} />
            {state.loading ? "Capturing GPS..." : location ? "Re-capture" : "Capture Current GPS Location"}
          </button>
          {location && !required && <button type="button" onClick={() => setState({})}>Remove</button>}
        </div>
      </section>
    ),
  };
}

export function VisitLocation({ record }) {
  const { visit_latitude: lat, visit_longitude: lng, location_captured_at: time } = record;
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return null;
  return (
    <div className="visit-gps">
      <a href={`https://www.google.com/maps?q=${lat},${lng}`} target="_blank" rel="noopener noreferrer">
        <MapPin size={17} /> View Visit Location
      </a>
      {time && <time dateTime={time}>Captured {new Date(time).toLocaleString()}</time>}
      {record.visit_location_accuracy_m != null &&
        <small>Reported accuracy ±{Math.ceil(record.visit_location_accuracy_m)} m</small>}
    </div>
  );
}
