"use client";

import type { DebugCandidate, Message } from "@evidencehub/shared";
import { cn } from "cn";
import { CheckCircle2, CircleSlash, Gauge, XCircle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { formatMs, formatScore, sourceLocation } from "@/lib/format";

const TIMING_LABELS: Record<string, string> = {
  embed_query: "Embed query",
  vector_search: "Vector search",
  lexical_search: "Full-text search",
  fusion: "Rank fusion",
  rerank: "Cross-encoder rerank",
};

function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-0.5 font-mono text-sm font-medium">{value}</p>
      {hint && <p className="mt-0.5 text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function rankCell(score: number | null, rank: number | null, digits = 3) {
  if (score === null) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="font-mono text-xs">
      {formatScore(score, digits)} <span className="text-muted-foreground">#{rank}</span>
    </span>
  );
}

export function DebugPanel({ message, question, onClose }: { message: Message | null; question: string; onClose: () => void }) {
  const debug = message?.debug;
  const contextIds = new Set(debug?.context.chunk_ids ?? []);
  const droppedIds = new Set(debug?.context.dropped_for_budget ?? []);
  const timings = debug?.retrieval.timings_ms ?? {};
  const maxTiming = Math.max(1, ...Object.entries(timings).filter(([k]) => k !== "total").map(([, v]) => v));

  function contextStatus(c: DebugCandidate) {
    if (contextIds.has(c.chunk_id)) {
      const index = debug!.context.chunk_ids.indexOf(c.chunk_id) + 1;
      return <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">In context [{index}]</Badge>;
    }
    if (droppedIds.has(c.chunk_id)) return <Badge variant="outline">Over budget</Badge>;
    return <span className="text-xs text-muted-foreground">—</span>;
  }

  return (
    <Sheet open={Boolean(message)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-4xl">
        <SheetHeader className="border-b">
          <SheetTitle className="flex items-center gap-2">
            <Gauge className="size-4" /> Retrieval debugger
          </SheetTitle>
          <SheetDescription>What was retrieved, how it was scored, and what the model saw.</SheetDescription>
        </SheetHeader>
        {debug && (
          <Tabs defaultValue="overview" className="flex min-h-0 flex-1 flex-col p-4">
            <TabsList>
              <TabsTrigger value="overview">Overview</TabsTrigger>
              <TabsTrigger value="candidates">Candidates ({debug.retrieval.candidates.length})</TabsTrigger>
              <TabsTrigger value="context">LLM context ({debug.context.chunk_ids.length})</TabsTrigger>
            </TabsList>

            <TabsContent value="overview" className="mt-4 min-h-0 space-y-5 overflow-y-auto">
              <div className="rounded-lg bg-muted/60 p-3 text-sm">
                <p className="text-xs text-muted-foreground">Original query</p>
                <p className="font-medium">{question}</p>
                {debug.retrieval_query !== question && (
                  <p className="mt-1 text-xs text-muted-foreground">
                    Retrieval query (expanded with previous turn): {debug.retrieval_query}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2 text-sm">
                {debug.retrieval.evidence_sufficient ? (
                  <CheckCircle2 className="size-4 text-emerald-600" />
                ) : (
                  <XCircle className="size-4 text-amber-600" />
                )}
                <span className="font-medium">
                  Evidence gate: {debug.retrieval.evidence_sufficient ? "passed" : "refused"}
                </span>
                <span className="font-mono text-xs text-muted-foreground">({debug.retrieval.evidence_reason})</span>
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <Stat label="Total latency" value={formatMs(debug.latency_ms)} />
                <Stat label="Retrieval latency" value={formatMs(timings.total)} />
                <Stat label="First token" value={formatMs(debug.llm.first_token_ms ?? null)} />
                <Stat label="Generation" value={formatMs(debug.llm.generation_ms ?? null)} />
                <Stat
                  label="Provider / model"
                  value={debug.llm.provider ? `${debug.llm.provider}` : "not called"}
                  hint={debug.llm.model ?? debug.llm.skipped ?? undefined}
                />
                <Stat
                  label="Context tokens (est.)"
                  value={`${debug.context.context_tokens_est} / ${debug.context.token_budget}`}
                  hint="chunks sent vs. budget"
                />
                <Stat label="Prompt tokens (est.)" value={debug.llm.prompt_tokens_est ?? "—"} />
                <Stat label="Completion tokens (est.)" value={debug.llm.completion_tokens_est ?? "—"} />
              </div>
              <div>
                <p className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Retrieval timing</p>
                <div className="space-y-1.5">
                  {Object.entries(TIMING_LABELS).map(([key, label]) =>
                    timings[key] === undefined ? null : (
                      <div key={key} className="flex items-center gap-3 text-xs">
                        <span className="w-36 shrink-0 text-muted-foreground">{label}</span>
                        <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                          <div className="h-full rounded-full bg-primary" style={{ width: `${(timings[key] / maxTiming) * 100}%` }} />
                        </div>
                        <span className="w-16 text-right font-mono">{formatMs(timings[key])}</span>
                      </div>
                    ),
                  )}
                </div>
              </div>
              <div className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-2">
                <p>Embedder: <span className="font-mono text-foreground">{debug.retrieval.embedder}</span></p>
                <p>Reranker: <span className="font-mono text-foreground">{debug.retrieval.reranker ?? "disabled"}</span></p>
                {debug.invalid_citations_removed.length > 0 && (
                  <p className="text-amber-700 sm:col-span-2">
                    Removed invalid citation markers: {debug.invalid_citations_removed.map((i) => `[${i}]`).join(" ")}
                  </p>
                )}
                {debug.error && <p className="text-destructive sm:col-span-2">Provider error: {debug.error}</p>}
              </div>
            </TabsContent>

            <TabsContent value="candidates" className="mt-4 min-h-0 overflow-auto">
              <p className="mb-2 text-xs text-muted-foreground">
                Vector = cosine similarity (pgvector, HNSW). Lexical = ts_rank_cd (PostgreSQL full-text). Fused =
                reciprocal rank fusion (k=60). Rerank = cross-encoder logit. Final order is by rerank score.
              </p>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-10">#</TableHead>
                    <TableHead>Source</TableHead>
                    <TableHead>Vector</TableHead>
                    <TableHead>Lexical</TableHead>
                    <TableHead>Fused (RRF)</TableHead>
                    <TableHead>Rerank</TableHead>
                    <TableHead>Context</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {debug.retrieval.candidates.map((c) => (
                    <TableRow key={c.chunk_id} className={cn(contextIds.has(c.chunk_id) && "bg-emerald-50/60 dark:bg-emerald-950/20")}>
                      <TableCell className="font-mono text-xs">{c.final_rank}</TableCell>
                      <TableCell className="max-w-64">
                        <p className="truncate text-xs font-medium">{c.document_title}</p>
                        <p className="truncate text-[11px] text-muted-foreground">{sourceLocation(c.page_number, c.section_heading) || `chunk ${c.chunk_index}`}</p>
                      </TableCell>
                      <TableCell>{rankCell(c.vector_score, c.vector_rank)}</TableCell>
                      <TableCell>{rankCell(c.lexical_score, c.lexical_rank)}</TableCell>
                      <TableCell>{rankCell(c.fused_score, c.fused_rank, 4)}</TableCell>
                      <TableCell className="font-mono text-xs">{formatScore(c.rerank_score, 2)}</TableCell>
                      <TableCell>{contextStatus(c)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="context" className="mt-4 min-h-0 space-y-3 overflow-y-auto">
              {debug.context.chunk_ids.length === 0 && (
                <div className="flex items-center gap-2 rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                  <CircleSlash className="size-4" /> No chunks were sent to the model (the evidence gate refused).
                </div>
              )}
              {debug.context.chunk_ids.map((id, i) => {
                const c = debug.retrieval.candidates.find((x) => x.chunk_id === id);
                if (!c) return null;
                return (
                  <div key={id} className="rounded-lg border p-3">
                    <div className="mb-1 flex flex-wrap items-center gap-2 text-xs">
                      <Badge variant="secondary">[{i + 1}]</Badge>
                      <span className="font-medium">{c.document_title}</span>
                      <span className="text-muted-foreground">{sourceLocation(c.page_number, c.section_heading)}</span>
                      <span className="ml-auto font-mono text-muted-foreground">~{c.token_count} tok</span>
                    </div>
                    <p className="text-xs leading-relaxed text-muted-foreground">{c.preview}{c.preview.length >= 280 ? "…" : ""}</p>
                  </div>
                );
              })}
            </TabsContent>
          </Tabs>
        )}
      </SheetContent>
    </Sheet>
  );
}
