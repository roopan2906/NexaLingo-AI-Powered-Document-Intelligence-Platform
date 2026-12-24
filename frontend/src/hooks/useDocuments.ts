import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorMessage } from "../services/api";
import type { DocumentItem, DocumentList } from "../types";

/** Loads the document list and keeps polling while any document is still being processed. */
export function useDocuments(params: Record<string, unknown> = {}, pollMs = 2500) {
  const [data, setData] = useState<DocumentList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const key = JSON.stringify(params);
  const timer = useRef<number>();

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      setData(await api.listDocuments(JSON.parse(key)));
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [key]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (data?.items.some((d) => d.status === "uploaded" || d.status === "processing")) {
      timer.current = window.setTimeout(() => void load(true), pollMs);
    }
    return () => window.clearTimeout(timer.current);
  }, [data, load, pollMs]);

  return { data, items: data?.items ?? ([] as DocumentItem[]), total: data?.total ?? 0, loading, error, reload: () => load(true) };
}

/** All processed documents (for pickers). */
export function useProcessedDocuments() {
  const { items, loading, error, reload } = useDocuments({ status: "processed", page_size: 100, sort: "name" });
  return { docs: items, loading, error, reload };
}
