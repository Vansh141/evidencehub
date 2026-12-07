"use client";

import {
  hasRole,
  type ChatEvent,
  type Citation,
  type ConversationDetail,
  type Message,
} from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { cn } from "cn";
import {
  AlertTriangle,
  ArrowUp,
  BookOpenCheck,
  FileSearch,
  FileText,
  Gauge,
  Loader2,
  RotateCcw,
  SearchX,
  ShieldCheck,
  Square,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { AnswerContent } from "@/components/chat/answer-content";
import { CitationDrawer } from "@/components/chat/citation-drawer";
import { DebugPanel } from "@/components/chat/debug-panel";
import { EmptyState } from "@/components/page-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ApiError, errorMessage } from "@/lib/api";
import { streamChat } from "@/lib/chat-stream";
import { formatMs, sourceLocation } from "@/lib/format";
import { queryKeys, useConversation, useMe, useWorkspaceStats } from "@/lib/queries";

const STARTERS = [
  "How many days of paid time off do full-time employees get?",
  "What is the hotel cap per night for business travel?",
  "Which MFA methods are allowed, and are SMS codes OK?",
  "What do I do in the first 30 minutes of a SEV1 incident?",
];

type UIMessage = Message & {
  status: "streaming" | "done" | "error";
  stage?: string;
  errorText?: string;
  question?: string;
};

function newId() {
  return `local-${Math.random().toString(36).slice(2)}`;
}

export function ChatView({ conversationId }: { conversationId?: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useMe();
  const stats = useWorkspaceStats();
  const conversation = useConversation(conversationId ?? null);
  const [messages, setMessages] = useState<UIMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const [debugTarget, setDebugTarget] = useState<{ message: Message; question: string } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const convIdRef = useRef<string | null>(conversationId ?? null);
  const loadedRef = useRef(false);

  const isAdmin = hasRole(me.data?.role, "admin");
  const canUpload = hasRole(me.data?.role, "editor");

  // Hydrate from the server once per conversation.
  useEffect(() => {
    if (conversation.data && !loadedRef.current) {
      loadedRef.current = true;
      setMessages(conversation.data.messages.map((m) => ({ ...m, status: "done" })));
    }
  }, [conversation.data]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: streaming ? "auto" : "smooth", block: "end" });
  }, [messages, streaming]);

  useEffect(() => () => abortRef.current?.abort(), []);

  function patchAssistant(id: string, patch: Partial<UIMessage> | ((m: UIMessage) => Partial<UIMessage>)) {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, ...(typeof patch === "function" ? patch(m) : patch) } : m)),
    );
  }

  async function send(raw: string) {
    const question = raw.trim();
    if (!question || streaming) return;
    setInput("");
    const now = new Date().toISOString();
    const assistantId = newId();
    const base = { citations: [], grounding: null, provider: null, model: null, latency_ms: null, created_at: now, debug: null };
    const prior = messages;
    const userMessage: UIMessage = { ...base, id: newId(), role: "user", content: question, status: "done" };
    setMessages((prev) => [
      ...prev,
      userMessage,
      { ...base, id: assistantId, role: "assistant", content: "", status: "streaming", stage: "Searching your documents…", question },
    ]);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    let finalMessage: Message | null = null;
    let title = "";

    const onEvent = (event: ChatEvent) => {
      switch (event.type) {
        case "meta":
          convIdRef.current = event.conversation_id;
          title = event.conversation_title;
          void queryClient.invalidateQueries({ queryKey: queryKeys.conversations });
          break;
        case "status":
          patchAssistant(assistantId, {
            stage: event.evidence_sufficient
              ? `Found ${event.selected} relevant passage${event.selected === 1 ? "" : "s"} · writing answer…`
              : "No supporting evidence found",
          });
          break;
        case "token":
          patchAssistant(assistantId, (m) => ({ content: m.content + event.delta }));
          break;
        case "error":
          patchAssistant(assistantId, { errorText: event.message });
          break;
        case "done":
          finalMessage = event.message;
          patchAssistant(assistantId, (m) => ({ ...event.message, status: m.errorText ? "error" : "done", question }));
          break;
      }
    };

    try {
      await streamChat(question, convIdRef.current, onEvent, controller.signal);
    } catch (err) {
      const aborted = err instanceof DOMException && err.name === "AbortError";
      patchAssistant(assistantId, (m) => ({
        status: aborted && m.content ? "done" : "error",
        errorText: aborted ? (m.content ? undefined : "Stopped.") : errorMessage(err),
        content: m.content,
      }));
      if (err instanceof ApiError && err.status === 401) router.replace("/login");
    } finally {
      setStreaming(false);
      abortRef.current = null;
      const convId = convIdRef.current;
      if (convId) {
        if (finalMessage) {
          // Seed the cache so navigating to /chat/[id] renders instantly.
          const detail: ConversationDetail = {
            id: convId,
            title: title || conversation.data?.title || question,
            created_at: conversation.data?.created_at ?? now,
            updated_at: new Date().toISOString(),
            messages: [...prior, userMessage, { ...(finalMessage as Message), question } as UIMessage],
          };
          queryClient.setQueryData(queryKeys.conversation(convId), detail);
        }
        void queryClient.invalidateQueries({ queryKey: queryKeys.conversations });
        void queryClient.invalidateQueries({ queryKey: queryKeys.stats });
        if (!conversationId) router.replace(`/chat/${convId}`, { scroll: false });
      }
    }
  }

  const loadingHistory = Boolean(conversationId) && conversation.isPending;
  const notFound = conversation.error instanceof ApiError && conversation.error.status === 404;
  const noDocuments = stats.data !== undefined && stats.data.documents_ready === 0;

  if (notFound) {
    return (
      <div className="p-8">
        <EmptyState
          icon={SearchX}
          title="Conversation not found"
          description="It may have been deleted, or it belongs to another workspace."
          action={<Button asChild><Link href="/chat">Start a new chat</Link></Button>}
        />
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6">
          {loadingHistory && (
            <div className="space-y-6">
              <Skeleton className="ml-auto h-10 w-2/3" />
              <Skeleton className="h-24 w-full" />
            </div>
          )}
          {!loadingHistory && messages.length === 0 && (
            <EmptyChat noDocuments={noDocuments} canUpload={canUpload} onPick={(q) => void send(q)} />
          )}
          <div className="space-y-6">
            {messages.map((m, i) =>
              m.role === "user" ? (
                <div key={m.id} className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm whitespace-pre-wrap text-primary-foreground">
                    {m.content}
                  </div>
                </div>
              ) : (
                <AssistantMessage
                  key={m.id}
                  message={m}
                  isAdmin={isAdmin}
                  onCite={setCitation}
                  onDebug={() => setDebugTarget({ message: m, question: m.question ?? messages[i - 1]?.content ?? "" })}
                  onRetry={() => m.question && void send(m.question)}
                />
              ),
            )}
          </div>
          <div ref={bottomRef} />
        </div>
      </div>
      <Composer
        value={input}
        onChange={setInput}
        onSend={() => void send(input)}
        onStop={() => abortRef.current?.abort()}
        streaming={streaming}
      />
      <CitationDrawer citation={citation} onClose={() => setCitation(null)} />
      <DebugPanel message={debugTarget?.message ?? null} question={debugTarget?.question ?? ""} onClose={() => setDebugTarget(null)} />
    </div>
  );
}

