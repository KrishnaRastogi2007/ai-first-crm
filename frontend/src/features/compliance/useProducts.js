import { useEffect, useState } from "react";
import { api } from "../../app/api";

export default function useProducts(query, status, page) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setResult(null);
    setError("");
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ page, q: query.trim() });
        if (status) params.set("status", status);
        const data = await api("products?" + params, { signal: controller.signal });
        if (!controller.signal.aborted) setResult(data);
      } catch (e) {
        if (!controller.signal.aborted) setError(e.message);
      }
    }, query ? 220 : 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, status, page, revision]);
  return { result, error, reload: () => setRevision(value => value + 1) };
}
