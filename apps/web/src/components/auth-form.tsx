"use client";

import type { Me } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Logo } from "@/components/logo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, errorMessage } from "@/lib/api";
import { queryKeys } from "@/lib/queries";

const DEMO_ACCOUNTS = [
  { email: "admin@example.com", role: "Admin" },
  { email: "editor@example.com", role: "Editor" },
  { email: "viewer@example.com", role: "Viewer" },
];
const DEMO_PASSWORD = "demo-password-123";
const SHOW_DEMO = process.env.NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS !== "false";

export function AuthForm({ mode }: { mode: "signin" | "signup" }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  async function submit(form: FormData) {
    setPending(true);
    setError(null);
    setFieldErrors({});
    const payload = Object.fromEntries(form.entries());
    try {
      const me = await api.post<Me>(mode === "signin" ? "/auth/signin" : "/auth/signup", payload);
      queryClient.setQueryData(queryKeys.me, me);
      router.replace("/workspace");
    } catch (err) {
      if (err instanceof ApiError && err.code === "validation_error") {
        const issues = (err.details.issues ?? []) as { field: string; message: string }[];
        setFieldErrors(Object.fromEntries(issues.map((i) => [i.field, i.message])));
        setError("Please fix the highlighted fields.");
      } else {
        setError(errorMessage(err));
      }
      setPending(false);
    }
  }

  function fillDemo(email: string) {
    const form = document.getElementById("auth-form") as HTMLFormElement | null;
    if (!form) return;
    (form.elements.namedItem("email") as HTMLInputElement).value = email;
    (form.elements.namedItem("password") as HTMLInputElement).value = DEMO_PASSWORD;
  }

  const isSignup = mode === "signup";
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-muted/40 px-4 py-10">
      <Logo className="mb-8 text-lg" />
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-xl">{isSignup ? "Create your workspace" : "Sign in"}</CardTitle>
          <CardDescription>
            {isSignup
              ? "Start a new organization. You'll be its admin."
              : "Answers grounded in your company's documents."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            id="auth-form"
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              void submit(new FormData(event.currentTarget));
            }}
          >
            {isSignup && (
              <>
                <Field label="Full name" name="full_name" autoComplete="name" error={fieldErrors.full_name} />
                <Field label="Organization name" name="organization_name" error={fieldErrors.organization_name} />
              </>
            )}
            <Field label="Work email" name="email" type="email" autoComplete="email" error={fieldErrors.email} />
            <Field
              label="Password"
              name="password"
              type="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              hint={isSignup ? "At least 10 characters." : undefined}
              error={fieldErrors.password}
            />
            {error && (
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" className="w-full" size="lg" disabled={pending}>
              {pending && <Loader2 className="animate-spin" />}
              {isSignup ? "Create workspace" : "Sign in"}
            </Button>
          </form>
          <p className="mt-4 text-center text-sm text-muted-foreground">
            {isSignup ? "Already have an account? " : "New to EvidenceHub? "}
            <Link className="font-medium text-primary hover:underline" href={isSignup ? "/login" : "/signup"}>
              {isSignup ? "Sign in" : "Create a workspace"}
            </Link>
          </p>
        </CardContent>
      </Card>
      {!isSignup && SHOW_DEMO && (
        <div className="mt-6 w-full max-w-sm rounded-xl border bg-background p-4 text-sm">
          <p className="font-medium">Local demo accounts</p>
          <p className="mb-3 text-xs text-muted-foreground">
            Development-only credentials. Password: <code className="font-mono">{DEMO_PASSWORD}</code>
          </p>
          <div className="flex flex-wrap gap-2">
            {DEMO_ACCOUNTS.map((account) => (
              <Button key={account.email} variant="outline" size="sm" type="button" onClick={() => fillDemo(account.email)}>
                {account.role}
              </Button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Field({
  label,
  name,
  type = "text",
  autoComplete,
  hint,
  error,
}: {
  label: string;
  name: string;
  type?: string;
  autoComplete?: string;
  hint?: string;
  error?: string;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={name}>{label}</Label>
      <Input id={name} name={name} type={type} autoComplete={autoComplete} required aria-invalid={Boolean(error)} />
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}
