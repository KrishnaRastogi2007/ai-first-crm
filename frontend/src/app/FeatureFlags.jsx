import React, { createContext, useEffect, useState } from "react";
import { api } from "./api";

const defaults = { enable_gps_checkin: false, gps_checkin_required_for_visit: false };
export const FeatureFlags = createContext(defaults);

export function FeatureProvider({ children }) {
  const [flags, setFlags] = useState(defaults);
  useEffect(() => {
    const controller = new AbortController();
    api("system/features", { signal: controller.signal, cache: "no-store" })
      .then(data => {
        if (!controller.signal.aborted) setFlags({
          visit_map: data.visit_map === true,
          visit_address: data.visit_address === true,
          visit_road_distance: data.visit_road_distance === true,
          visit_route_planner: data.visit_route_planner === true,
          visit_team_map: data.visit_team_map === true,
          enable_gps_checkin: data.enable_gps_checkin === true,
          gps_checkin_required_for_visit: data.gps_checkin_required_for_visit === true,
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) setFlags(defaults);
      });
    return () => controller.abort();
  }, []);
  return <FeatureFlags.Provider value={flags}>{children}</FeatureFlags.Provider>;
}
