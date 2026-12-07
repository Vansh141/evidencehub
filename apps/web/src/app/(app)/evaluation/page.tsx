"use client";

import { hasRole, type EvalResult, type EvalRun } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { cn } from "cn";
import { CheckCircle2, FlaskConical, Loader2, Play, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState, PageContainer, PageHeader } from "@/components/page-header";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { formatDateTime, formatMs, formatPercent } from "@/lib/format";
import { queryKeys, useEvalRun, useEvalRuns, useMe } from "@/lib/queries";

const METRICS: { key: keyof EvalRun["summary"]; label: string; help: string; lowerIsBetter?: boolean }[] = [
  { key: "recall_at_k", label: "Recall@k", help: "Expected source documents found in the top-k chunks" },
  { key: "section_recall_at_k", label: "Section recall@k", help: "…and the exact page/section matched" },
  { key: "mrr", label: "MRR", help: "Mean reciprocal rank of the first correct chunk" },
  { key: "unsupported_refusal_rate", label: "Refusal rate", help: "Unsupported questions correctly refused" },
  { key: "false_refusal_rate", label: "False refusals", help: "Answerable questions wrongly refused", lowerIsBetter: true },
];

const CATEGORY_STYLES: Record<string, string> = {
  factual: "bg-sky-50 text-sky-700 dark:bg-sky-950/40 dark:text-sky-400",
  multi_hop: "bg-violet-50 text-violet-700 dark:bg-violet-950/40 dark:text-violet-400",
  ambiguous: "bg-muted text-muted-foreground",
  unsupported: "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-400",
  conflicting: "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400",
};

function outcome(r: EvalResult): { ok: boolean | null; text: string } {
  if (r.correct_refusal !== undefined) return { ok: r.correct_refusal, text: r.correct_refusal ? "Refused" : "Not refused" };
  if (r.recall !== undefined) {
    if (r.false_refusal) return { ok: false, text: "Wrongly refused" };
    return { ok: (r.section_recall ?? 0) === 1, text: `recall ${formatPercent(r.recall)} · section ${formatPercent(r.section_recall)}` };
  }
  return { ok: null, text: r.evidence_sufficient ? "Answered (manual review)" : "Refused (manual review)" };
}

