export interface User {
  id: number;
  email: string;
  full_name: string;
  preferred_language: string;
  created_at: string;
}
export interface TokenResponse {
  access_token: string;
  expires_at: string;
  user: User;
}
export type DocStatus = "uploaded" | "processing" | "processed" | "failed";
export interface Category {
  category: string;
  confidence: number;
  uncertain: boolean;
  candidates: { category: string; confidence: number }[];
  method: string;
}
export interface DocumentItem {
  id: number;
  filename: string;
  file_type: string;
  mime_type: string;
  file_size: number;
  page_count: number;
  word_count: number;
  language: string | null;
  status: DocStatus;
  error_message: string | null;
  ocr_used: boolean;
  keywords: string[];
  created_at: string;
  processed_at: string | null;
  category: Category | null;
}
export interface DocumentDetail extends DocumentItem {
  extraction_info: Record<string, unknown>;
  summary_count: number;
  entity_count: number;
  chunk_count: number;
}
export interface DocumentList {
  items: DocumentItem[];
  total: number;
  page: number;
  page_size: number;
}
export interface UploadResponse {
  documents: DocumentItem[];
  errors: { filename: string; detail: string }[];
}
export interface PageText {
  page_number: number;
  text: string;
  method: "text" | "ocr";
  ocr_confidence: number | null;
  estimated_pagination: boolean;
}

export type SummaryType = "short" | "detailed" | "executive" | "bullets" | "chapter_wise" | "key_findings";
export type SummaryLength = "short" | "medium" | "long";
export interface Summary {
  id: number;
  document_id: number;
  summary_type: SummaryType;
  length: SummaryLength;
  language: string;
  content: string;
  bullets: string[];
  sections: { title: string; content?: string; bullets?: string[]; pages?: number[] }[];
  engine: string;
  meta: Record<string, any>;
  created_at: string;
}

export interface Source {
  document_id: number;
  document_name: string;
  page: number | null;
  section: string | null;
  excerpt: string;
  score: number;
}
export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  grounded: boolean | null;
  engine: string | null;
  created_at: string;
}
export interface ChatSession {
  id: number;
  title: string;
  document_ids: number[];
  created_at: string;
  updated_at: string;
  message_count: number;
  messages?: ChatMessage[];
}
export interface AskResponse {
  session_id: number;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}

export interface EntityItem {
  category: string;
  text: string;
  occurrences: number;
  pages: number[];
  confidence: number;
  method: string;
  context: string | null;
}
export interface EntityResponse {
  document_id: number;
  total: number;
  counts: Record<string, number>;
  entities: EntityItem[];
  ner_engine: string | null;
  disclaimer: string;
}
export interface TermScore { term: string; score?: number; count?: number }
export interface KeywordResponse {
  document_id: number;
  keywords: TermScore[];
  keyphrases: TermScore[];
  frequent_terms: TermScore[];
  technical_terms: TermScore[];
  topics: { label: string; terms: string[]; weight: number }[];
  method: string;
}
export interface ActionItem {
  type: string;
  task: string;
  assignee: string | null;
  deadline: string | null;
  page: number;
  source_text: string;
  basis: "extracted" | "inferred";
  notes: string[];
}
export interface ActionResponse {
  document_id: number;
  items: ActionItem[];
  important_dates: { date: string; pages: number[]; context: string }[];
  note: string;
}
export interface ClassificationResponse {
  document_id: number;
  category: string;
  confidence: number;
  uncertain: boolean;
  candidates: { category: string; confidence: number }[];
  method: string;
  note: string | null;
  keywords: string[];
  overview: { pages: number; words: number; language: string | null; file_type: string; opening_text: string };
}

export interface SearchResult {
  document_id: number;
  document_name: string;
  page: number;
  section: string | null;
  text: string;
  snippet: string;
  score: number;
  rank: number;
  category: string | null;
}
export interface SearchResponse {
  query: string;
  mode: string;
  total: number;
  results: SearchResult[];
  searched_documents: number;
  engine: string | null;
  note?: string | null;
}
export interface SearchFilters {
  document_name?: string;
  category?: string;
  file_type?: string;
  uploaded_after?: string;
  uploaded_before?: string;
}

export interface DiffToken { t: string; k: "same" | "added" | "removed" }
export interface CompareRow {
  type: "same" | "modified" | "added" | "removed";
  left: string | null;
  left_page: number | null;
  right: string | null;
  right_page: number | null;
  similarity: number;
  diff?: { left: DiffToken[]; right: DiffToken[] };
}
export interface CompareResult {
  id: number;
  similarity: number;
  sequence_similarity: number;
  counts: Record<"same" | "modified" | "added" | "removed", number>;
  rows: CompareRow[];
  rows_truncated: boolean;
  total_rows: number;
  common_sections: { title: string; status: "common" | "only_in_a" | "only_in_b" }[];
  numeric_differences: { label: string; a_values: string[]; b_values: string[]; a_page: number | null; b_page: number | null; a_context: string; b_context: string }[];
  entity_differences: Record<string, { common: string[]; only_in_a: string[]; only_in_b: string[] }>;
  summary: string;
  method: string;
  document_a: { id: number; name: string };
  document_b: { id: number; name: string };
}

export interface ReportItem { id: number; document_id: number | null; title: string; format: string; file_size: number; created_at: string }
export type ReportFormat = "pdf" | "docx" | "txt" | "json" | "csv";

export interface Overview {
  total_documents: number;
  processed_documents: number;
  total_summaries: number;
  total_questions: number;
  total_comparisons: number;
  total_entities: number;
}
export interface NameValue { name: string; value: number }
export interface Analytics {
  uploads_over_time: { date: string; uploads: number }[];
  type_distribution: NameValue[];
  category_distribution: NameValue[];
  status_distribution: NameValue[];
  feature_usage: NameValue[];
  processing_stats: {
    stage_avg_ms: { stage: string; avg_ms: number; runs: number }[];
    total_pages: number; total_words: number; total_chunks: number; ocr_pages: number; total_storage_bytes: number;
  };
  recent_documents: { id: number; filename: string; status: DocStatus; file_type: string; created_at: string }[];
}
export interface SystemStatus {
  ai_mode: string;
  transformers_installed: boolean;
  models: Record<string, { model: string; state: string; detail: string | null }>;
  ocr_engine: string | null;
  vector_backend: string;
  database: string;
  limits: { max_upload_mb: number; allowed_extensions: string[]; max_files_per_upload: number };
  fallbacks: Record<string, string>;
}
export interface TranslationLanguages {
  languages: { code: string; name: string }[];
  model: string;
  transformers_installed: boolean;
}
export interface TranslationResult { text: string; source: string; target: string; engine: string }