function EmptyChat({ noDocuments, canUpload, onPick }: { noDocuments: boolean; canUpload: boolean; onPick: (q: string) => void }) {
  if (noDocuments) {
    return (
      <EmptyState
        icon={FileText}
        title="No documents to search yet"
        description={
          canUpload
            ? "Upload policies, handbooks or SOPs first. Answers are only ever based on your documents."
            : "Ask an editor or admin to upload documents. Answers are only ever based on your documents."
        }
        action={canUpload ? <Button asChild><Link href="/documents">Upload documents</Link></Button> : undefined}
      />
    );
  }
  return (
    <div className="flex flex-col items-center pt-10 text-center sm:pt-16">
      <div className="mb-4 flex size-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
        <BookOpenCheck className="size-6" />
      </div>
      <h2 className="text-xl font-semibold tracking-tight">Ask your company knowledge base</h2>
      <p className="mt-1 max-w-md text-sm text-muted-foreground">
        Every answer is grounded in your documents and cites its sources. If the documents don&apos;t cover it, EvidenceHub
        says so.
      </p>
      <div className="mt-8 grid w-full gap-2 sm:grid-cols-2">
        {STARTERS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => onPick(q)}
            className="rounded-xl border bg-background p-3 text-left text-sm transition-colors hover:border-primary/40 hover:bg-primary/5"
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

function GroundingBadge({ message }: { message: UIMessage }) {
  if (message.status !== "done" || !message.grounding) return null;
  const n = message.citations.length;
  const config = {
    grounded: { icon: ShieldCheck, text: `Grounded in ${n} source${n === 1 ? "" : "s"}`, cls: "text-emerald-700 bg-emerald-50 dark:bg-emerald-950/40 dark:text-emerald-400" },
    refused: { icon: SearchX, text: "Not found in your documents", cls: "text-amber-700 bg-amber-50 dark:bg-amber-950/40 dark:text-amber-400" },
    unverified: { icon: AlertTriangle, text: "Unverified: check the sources", cls: "text-rose-700 bg-rose-50 dark:bg-rose-950/40 dark:text-rose-400" },
  }[message.grounding];
  const Icon = config.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", config.cls)}>
      <Icon className="size-3.5" /> {config.text}
    </span>
  );
}

function AssistantMessage({
  message,
  isAdmin,
  onCite,
  onDebug,
  onRetry,
}: {
  message: UIMessage;
  isAdmin: boolean;
  onCite: (c: Citation) => void;
  onDebug: () => void;
  onRetry: () => void;
}) {
  const streaming = message.status === "streaming";
  return (
    <div className="flex gap-3" data-testid="assistant-message">
      <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
        <BookOpenCheck className="size-4" />
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        {streaming && !message.content && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> {message.stage}
          </div>
        )}
        {message.content && (
          <AnswerContent content={message.content} citations={message.citations} streaming={streaming} onCite={onCite} />
        )}
        {message.grounding === "refused" && message.status === "done" && (
          <p className="text-xs text-muted-foreground">
            Try rephrasing with the terms your policies use, or check that the relevant document has been uploaded.
          </p>
        )}
        {message.errorText && (
          <Alert variant="destructive">
            <AlertTriangle />
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>{message.errorText}</span>
              {message.question && (
                <Button size="xs" variant="outline" onClick={onRetry}>
                  <RotateCcw /> Retry
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
        {message.citations.length > 0 && (
          <div className="flex flex-wrap gap-1.5" data-testid="citations">
            {message.citations.map((c) => (
              <button
                key={`${c.index}-${c.chunk_id}`}
                type="button"
                onClick={() => onCite(c)}
                data-testid="citation-chip"
                className="inline-flex max-w-full items-center gap-1.5 rounded-lg border bg-background px-2 py-1 text-xs transition-colors hover:border-primary/40 hover:bg-primary/5"
              >
                <span className="flex size-4 items-center justify-center rounded bg-primary/10 text-[10px] font-semibold text-primary">
                  {c.index}
                </span>
                <span className="truncate font-medium">{c.document_title}</span>
                {sourceLocation(c.page_number, c.section_heading) && (
                  <span className="hidden truncate text-muted-foreground sm:inline">
                    {sourceLocation(c.page_number, c.section_heading)}
                  </span>
                )}
              </button>
            ))}
          </div>
        )}
        {message.status === "done" && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <GroundingBadge message={message} />
            {message.provider && (
              <span>
                {message.provider === "extractive" ? "Demo mode (no LLM)" : `${message.provider} · ${message.model}`}
              </span>
            )}
            {message.latency_ms !== null && <span>{formatMs(message.latency_ms)}</span>}
            {isAdmin && message.debug && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button variant="ghost" size="xs" onClick={onDebug} className="ml-auto">
                    <Gauge /> Debug retrieval
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Scores, latency and the exact context sent to the model (admins only)</TooltipContent>
              </Tooltip>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Composer({
  value,
  onChange,
  onSend,
  onStop,
  streaming,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  onStop: () => void;
  streaming: boolean;
}) {
  return (
    <div className="border-t bg-background/95 px-4 py-3 backdrop-blur sm:px-6">
      <form
        className="mx-auto flex w-full max-w-3xl items-end gap-2 rounded-2xl border bg-background p-2 shadow-xs focus-within:ring-2 focus-within:ring-ring/40"
        onSubmit={(e) => {
          e.preventDefault();
          onSend();
        }}
      >
        <FileSearch className="mb-2 ml-1 size-4 shrink-0 text-muted-foreground" />
        <Textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              onSend();
            }
          }}
          placeholder="Ask about a policy, SOP or handbook…"
          aria-label="Your question"
          maxLength={2000}
          rows={1}
          className="max-h-40 min-h-9 flex-1 resize-none border-0 bg-transparent px-1 py-2 shadow-none focus-visible:ring-0"
        />
        {streaming ? (
          <Button type="button" size="icon" variant="secondary" onClick={onStop} aria-label="Stop generating">
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button type="submit" size="icon" disabled={!value.trim()} aria-label="Send question">
            <ArrowUp />
          </Button>
        )}
      </form>
      <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-muted-foreground">
        Answers cite your documents. Always check the source for decisions that matter.
      </p>
    </div>
  );
}