export default function EvaluationPage() {
  const me = useMe();
  const queryClient = useQueryClient();
  const runs = useEvalRuns();
  const [selected, setSelected] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const runId = selected ?? runs.data?.[0]?.id ?? null;
  const run = useEvalRun(runId);
  const isAdmin = hasRole(me.data?.role, "admin");

  async function runEval() {
    setRunning(true);
    try {
      const result = await api.post<EvalRun>("/evaluation/runs");
      queryClient.setQueryData(queryKeys.evalRun(result.id), result);
      await queryClient.invalidateQueries({ queryKey: queryKeys.evalRuns });
      setSelected(result.id);
      toast.success("Evaluation finished");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setRunning(false);
    }
  }

  const summary = run.data?.summary;
  return (
    <PageContainer>
      <PageHeader
        title="Evaluation"
        description="Retrieval quality on the bundled 25-question dataset (factual, multi-hop, ambiguous, unsupported, conflicting)."
        actions={
          <>
            {runs.data && runs.data.length > 0 && (
              <Select value={runId ?? undefined} onValueChange={setSelected}>
                <SelectTrigger className="w-52" aria-label="Select run">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {runs.data.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {formatDateTime(r.created_at)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            {isAdmin && (
              <Button onClick={() => void runEval()} disabled={running}>
                {running ? <Loader2 className="animate-spin" /> : <Play />} Run evaluation
              </Button>
            )}
          </>
        }
      />
      <Alert>
        <FlaskConical />
        <AlertTitle>How to read this</AlertTitle>
        <AlertDescription>
          The dataset targets the sample knowledge base (run <code className="font-mono">make ingest-samples</code>). Runs here
          measure retrieval and the evidence gate for this workspace; <code className="font-mono">make eval</code> also scores
          generated answers and gates CI against <code className="font-mono">evals/baseline.json</code>.
        </AlertDescription>
      </Alert>

      {runs.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : !runId ? (
        <EmptyState
          icon={FlaskConical}
          title="No evaluation runs yet"
          description={isAdmin ? "Run the evaluation to measure retrieval quality in this workspace." : "An admin can run the evaluation."}
        />
      ) : !summary ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <>
          <div className="flex items-center gap-2 text-sm">
            {summary.baseline?.passed ? (
              <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">
                <CheckCircle2 /> Baseline passed
              </Badge>
            ) : (
              <Badge variant="destructive">
                <XCircle /> Below baseline
              </Badge>
            )}
            <span className="text-muted-foreground">
              {summary.questions} questions · k = {summary.k} · retrieval p50 {formatMs(summary.retrieval_latency_ms.p50)} · p95{" "}
              {formatMs(summary.retrieval_latency_ms.p95)}
            </span>
          </div>
          {summary.baseline && summary.baseline.failures.length > 0 && (
            <Alert variant="destructive">
              <AlertDescription>{summary.baseline.failures.join("; ")}</AlertDescription>
            </Alert>
          )}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            {METRICS.map((m) => {
              const value = summary[m.key] as number | null;
              const min = summary.baseline?.thresholds.min?.[m.key as string];
              const max = summary.baseline?.thresholds.max?.[m.key as string];
              return (
                <Card key={m.key} size="sm">
                  <CardContent>
                    <p className="text-sm text-muted-foreground">{m.label}</p>
                    <p className="text-2xl font-semibold">{m.key === "mrr" ? (value ?? 0).toFixed(2) : formatPercent(value)}</p>
                    <p className="text-xs text-muted-foreground">{m.help}</p>
                    {(min !== undefined || max !== undefined) && (
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        Baseline {min !== undefined ? `≥ ${m.key === "mrr" ? min : formatPercent(min)}` : `≤ ${formatPercent(max)}`}
                      </p>
                    )}
                  </CardContent>
                </Card>
              );
            })}
          </div>
          <Card>
            <CardHeader>
              <CardTitle>Per-question results</CardTitle>
              <CardDescription>Top-ranked source and outcome for each evaluation question.</CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-14">ID</TableHead>
                    <TableHead>Question</TableHead>
                    <TableHead className="hidden md:table-cell">Top source</TableHead>
                    <TableHead>Outcome</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Latency</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {run.data?.results?.map((r) => {
                    const o = outcome(r);
                    const top = r.top_chunks[0];
                    return (
                      <TableRow key={r.id}>
                        <TableCell className="font-mono text-xs">{r.id}</TableCell>
                        <TableCell className="max-w-md min-w-64 whitespace-normal">
                          <span className={cn("mr-2 inline-block rounded px-1.5 py-0.5 text-[10px] font-medium", CATEGORY_STYLES[r.category])}>
                            {r.category.replace("_", "-")}
                          </span>
                          <span className="text-sm">{r.question}</span>
                        </TableCell>
                        <TableCell className="hidden max-w-56 truncate text-xs text-muted-foreground md:table-cell">
                          {top ? `${top.document}${top.page ? ` · p.${top.page}` : ""}` : "—"}
                        </TableCell>
                        <TableCell>
                          <span
                            className={cn(
                              "inline-flex items-center gap-1 text-xs",
                              o.ok === true && "text-emerald-700",
                              o.ok === false && "text-rose-700",
                              o.ok === null && "text-muted-foreground",
                            )}
                          >
                            {o.ok === true && <CheckCircle2 className="size-3.5" />}
                            {o.ok === false && <XCircle className="size-3.5" />}
                            {o.text}
                          </span>
                        </TableCell>
                        <TableCell className="hidden text-right font-mono text-xs sm:table-cell">{formatMs(r.latency_ms)}</TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </PageContainer>
  );
}
