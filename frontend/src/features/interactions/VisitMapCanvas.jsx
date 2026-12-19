import React, { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export default function VisitMapCanvas({ visits }) {
  const container = useRef(null);
  useEffect(() => {
    const map = L.map(container.current);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    const points = visits.map(row => {
      const coords = [row.visit_latitude, row.visit_longitude];
      const label = document.createElement("span");
      label.textContent = "Visit " + row.id + " · " + row.subject;
      L.circleMarker(coords, {radius: 8, fillOpacity: 0.85}).addTo(map).bindPopup(label);
      return coords;
    });
    map.fitBounds(points, { padding: [24,24], maxZoom: 16 });
    const resize = new ResizeObserver(() => map.invalidateSize());
    resize.observe(container.current);
    return () => { resize.disconnect(); map.remove(); };
  }, [visits]);
  return <div ref={container} aria-label="Visit locations" style={{height: 320, width: "100%"}} />;
}
