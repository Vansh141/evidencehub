"use client";

import { hasRole, ROLES, type Member, type Role } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { Loader2, Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { PageContainer, PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { queryKeys, useMe, useMembers, useSystemConfig } from "@/lib/queries";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b py-2.5 text-sm last:border-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-mono text-xs break-all">{value}</span>
    </div>
  );
}

export default function SettingsPage() {
  const me = useMe();
  const isAdmin = hasRole(me.data?.role, "admin");
  return (
    <PageContainer className="max-w-4xl">
      <PageHeader title="Settings" description="Your profile, workspace members and system configuration." />
      <Tabs defaultValue="profile">
        <TabsList>
          <TabsTrigger value="profile">Profile</TabsTrigger>
          <TabsTrigger value="members">Members</TabsTrigger>
          <TabsTrigger value="system">System</TabsTrigger>
        </TabsList>
        <TabsContent value="profile" className="mt-4">
          <Card>
            <CardHeader>
              <CardTitle>Profile</CardTitle>
              <CardDescription>Account details for the current workspace.</CardDescription>
            </CardHeader>
            <CardContent>
              {me.data ? (
                <>
                  <Row label="Name" value={me.data.user.full_name} />
                  <Row label="Email" value={me.data.user.email} />
                  <Row label="Workspace" value={me.data.organization.name} />
                  <Row label="Role" value={<Badge variant="secondary" className="capitalize">{me.data.role}</Badge>} />
                </>
              ) : (
                <Skeleton className="h-24 w-full" />
              )}
            </CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="members" className="mt-4">
          <MembersCard isAdmin={isAdmin} currentUserId={me.data?.user.id} />
        </TabsContent>
        <TabsContent value="system" className="mt-4">
          <SystemCard />
        </TabsContent>
      </Tabs>
    </PageContainer>
  );
}

function MembersCard({ isAdmin, currentUserId }: { isAdmin: boolean; currentUserId?: string }) {
  const members = useMembers();
  const queryClient = useQueryClient();

  async function changeRole(member: Member, role: Role) {
    try {
      await api.patch(`/organization/members/${member.user_id}`, { role });
      toast.success(`${member.full_name} is now ${role === "admin" ? "an" : "a"} ${role}`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.members });
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function remove(member: Member) {
    try {
      await api.delete(`/organization/members/${member.user_id}`);
      toast.success(`Removed ${member.full_name}`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.members });
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members</CardTitle>
        <CardDescription>
          Viewers can ask questions. Editors can also upload and delete documents. Admins manage members and see the
          retrieval debugger.
        </CardDescription>
        {isAdmin && <AddMemberDialog />}
      </CardHeader>
      <CardContent className="overflow-x-auto">
        {members.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead className="hidden sm:table-cell">Joined</TableHead>
                <TableHead>Role</TableHead>
                {isAdmin && <TableHead className="w-10" />}
              </TableRow>
            </TableHeader>
            <TableBody>
              {members.data?.map((m) => (
                <TableRow key={m.user_id}>
                  <TableCell>
                    <p className="font-medium">{m.full_name}</p>
                    <p className="text-xs text-muted-foreground">{m.email}</p>
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground sm:table-cell">{formatDate(m.joined_at)}</TableCell>
                  <TableCell>
                    {isAdmin ? (
                      <Select value={m.role} onValueChange={(v) => void changeRole(m, v as Role)}>
                        <SelectTrigger size="sm" className="w-28 capitalize" aria-label={`Role for ${m.full_name}`}>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {ROLES.map((r) => (
                            <SelectItem key={r} value={r} className="capitalize">
                              {r}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    ) : (
                      <Badge variant="secondary" className="capitalize">{m.role}</Badge>
                    )}
                  </TableCell>
                  {isAdmin && (
                    <TableCell>
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        disabled={m.user_id === currentUserId}
                        onClick={() => void remove(m)}
                        aria-label={`Remove ${m.full_name}`}
                      >
                        <Trash2 />
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function AddMemberDialog() {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [role, setRole] = useState<Role>("viewer");
  const [pending, setPending] = useState(false);

  async function submit(form: FormData) {
    setPending(true);
    const body = Object.fromEntries(form.entries()) as Record<string, string>;
    try {
      await api.post("/organization/members", { ...body, role, password: body.password || undefined });
      toast.success(`Added ${body.full_name}`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.members });
      setOpen(false);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" className="mt-2 w-fit">
          <UserPlus /> Add member
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add a member</DialogTitle>
          <DialogDescription>
            Existing accounts are added directly. For new accounts, set an initial password and share it securely. (No email
            is sent in this local build.)
          </DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            void submit(new FormData(e.currentTarget));
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="m-name">Full name</Label>
            <Input id="m-name" name="full_name" required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="m-email">Email</Label>
            <Input id="m-email" name="email" type="email" required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="m-password">Initial password (new accounts only)</Label>
            <Input id="m-password" name="password" type="password" minLength={10} autoComplete="new-password" />
          </div>
          <div className="space-y-1.5">
            <Label>Role</Label>
            <Select value={role} onValueChange={(v) => setRole(v as Role)}>
              <SelectTrigger className="w-full capitalize">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ROLES.map((r) => (
                  <SelectItem key={r} value={r} className="capitalize">
                    {r}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <DialogFooter>
            <Button type="submit" disabled={pending}>
              {pending && <Loader2 className="animate-spin" />} Add member
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function SystemCard() {
  const config = useSystemConfig();
  const c = config.data;
  if (!c) return <Skeleton className="h-64 w-full" />;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Language model</CardTitle>
          <CardDescription>Configured via LLM_PROVIDER. Secrets are never shown.</CardDescription>
        </CardHeader>
        <CardContent>
          <Row label="Configured" value={c.llm.configured} />
          <Row label="Active provider" value={c.llm.active_provider ?? c.llm.error ?? "—"} />
          <Row label="Model" value={c.llm.model ?? "—"} />
          <Row label="Anthropic key set" value={c.llm.anthropic_configured ? "yes" : "no"} />
          <Row label="Ollama URL" value={c.llm.ollama_base_url ?? "—"} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Retrieval</CardTitle>
          <CardDescription>Local models, no paid APIs.</CardDescription>
        </CardHeader>
        <CardContent>
          <Row label="Embeddings" value={`${c.embedding.model} (${c.embedding.dimensions}d)`} />
          <Row label="Reranker" value={c.reranker.enabled ? c.reranker.model : "disabled"} />
          {Object.entries(c.retrieval).map(([k, v]) => (
            <Row key={k} label={k.replaceAll("_", " ")} value={v} />
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Ingestion</CardTitle>
        </CardHeader>
        <CardContent>
          {Object.entries(c.chunking).map(([k, v]) => (
            <Row key={k} label={`chunk ${k.replaceAll("_", " ")}`} value={v} />
          ))}
          <Row label="Max upload" value={`${c.uploads.max_mb} MB`} />
          <Row label="Allowed types" value={c.uploads.allowed_file_types.join(", ")} />
          <Row label="Queue" value={c.queue_backend} />
          <Row label="Storage" value={c.storage_backend} />
        </CardContent>
      </Card>
    </div>
  );
}
