import axios, { AxiosError } from "axios";
import type * as T from "../types";

export const TOKEN_KEY = "nexalingo.token";
export const baseURL = (import.meta as any).env?.VITE_API_BASE_URL ?? "";

export const http = axios.create({ baseURL, timeout: 120_000 });

let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: (() => void) | null) => { onUnauthorized = fn; };

http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});
http.interceptors.response.use(
  (r) => r,
  (error: AxiosError) => {
    const url = error.config?.url ?? "";
    if (error.response?.status === 401 && !url.includes("/auth/login") && !url.includes("/auth/register")) onUnauthorized?.();
    return Promise.reject(error);
  },
);

/** Turn any thrown value into a message that is safe to show to users. */
export function errorMessage(err: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(err)) {
    if (!err.response) return err.code === "ECONNABORTED" ? "The request timed out. Large documents can take a while — try again shortly." : "Cannot reach the server. Check that the backend is running.";
    const detail = (err.response.data as any)?.detail;
    if (typeof detail === "string") return detail;
    if (err.response.status === 429) return "Too many requests. Please wait a moment.";
    if (err.response.status >= 500) return "The server hit an error. Please try again.";
  }
  return fallback;
}

const get = <R>(url: string, params?: object) => http.get<R>(url, { params }).then((r) => r.data);
const post = <R>(url: string, body?: object) => http.post<R>(url, body).then((r) => r.data);

export const api = {
  // auth
  register: (b: { email: string; full_name: string; password: string }) => post<T.TokenResponse>("/api/auth/register", b),
  login: (b: { email: string; password: string }) => post<T.TokenResponse>("/api/auth/login", b),
  me: () => get<T.User>("/api/auth/me"),
  updateMe: (b: object) => http.patch<T.User>("/api/auth/me", b).then((r) => r.data),
  logout: () => http.post("/api/auth/logout"),
  // documents
  uploadDocuments: (files: File[], onProgress?: (pct: number) => void) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return http.post<T.UploadResponse>("/api/documents/upload", form, {
      onUploadProgress: (e) => onProgress?.(e.total ? Math.round((e.loaded / e.total) * 100) : 0),
    }).then((r) => r.data);
  },
  listDocuments: (params: Record<string, unknown> = {}) => get<T.DocumentList>("/api/documents", params),
  getDocument: (id: number) => get<T.DocumentDetail>(`/api/documents/${id}`),
  getDocumentText: (id: number) => get<{ document_id: number; pages: T.PageText[] }>(`/api/documents/${id}/text`),
  deleteDocument: (id: number) => http.delete(`/api/documents/${id}`),
  reprocessDocument: (id: number) => post<T.DocumentItem>(`/api/documents/${id}/process`),
  downloadDocument: (id: number) => http.get(`/api/documents/${id}/download`, { responseType: "blob" }),
  // summarization
  summarize: (b: { document_id: number; summary_type: T.SummaryType; length: T.SummaryLength; language?: string | null }) => post<T.Summary>("/api/summarization/generate", b),
  listSummaries: (id: number) => get<T.Summary[]>(`/api/summarization/${id}`),
  // chat
  ask: (b: { question: string; document_ids: number[]; session_id?: number | null }) => post<T.AskResponse>("/api/chat/ask", b),
  chatHistory: (documentId: number) => get<(T.ChatSession & { messages: T.ChatMessage[] })[]>(`/api/chat/history/${documentId}`),
  chatSessions: () => get<T.ChatSession[]>("/api/chat/sessions"),
  chatSession: (id: number) => get<T.ChatSession & { messages: T.ChatMessage[] }>(`/api/chat/sessions/${id}`),
  deleteSession: (id: number) => http.delete(`/api/chat/session/${id}`),
  suggestions: () => get<{ questions: string[] }>("/api/chat/suggestions"),
  // extraction
  entities: (document_id: number, refresh = false) => post<T.EntityResponse>("/api/extraction/entities", { document_id, refresh }),
  keywords: (document_id: number) => post<T.KeywordResponse>("/api/extraction/keywords", { document_id }),
  actionItems: (document_id: number) => post<T.ActionResponse>("/api/extraction/action-items", { document_id }),
  exportEntities: (id: number, format: "csv" | "json") => http.get(`/api/extraction/${id}/export`, { params: { format }, responseType: "blob" }),
  classify: (document_id: number, refresh = false) => post<T.ClassificationResponse>("/api/classification/predict", { document_id, refresh }),
  // search / compare / translate
  search: (b: { query: string; mode: "semantic" | "keyword"; top_k?: number } & T.SearchFilters) => post<T.SearchResponse>("/api/search/semantic", b),
  compare: (a: number, b: number) => post<T.CompareResult>("/api/comparison/compare", { document_a_id: a, document_b_id: b }),
  translationLanguages: () => get<T.TranslationLanguages>("/api/translation/languages"),
  translate: (b: { text?: string; document_id?: number; source_language?: string | null; target_language: string }) => post<T.TranslationResult>("/api/translation/translate", b),
  // reports
  generateReport: (document_id: number, format: T.ReportFormat) => post<T.ReportItem>("/api/reports/generate", { document_id, format }),
  listReports: () => get<T.ReportItem[]>("/api/reports"),
  downloadReport: (id: number) => http.get(`/api/reports/${id}/download`, { responseType: "blob" }),
  deleteReport: (id: number) => http.delete(`/api/reports/${id}`),
  // dashboard / system
  overview: () => get<T.Overview>("/api/dashboard/overview"),
  analytics: () => get<T.Analytics>("/api/dashboard/analytics"),
  systemStatus: () => get<T.SystemStatus>("/api/system/status"),
};
