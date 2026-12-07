"use client";

import { hasRole } from "@evidencehub/shared";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  CheckCircle2,
  Cpu,
  FileText,
  FlaskConical,
  MessagesSquare,
  Users,
} from "lucide-react";
import Link from "next/link";

import { StatusBadge } from "@/components/documents/status-badge";
import { PageContainer, PageHeader } from "@/components/page-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/format";
import { useMe, useSystemConfig, useWorkspaceStats } from "@/lib/queries";

function StatCard({ label, value, icon: Icon, hint }: { label: string; value?: number; icon: React.ComponentType<{ className?: string }>; hint?: string }) {
  return (
    <Card size="sm">
      <CardContent className="flex items-start justify-between">
        <div>
          <p className="text-sm text-muted-foreground">{label}</p>
          {value === undefined ? <Skeleton className="mt-1 h-7 w-12" /> : <p className="text-2xl font-semibold">{value}</p>}
          {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
        </div>
        <Icon className="size-4 text-muted-foreground" />
      </CardContent>
    </Card>
  );
}

export default function WorkspacePage() {
  const me = useMe();
  const stats = useWorkspaceStats();
  const config = useSystemConfig();
  const s = stats.data;
  const canUpload = hasRole(me.data?.role, "editor");
  const llm = config.data?.llm;

  return (
    <PageContainer>
      <PageHeader
        title={`Welcome back${me.data ? `, ${me.data.user.full_name.split(" ")[0]}` : ""}`}
        description={me.data ? `${me.data.organization.name} · you are ${me.data.role === "admin" ? "an" : "a"} ${me.data.role}` : undefined}
        actions={
          <Button asChild>
            <Link href="/chat">
              <MessagesSquare /> Ask a question
            </Link>
          </Button>
        }
      />

      {llm?.demo_mode && (
        <Alert>
          <Cpu />
          <AlertTitle>Demo mode: no language model configured</AlertTitle>
          <AlertDescription>
            Retrieval, citations and the debugger work fully. Answers quote the best passages verbatim instead of
            writing a summary. Start Ollama (free, local) or set ANTHROPIC_API_KEY for generated answers.
          </AlertDescription>
        </Alert>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Documents" value={s?.documents_total} icon={FileText} hint={s ? `${s.documents_ready} ready` : undefined} />
        <StatCard label="Indexed chunks" value={s?.chunks_total} icon={Boxes} hint="with embeddings + full-text" />
        <StatCard label="Your conversations" value={s?.conversations_total} icon={MessagesSquare} />
        <StatCard label="Members" value={s?.members_total} icon={Users} />
      </div>

      {s && s.documents_failed > 0 && (
        <Alert variant="destructive">
          <AlertTriangle />
          <AlertTitle>{s.documents_failed} document{s.documents_failed === 1 ? "" : "s"} failed to ingest</AlertTitle>
          <AlertDescription>
            <Link className="underline" href="/documents">Review the errors on the Documents page.</Link>
          </AlertDescription>
        </Alert>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Recently added</CardTitle>
            <CardDescription>The latest documents in this workspace.</CardDescription>
          </CardHeader>
          <CardContent>
            {!s ? (
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
              </div>
            ) : s.recent_documents.length === 0 ? (
              <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
                No documents yet.{" "}
                {canUpload && <Link className="font-medium text-primary hover:underline" href="/documents">Upload your first one.</Link>}
              </div>
            ) : (
              <ul className="divide-y">
                {s.recent_documents.map((d) => (
                  <li key={d.id} className="flex items-center gap-3 py-2.5">
                    <FileText className="size-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{d.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {d.file_type.toUpperCase()} · {formatDate(d.created_at)}
                        {d.uploaded_by ? ` · ${d.uploaded_by.full_name}` : ""}
                      </p>
                    </div>
                    <StatusBadge status={d.status} />
                  </li>
                ))}
              </ul>
            )}
            <Button variant="ghost" size="sm" asChild className="mt-2">
              <Link href="/documents">
                All documents <ArrowRight />
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>How answers are built</CardTitle>
            <CardDescription>Every step is visible in the retrieval debugger.</CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="space-y-3 text-sm">
              {[
                ["Hybrid search", "Vector similarity (pgvector) + PostgreSQL full-text search."],
                ["Rank fusion", "Reciprocal rank fusion merges both result lists."],
                ["Rerank", "A local cross-encoder rescores the top candidates."],
                ["Evidence gate", "Weak evidence → “not found”, without calling the model."],
                ["Cited answer", "Only retrieved passages go to the model; citations are validated."],
              ].map(([title, body], i) => (
                <li key={title} className="flex gap-3">
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                    {i + 1}
                  </span>
                  <span>
                    <span className="font-medium">{title}.</span> <span className="text-muted-foreground">{body}</span>
                  </span>
                </li>
              ))}
            </ol>
            <div className="mt-4 flex items-center gap-2 rounded-lg bg-muted/50 p-2.5 text-xs text-muted-foreground">
              {llm?.active_provider ? <CheckCircle2 className="size-3.5 text-emerald-600" /> : <Cpu className="size-3.5" />}
              Model: {llm?.active_provider ? `${llm.active_provider} · ${llm.model}` : "loading…"}
            </div>
            <Button variant="ghost" size="sm" asChild className="mt-2">
              <Link href="/evaluation">
                <FlaskConical /> See retrieval quality
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </PageContainer>
  );
}
