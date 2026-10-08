export type UserRole = 'user' | 'admin';

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  last_login: string | null;
}

export interface Project {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  domain: string;
  settings: Record<string, any>;
  is_public: boolean;
  created_at: string;
  updated_at: string;
}

export type ProjectRole = 'owner' | 'editor' | 'viewer';

export interface ProjectMember {
  id: string;
  project_id: string;
  user_id: string;
  role: ProjectRole;
  joined_at: string;
  user?: User;
}

export type DocumentStatus = 'pending' | 'processing' | 'indexed' | 'failed';

export interface Document {
  id: string;
  filename: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  status: DocumentStatus;
  chunks_count: number;
  created_at: string;
  processed_at: string | null;
  error_message: string | null;
}

export interface Chunk {
  id: string;
  content: string;
  chunk_index: number;
  token_count: number;
  qdrant_point_id: string | null;
  metadata: Record<string, any>;
}

// The only two search modes that have distinct backend behavior - see
// services/query_service.py. Conversations and queries share this type.
export type SearchMode = 'quick' | 'hybrid';

export interface Conversation {
  id: string;
  project_id: string;
  title: string;
  mode: SearchMode;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  citations: Citation[];
  tokens_used: number;
  latency_ms: number;
  model_used: string | null;
  created_at: string;
}

export interface Citation {
  index: number;
  chunk_id: string | null;
  document_id: string | null;
  chunk_index: number | null;
  score: number | null;
  source: string; // 'vector' | 'keyword' | 'web'
  title?: string;
  url?: string;
  preview: string;
}

export interface QueryRequest {
  query: string;
  project_id: string;
  mode?: SearchMode;
  conversation_id?: string;
  top_k?: number;
  filters?: Record<string, any>;
}

export interface QueryResponse {
  answer: string;
  citations: Citation[];
  tokens_used: number;
  latency_ms: number;
  search_results_count: number;
  conversation_id: string;
  message_id: string;
  error?: string | null;
}

export interface SearchResult {
  chunk_id: string;
  document_id: string;
  content: string;
  score: number;
  source: string;
  metadata: Record<string, any>;
  chunk_index: number;
  token_count: number;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  key?: string; // only present once, in the create response
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
}

export interface HealthCheck {
  status: string;
  timestamp: number;
  version: string;
  checks?: Array<{ name: string; status: string; message: string; duration_ms: number }>;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiError {
  error: {
    code: string;
    message: string;
    details?: Record<string, any>;
  };
}
