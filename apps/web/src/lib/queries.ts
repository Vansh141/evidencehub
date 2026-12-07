"use client";

import type {
  ConversationDetail,
  Conversation,
  DocumentList,
  EvalRun,
  Me,
  Member,
  SystemConfig,
  WorkspaceStats,
} from "@evidencehub/shared";
import { useQuery } from "@tanstack/react-query";

import { api, ApiError } from "./api";

export const queryKeys = {
  me: ["me"] as const,
  stats: ["workspace", "stats"] as const,
  documents: (filters: Record<string, string>) => ["documents", filters] as const,
  allDocuments: ["documents"] as const,
  conversations: ["conversations"] as const,
  conversation: (id: string) => ["conversations", id] as const,
  members: ["members"] as const,
  config: ["system", "config"] as const,
  evalRuns: ["evaluation", "runs"] as const,
  evalRun: (id: string) => ["evaluation", "runs", id] as const,
};

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => api.get<Me>("/auth/me"),
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
    staleTime: 60_000,
  });
}

export function useWorkspaceStats() {
  return useQuery({
    queryKey: queryKeys.stats,
    queryFn: () => api.get<WorkspaceStats>("/workspace/stats"),
  });
}

export function useDocuments(filters: Record<string, string>) {
  const params = new URLSearchParams(Object.entries(filters).filter(([, v]) => v));
  return useQuery({
    queryKey: queryKeys.documents(filters),
    queryFn: () => api.get<DocumentList>(`/documents?${params.toString()}`),
    // Poll while anything is still ingesting.
    refetchInterval: (query) =>
      query.state.data?.items.some((d) => d.status === "queued" || d.status === "processing")
        ? 2000
        : false,
  });
}

export function useConversations() {
  return useQuery({
    queryKey: queryKeys.conversations,
    queryFn: () => api.get<Conversation[]>("/conversations"),
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: queryKeys.conversation(id ?? "none"),
    queryFn: () => api.get<ConversationDetail>(`/conversations/${id}`),
    enabled: Boolean(id),
  });
}

export function useMembers() {
  return useQuery({
    queryKey: queryKeys.members,
    queryFn: () => api.get<Member[]>("/organization/members"),
  });
}

export function useSystemConfig() {
  return useQuery({
    queryKey: queryKeys.config,
    queryFn: () => api.get<SystemConfig>("/system/config"),
    staleTime: 60_000,
  });
}

export function useEvalRuns() {
  return useQuery({
    queryKey: queryKeys.evalRuns,
    queryFn: () => api.get<EvalRun[]>("/evaluation/runs"),
  });
}

export function useEvalRun(id: string | null) {
  return useQuery({
    queryKey: queryKeys.evalRun(id ?? "none"),
    queryFn: () => api.get<EvalRun>(`/evaluation/runs/${id}`),
    enabled: Boolean(id),
  });
}
