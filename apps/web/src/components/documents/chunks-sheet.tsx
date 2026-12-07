"use client";

import type { ChunkItem, DocumentItem } from "@evidencehub/shared";
import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

export function ChunksSheet({ document, onClose }: { document: DocumentItem | null; onClose: () => void }) {
  const chunks = useQuery({
    queryKey: ["documents", document?.id, "chunks"],
    queryFn: () => api.get<ChunkItem[]>(`/documents/${document?.id}/chunks`),
    enabled: Boolean(document),
  });
  return (
    <Sheet open={Boolean(document)} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-xl">
        <SheetHeader className="border-b">
          <SheetTitle>{document?.title}</SheetTitle>
          <SheetDescription>
            {document?.chunk_count} chunks · each keeps its page and section for precise citations
          </SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {chunks.isPending &&
            Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24 w-full" />)}
          {chunks.data?.map((c) => (
            <div key={c.id} className="rounded-lg border p-3">
              <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-xs">
                <Badge variant="secondary">#{c.chunk_index}</Badge>
                {c.page_number && <Badge variant="outline">Page {c.page_number}</Badge>}
                {c.section_heading && <span className="truncate text-muted-foreground">{c.section_heading}</span>}
                <span className="ml-auto font-mono text-muted-foreground">~{c.token_count} tok</span>
              </div>
              <p className="text-xs leading-relaxed whitespace-pre-wrap text-muted-foreground">{c.content}</p>
            </div>
          ))}
        </div>
      </SheetContent>
    </Sheet>
  );
}
