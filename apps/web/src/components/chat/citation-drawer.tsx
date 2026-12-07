"use client";

import type { ChunkItem, Citation } from "@evidencehub/shared";
import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { formatScore, relevanceLabel } from "@/lib/format";

function Highlighted({ text, snippet }: { text: string; snippet: string }) {
  const needle = snippet.replace(/…$/, "").slice(0, 160);
  const at = needle ? text.indexOf(needle.slice(0, 80)) : -1;
  if (at === -1) return <>{text}</>;
  const end = Math.min(text.length, at + snippet.replace(/…$/, "").length);
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded bg-amber-200/70 px-0.5 text-foreground dark:bg-amber-500/30">{text.slice(at, end)}</mark>
      {text.slice(end)}
    </>
  );
}

export function CitationDrawer({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const chunks = useQuery({
    queryKey: ["documents", citation?.document_id, "chunks"],
    queryFn: () => api.get<ChunkItem[]>(`/documents/${citation?.document_id}/chunks`),
    enabled: Boolean(citation),
    staleTime: 5 * 60_000,
  });
  const chunk = chunks.data?.find((c) => c.id === citation?.chunk_id);
  const relevance = relevanceLabel(citation?.relevance ?? null);

  return (
    <Sheet open={Boolean(citation)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-lg">
        {citation && (
          <>
            <SheetHeader className="border-b">
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <FileText className="size-3.5" /> Source [{citation.index}]
              </div>
              <SheetTitle className="text-base">{citation.document_title}</SheetTitle>
              <SheetDescription asChild>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {citation.page_number && <Badge variant="secondary">Page {citation.page_number}</Badge>}
                  {citation.section_heading && (
                    <Badge variant="outline" className="max-w-full truncate">
                      {citation.section_heading}
                    </Badge>
                  )}
                </div>
              </SheetDescription>
            </SheetHeader>
            <div className="flex-1 space-y-5 overflow-y-auto p-4">
              <section>
                <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Matching excerpt</h3>
                <blockquote className="border-l-2 border-primary pl-3 text-sm leading-relaxed">“{citation.snippet}”</blockquote>
              </section>
              <section className="flex items-center justify-between rounded-lg border p-3 text-sm">
                <div>
                  <p className={relevance.tone + " font-medium"}>{relevance.label}</p>
                  <p className="text-xs text-muted-foreground">Cross-encoder rerank score (higher is better)</p>
                </div>
                <span className="font-mono text-lg">{formatScore(citation.relevance, 2)}</span>
              </section>
              <Separator />
              <section>
                <h3 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Full passage</h3>
                {chunks.isPending ? (
                  <div className="space-y-2">
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-11/12" />
                    <Skeleton className="h-4 w-4/5" />
                  </div>
                ) : chunk ? (
                  <p className="text-sm leading-relaxed whitespace-pre-wrap text-muted-foreground">
                    <Highlighted text={chunk.content} snippet={citation.snippet} />
                  </p>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    This passage is no longer available (the document may have been re-ingested or deleted).
                  </p>
                )}
                {chunk && (
                  <p className="mt-3 text-xs text-muted-foreground">
                    Chunk #{chunk.chunk_index} · ~{chunk.token_count} tokens
                  </p>
                )}
              </section>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
