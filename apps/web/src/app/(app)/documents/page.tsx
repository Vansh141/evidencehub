"use client";

import { FILE_TYPES, hasRole, type DocumentItem } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { FileText, MoreHorizontal, RotateCcw, Search, Trash2, Eye, Lock } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { ChunksSheet } from "@/components/documents/chunks-sheet";
import { StatusBadge } from "@/components/documents/status-badge";
import { UploadDialog } from "@/components/documents/upload-dialog";
import { EmptyState, PageContainer, PageHeader } from "@/components/page-header";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { api, errorMessage } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";
import { queryKeys, useDocuments, useMe } from "@/lib/queries";

export default function DocumentsPage() {
  const me = useMe();
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const [fileType, setFileType] = useState("all");
  const deferredQ = useDeferredValue(q);
  const docs = useDocuments({
    q: deferredQ,
    status: status === "all" ? "" : status,
    file_type: fileType === "all" ? "" : fileType,
  });
  const [viewing, setViewing] = useState<DocumentItem | null>(null);
  const [deleting, setDeleting] = useState<DocumentItem | null>(null);
  const canEdit = hasRole(me.data?.role, "editor");
  const filtered = Boolean(deferredQ || status !== "all" || fileType !== "all");

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.allDocuments });
    void queryClient.invalidateQueries({ queryKey: queryKeys.stats });
  }

  async function retry(doc: DocumentItem) {
    try {
      await api.post(`/documents/${doc.id}/reingest`);
      toast.success(`Re-ingesting “${doc.title}”`);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    try {
      await api.delete(`/documents/${deleting.id}`);
      toast.success(`Deleted “${deleting.title}” and its ${deleting.chunk_count} chunks`);
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setDeleting(null);
    }
  }

  return (
    <PageContainer>
      <PageHeader
        title="Documents"
        description="The knowledge base every answer is grounded in. Scoped to your current workspace."
        actions={canEdit ? <UploadDialog /> : undefined}
      />

      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search by title or filename…"
            className="pl-8"
            aria-label="Search documents"
          />
        </div>
        <Select value={status} onValueChange={setStatus}>
          <SelectTrigger className="w-full sm:w-40" aria-label="Filter by status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            <SelectItem value="ready">Ready</SelectItem>
            <SelectItem value="processing">Processing</SelectItem>
            <SelectItem value="queued">Queued</SelectItem>
            <SelectItem value="failed">Failed</SelectItem>
          </SelectContent>
        </Select>
        <Select value={fileType} onValueChange={setFileType}>
          <SelectTrigger className="w-full sm:w-36" aria-label="Filter by type">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All types</SelectItem>
            {FILE_TYPES.map((t) => (
              <SelectItem key={t} value={t}>
                {t.toUpperCase()}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {docs.isError && (
        <Alert variant="destructive">
          <AlertDescription>{errorMessage(docs.error)}</AlertDescription>
        </Alert>
      )}

      {docs.isPending ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      ) : docs.data && docs.data.items.length === 0 ? (
        <EmptyState
          icon={FileText}
          title={filtered ? "No documents match your filters" : "No documents yet"}
          description={
            filtered
              ? "Try a different search or clear the filters."
              : canEdit
                ? "Upload your first policy, handbook or SOP to start asking questions."
                : "An editor or admin needs to upload documents first."
          }
          action={!filtered && canEdit ? <UploadDialog /> : undefined}
        />
      ) : (
        <div className="overflow-hidden rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40">
                <TableHead>Document</TableHead>
                <TableHead className="hidden md:table-cell">Type</TableHead>
                <TableHead className="hidden lg:table-cell">Size</TableHead>
                <TableHead className="hidden lg:table-cell">Uploaded</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden sm:table-cell text-right">Chunks</TableHead>
                <TableHead className="hidden xl:table-cell">Uploader</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {docs.data?.items.map((doc) => (
                <TableRow key={doc.id} data-testid="document-row">
                  <TableCell className="max-w-72">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-medium">{doc.title}</span>
                      {doc.access_role !== "viewer" && (
                        <Tooltip>
                          <TooltipTrigger>
                            <Lock className="size-3.5 text-muted-foreground" />
                          </TooltipTrigger>
                          <TooltipContent>Restricted to {doc.access_role}s and above</TooltipContent>
                        </Tooltip>
                      )}
                    </div>
                    <p className="truncate text-xs text-muted-foreground">{doc.filename}</p>
                    {doc.status === "failed" && doc.error_message && (
                      <p className="mt-1 text-xs text-destructive">{doc.error_message}</p>
                    )}
                  </TableCell>
                  <TableCell className="hidden md:table-cell">
                    <Badge variant="outline" className="font-mono uppercase">
                      {doc.file_type}
                    </Badge>
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground lg:table-cell">{formatBytes(doc.size_bytes)}</TableCell>
                  <TableCell className="hidden text-muted-foreground lg:table-cell">{formatDate(doc.created_at)}</TableCell>
                  <TableCell>
                    <StatusBadge status={doc.status} />
                  </TableCell>
                  <TableCell className="hidden text-right font-mono sm:table-cell">
                    {doc.status === "ready" ? doc.chunk_count : "—"}
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground xl:table-cell">
                    {doc.uploaded_by?.full_name ?? "System"}
                  </TableCell>
                  <TableCell>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${doc.title}`}>
                          <MoreHorizontal />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem disabled={doc.status !== "ready"} onSelect={() => setViewing(doc)}>
                          <Eye /> View chunks
                        </DropdownMenuItem>
                        {canEdit && (
                          <>
                            <DropdownMenuItem
                              disabled={doc.status === "processing" || doc.status === "queued"}
                              onSelect={() => void retry(doc)}
                            >
                              <RotateCcw /> Re-ingest
                            </DropdownMenuItem>
                            <DropdownMenuSeparator />
                            <DropdownMenuItem variant="destructive" onSelect={() => setDeleting(doc)}>
                              <Trash2 /> Delete
                            </DropdownMenuItem>
                          </>
                        )}
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="border-t bg-muted/20 px-4 py-2 text-xs text-muted-foreground">
            {docs.data?.total} document{docs.data?.total === 1 ? "" : "s"}
          </div>
        </div>
      )}

      <ChunksSheet document={viewing} onClose={() => setViewing(null)} />
      <AlertDialog open={Boolean(deleting)} onOpenChange={(o) => !o && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete “{deleting?.title}”?</AlertDialogTitle>
            <AlertDialogDescription>
              This permanently removes the file, its {deleting?.chunk_count ?? 0} chunks and their embeddings. Past
              answers that cited it will keep their text, but the source passage will no longer open.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => void confirmDelete()}>
              Delete document
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PageContainer>
  );
}
