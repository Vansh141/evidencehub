/**
 * Shared EvidenceHub API types. These mirror the Pydantic schemas in
 * apps/api/src/evidencehub/schemas.py and the SSE events in routers/chat.py.
 */

export type Role = "viewer" | "editor" | "admin";
export type DocumentStatus = "queued" | "processing" | "ready" | "failed";
export type Grounding = "grounded" | "refused" | "unverified";
export type FileType = "pdf" | "docx" | "md" | "txt" | "html";

export const ROLES: Role[] = ["viewer", "editor", "admin"];
export const ROLE_RANK: Record<Role, number> = { viewer: 0, editor: 1, admin: 2 };
export const FILE_TYPES: FileType[] = ["pdf", "docx", "md", "txt", "html"];
export const ACCEPTED_EXTENSIONS = ".pdf,.docx,.md,.markdown,.txt,.html,.htm";
export const CSRF_HEADER = { "X-Requested-With": "evidencehub" } as const;
export const REFUSAL_MESSAGE = "I could not find this in the available documents.";

export function hasRole(role: Role | undefined, minimum: Role): boolean {
  return role !== undefined && ROLE_RANK[role] >= ROLE_RANK[minimum];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    request_id: string | null;
    details: Record<string, unknown>;
  };
}

export interface User {
  id: string;
  email: string;
  full_name: string;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
}

export interface Me {
  user: User;
  organization: Organization;
  role: Role;
  memberships: { organization: Organization; role: Role }[];
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
}

export interface DocumentItem {
  id: string;
  title: string;
  filename: string;
  file_type: FileType;
  mime_type: string;
  size_bytes: number;
  content_hash: string;
  status: DocumentStatus;
  error_message: string | null;
  chunk_count: number;
  page_count: number | null;
  access_role: Role;
  uploaded_by: User | null;
  created_at: string;
  ingested_at: string | null;
}

export interface DocumentList {
  items: DocumentItem[];
  total: number;
}

export interface ChunkItem {
  id: string;
  chunk_index: number;
  page_number: number | null;
  section_heading: string | null;
  content: string;
  token_count: number;
}

export interface Citation {
  index: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_number: number | null;
  section_heading: string | null;
  snippet: string;
  relevance: number | null;
  source_uri: string;
}

export interface DebugCandidate {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_number: number | null;
  section_heading: string | null;
  chunk_index: number;
  token_count: number;
  preview: string;
  vector_score: number | null;
  vector_rank: number | null;
  lexical_score: number | null;
  lexical_rank: number | null;
  fused_score: number | null;
  fused_rank: number | null;
  rerank_score: number | null;
  final_rank: number | null;
}

export interface RetrievalDebug {
  query: string;
  evidence_sufficient: boolean;
  evidence_reason: string;
  timings_ms: Record<string, number>;
  embedder: string;
  reranker: string | null;
  candidates: DebugCandidate[];
  selected_chunk_ids: string[];
}

export interface MessageDebug {
  retrieval: RetrievalDebug;
  retrieval_query: string;
  context: {
    chunk_ids: string[];
    dropped_for_budget: string[];
    context_tokens_est: number;
    token_budget: number;
  };
  llm: {
    provider: string | null;
    model: string | null;
    prompt_tokens_est?: number;
    completion_tokens_est?: number;
    first_token_ms?: number | null;
    generation_ms?: number;
    skipped?: string;
  };
  invalid_citations_removed: number[];
  error: string | null;
  latency_ms: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  grounding: Grounding | null;
  provider: string | null;
  model: string | null;
  latency_ms: number | null;
  created_at: string;
  debug: MessageDebug | null;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export type ChatEvent =
  | {
      type: "meta";
      conversation_id: string;
      conversation_title: string;
      user_message_id: string;
      assistant_message_id: string;
    }
  | {
      type: "status";
      stage: "retrieved";
      candidates: number;
      selected: number;
      evidence_sufficient: boolean;
    }
  | { type: "token"; delta: string }
  | { type: "error"; code: string; message: string }
  | { type: "done"; message: Message };

export interface WorkspaceStats {
  documents_total: number;
  documents_ready: number;
  documents_processing: number;
  documents_failed: number;
  chunks_total: number;
  conversations_total: number;
  members_total: number;
  recent_documents: DocumentItem[];
}

export interface SystemConfig {
  environment: string;
  llm: {
    configured: string;
    active_provider?: string;
    model?: string;
    anthropic_configured?: boolean;
    ollama_base_url?: string;
    demo_mode?: boolean;
    error?: string;
  };
  embedding: { provider: string; model: string; dimensions: number };
  reranker: { enabled: boolean; model: string };
  retrieval: Record<string, number>;
  chunking: Record<string, number>;
  uploads: { max_mb: number; allowed_file_types: string[] };
  queue_backend: string;
  storage_backend: string;
}

export interface EvalSummary {
  k: number;
  questions: number;
  by_category: Record<string, number>;
  recall_at_k: number | null;
  section_recall_at_k: number | null;
  hit_rate_at_k: number | null;
  mrr: number | null;
  unsupported_refusal_rate: number | null;
  false_refusal_rate: number | null;
  retrieval_latency_ms: { p50: number; p95: number };
  baseline?: {
    passed: boolean;
    failures: string[];
    thresholds: { min?: Record<string, number>; max?: Record<string, number> };
  };
}

export interface EvalResult {
  id: string;
  category: string;
  question: string;
  latency_ms: number;
  evidence_sufficient: boolean;
  evidence_reason: string;
  top_chunks: { document: string; page: number | null; section: string | null; score: number }[];
  recall?: number;
  section_recall?: number;
  hit?: boolean;
  reciprocal_rank?: number;
  false_refusal?: boolean;
  correct_refusal?: boolean;
  missing?: { document: string; page: number | null; section: string | null }[];
}

export interface EvalRun {
  id: string;
  created_at: string;
  summary: EvalSummary;
  results?: EvalResult[];
}
