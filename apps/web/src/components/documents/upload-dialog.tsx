"use client";

import { ACCEPTED_EXTENSIONS, type DocumentItem, type Role } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { cn } from "cn";
import { CheckCircle2, FileUp, Loader2, UploadCloud, XCircle } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { errorMessage, uploadFile } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import { queryKeys, useSystemConfig } from "@/lib/queries";

type Item = { file: File; progress: number; state: "pending" | "uploading" | "done" | "error"; error?: string };

export function UploadDialog() {
  const queryClient = useQueryClient();
  const config = useSystemConfig();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Item[]>([]);
  const [accessRole, setAccessRole] = useState<Role>("viewer");
  const [dragging, setDragging] = useState(false);
  const busy = items.some((i) => i.state === "uploading");
  const maxMb = config.data?.uploads.max_mb ?? 25;

  function addFiles(files: FileList | File[]) {
    setItems((prev) => [
      ...prev.filter((i) => i.state !== "done"),
      ...Array.from(files).map((file) => ({ file, progress: 0, state: "pending" as const })),
    ]);
  }

  function update(index: number, patch: Partial<Item>) {
    setItems((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  }

  async function uploadAll() {
    for (const [index, item] of items.entries()) {
      if (item.state !== "pending") continue;
      if (item.file.size > maxMb * 1024 * 1024) {
        update(index, { state: "error", error: `Larger than ${maxMb} MB.` });
        continue;
      }
      update(index, { state: "uploading" });
      const form = new FormData();
      form.append("file", item.file);
      form.append("access_role", accessRole);
      try {
        await uploadFile<DocumentItem>("/documents", form, (p) => update(index, { progress: p }));
        update(index, { state: "done", progress: 1 });
      } catch (err) {
        update(index, { state: "error", error: errorMessage(err) });
      }
    }
    void queryClient.invalidateQueries({ queryKey: queryKeys.allDocuments });
    void queryClient.invalidateQueries({ queryKey: queryKeys.stats });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (busy) return;
        setOpen(next);
        if (!next) setItems([]);
      }}
    >
      <DialogTrigger asChild>
        <Button>
          <FileUp /> Upload documents
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Upload documents</DialogTitle>
          <DialogDescription>
            PDF, DOCX, Markdown, TXT or HTML, up to {maxMb} MB each. Files are parsed, chunked and indexed in the background.
          </DialogDescription>
        </DialogHeader>
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            addFiles(e.dataTransfer.files);
          }}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-8 text-center transition-colors",
            dragging ? "border-primary bg-primary/5" : "hover:border-primary/40 hover:bg-muted/40",
          )}
        >
          <UploadCloud className="mb-2 size-7 text-muted-foreground" />
          <p className="text-sm font-medium">Drop files here or click to browse</p>
          <p className="text-xs text-muted-foreground">Duplicates are detected by content hash.</p>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={ACCEPTED_EXTENSIONS}
            className="hidden"
            data-testid="file-input"
            onChange={(e) => {
              if (e.target.files) addFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
        {items.length > 0 && (
          <ul className="max-h-56 space-y-2 overflow-y-auto">
            {items.map((item, i) => (
              <li key={`${item.file.name}-${i}`} className="rounded-lg border p-2.5 text-sm">
                <div className="flex items-center gap-2">
                  {item.state === "done" && <CheckCircle2 className="size-4 text-emerald-600" />}
                  {item.state === "error" && <XCircle className="size-4 text-destructive" />}
                  {item.state === "uploading" && <Loader2 className="size-4 animate-spin" />}
                  {item.state === "pending" && <FileUp className="size-4 text-muted-foreground" />}
                  <span className="min-w-0 flex-1 truncate font-medium">{item.file.name}</span>
                  <span className="text-xs text-muted-foreground">{formatBytes(item.file.size)}</span>
                </div>
                {item.state === "uploading" && <Progress value={item.progress * 100} className="mt-2 h-1.5" />}
                {item.error && <p className="mt-1 text-xs text-destructive">{item.error}</p>}
                {item.state === "done" && <p className="mt-1 text-xs text-muted-foreground">Uploaded. Ingestion started.</p>}
              </li>
            ))}
          </ul>
        )}
        <div className="space-y-1.5">
          <Label>Who can retrieve this content?</Label>
          <Select value={accessRole} onValueChange={(v) => setAccessRole(v as Role)}>
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="viewer">Everyone in the workspace</SelectItem>
              <SelectItem value="editor">Editors and admins only</SelectItem>
              <SelectItem value="admin">Admins only</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)} disabled={busy}>
            Close
          </Button>
          <Button onClick={() => void uploadAll()} disabled={busy || !items.some((i) => i.state === "pending")}>
            {busy && <Loader2 className="animate-spin" />} Upload
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
