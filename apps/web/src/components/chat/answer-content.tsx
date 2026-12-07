"use client";

import type { Citation } from "@evidencehub/shared";
import { cn } from "cn";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/**
 * Renders an assistant answer as Markdown (HTML is NOT allowed: react-markdown escapes it,
 * which matters because answers quote untrusted document text) and turns [n] markers into
 * clickable citation buttons.
 */
export function AnswerContent({
  content,
  citations,
  streaming,
  onCite,
}: {
  content: string;
  citations: Citation[];
  streaming?: boolean;
  onCite: (citation: Citation) => void;
}) {
  const byIndex = new Map(citations.map((c) => [c.index, c]));
  const markdown = content.replace(/\[(\d{1,2})\](?!\()/g, "[$1](#cite-$1)");

  return (
    <div className={cn("answer-prose", streaming && "streaming-caret")}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith("#cite-")) {
              const index = Number(href.slice(6));
              const citation = byIndex.get(index);
              return (
                <button
                  type="button"
                  disabled={!citation}
                  onClick={() => citation && onCite(citation)}
                  title={citation ? `${citation.document_title}` : "Source"}
                  aria-label={`Source ${index}${citation ? `: ${citation.document_title}` : ""}`}
                  className="mx-0.5 inline-flex h-4.5 min-w-4.5 -translate-y-px items-center justify-center rounded-md bg-primary/10 px-1 align-baseline text-[11px] font-semibold text-primary transition-colors hover:bg-primary/20 disabled:cursor-default disabled:opacity-60"
                >
                  {index}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-primary underline">
                {children}
              </a>
            );
          },
        }}
      >
        {markdown}
      </ReactMarkdown>
    </div>
  );
}
