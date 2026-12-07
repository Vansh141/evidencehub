"use client";

import { hasRole, type Me } from "@evidencehub/shared";
import { useQueryClient } from "@tanstack/react-query";
import { cn } from "cn";
import {
  Check,
  ChevronsUpDown,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  MessagesSquare,
  Plus,
  Settings,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Logo } from "@/components/logo";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, errorMessage } from "@/lib/api";
import { initials } from "@/lib/format";
import { queryKeys, useConversations, useMe } from "@/lib/queries";

const NAV = [
  { href: "/workspace", label: "Workspace", icon: LayoutDashboard },
  { href: "/chat", label: "Chat", icon: MessagesSquare },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/evaluation", label: "Evaluation", icon: FlaskConical },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const me = useMe();
  // The drawer remembers the path it was opened on, so navigating closes it.
  const [drawerPath, setDrawerPath] = useState<string | null>(null);
  const mobileOpen = drawerPath === pathname;
  const setMobileOpen = (open: boolean) => setDrawerPath(open ? pathname : null);

  const unauthorized = me.error instanceof ApiError && me.error.status === 401;
  useEffect(() => {
    if (unauthorized) router.replace("/login");
  }, [unauthorized, router]);

  if (me.isPending || unauthorized) return <ShellSkeleton />;
  if (me.isError) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="font-medium">Can&apos;t load your workspace</p>
        <p className="max-w-sm text-sm text-muted-foreground">{errorMessage(me.error)}</p>
        <Button variant="outline" onClick={() => void me.refetch()}>
          Try again
        </Button>
      </div>
    );
  }

  const sidebar = <SidebarContent me={me.data} pathname={pathname} />;
  return (
    <div className="flex h-dvh overflow-hidden">
      <aside className="hidden w-64 shrink-0 border-r bg-sidebar md:flex md:flex-col">{sidebar}</aside>
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-72 bg-sidebar p-0">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <div className="flex h-full flex-col">{sidebar}</div>
        </SheetContent>
      </Sheet>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center gap-2 border-b px-3 md:hidden">
          <Button variant="ghost" size="icon" aria-label="Open navigation" onClick={() => setMobileOpen(true)}>
            <Menu />
          </Button>
          <Logo />
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}

function SidebarContent({ me, pathname }: { me: Me; pathname: string }) {
  return (
    <>
      <div className="flex h-14 items-center px-4">
        <Link href="/workspace">
          <Logo />
        </Link>
      </div>
      <div className="px-3 pb-2">
        <OrgSwitcher me={me} />
      </div>
      <nav className="space-y-0.5 px-3" aria-label="Main">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-sidebar-accent text-sidebar-accent-foreground"
                  : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
              )}
            >
              <Icon className="size-4" />
              {label}
            </Link>
          );
        })}
      </nav>
      <ConversationList pathname={pathname} />
      <UserMenu me={me} />
    </>
  );
}

function OrgSwitcher({ me }: { me: Me }) {
  const queryClient = useQueryClient();
  const router = useRouter();

  async function switchTo(orgId: string) {
    try {
      const next = await api.post<Me>("/auth/switch-organization", { organization_id: orgId });
      queryClient.clear();
      queryClient.setQueryData(queryKeys.me, next);
      router.push("/workspace");
      toast.success(`Switched to ${next.organization.name}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center gap-2 rounded-lg border bg-background px-2.5 py-2 text-left text-sm shadow-xs hover:bg-muted/60"
        >
          <span className="flex size-6 items-center justify-center rounded-md bg-muted text-xs font-semibold">
            {initials(me.organization.name)}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{me.organization.name}</span>
            <span className="block text-xs text-muted-foreground capitalize">{me.role}</span>
          </span>
          <ChevronsUpDown className="size-4 text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-60">
        <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
        {me.memberships.map((m) => (
          <DropdownMenuItem
            key={m.organization.id}
            onSelect={() => m.organization.id !== me.organization.id && void switchTo(m.organization.id)}
          >
            <span className="flex-1 truncate">{m.organization.name}</span>
            <Badge variant="outline" className="capitalize">
              {m.role}
            </Badge>
            {m.organization.id === me.organization.id && <Check className="size-4" />}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ConversationList({ pathname }: { pathname: string }) {
  const conversations = useConversations();
  return (
    <div className="mt-4 flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between px-5 pb-1">
        <span className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Recent chats</span>
        <Button variant="ghost" size="icon-xs" asChild aria-label="New chat">
          <Link href="/chat">
            <Plus />
          </Link>
        </Button>
      </div>
      <ScrollArea className="min-h-0 flex-1 px-3">
        {conversations.isPending && (
          <div className="space-y-2 p-2">
            <Skeleton className="h-4 w-4/5" />
            <Skeleton className="h-4 w-3/5" />
          </div>
        )}
        {conversations.data?.length === 0 && (
          <p className="px-2 py-1 text-xs text-muted-foreground">No conversations yet.</p>
        )}
        <ul className="space-y-0.5 pb-2">
          {conversations.data?.map((c) => {
            const active = pathname === `/chat/${c.id}`;
            return (
              <li key={c.id}>
                <Link
                  href={`/chat/${c.id}`}
                  className={cn(
                    "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm",
                    active ? "bg-sidebar-accent font-medium" : "text-muted-foreground hover:bg-sidebar-accent/60",
                  )}
                  title={c.title}
                >
                  <MessageSquare className="size-3.5 shrink-0" />
                  <span className="truncate">{c.title}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </ScrollArea>
    </div>
  );
}

function UserMenu({ me }: { me: Me }) {
  const router = useRouter();
  const queryClient = useQueryClient();

  async function signOut() {
    try {
      await api.post("/auth/signout");
    } finally {
      queryClient.clear();
      router.replace("/login");
    }
  }

  return (
    <div className="border-t p-3">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="flex w-full items-center gap-2.5 rounded-lg p-1.5 text-left hover:bg-sidebar-accent/60">
            <Avatar className="size-8">
              <AvatarFallback>{initials(me.user.full_name)}</AvatarFallback>
            </Avatar>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium">{me.user.full_name}</span>
              <span className="block truncate text-xs text-muted-foreground">{me.user.email}</span>
            </span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          <DropdownMenuLabel className="font-normal">
            Signed in as <span className="font-medium">{me.user.email}</span>
            <div className="mt-1">
              <Badge variant={hasRole(me.role, "admin") ? "default" : "secondary"} className="capitalize">
                {me.role}
              </Badge>
            </div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild>
            <Link href="/settings">
              <Settings /> Settings
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => void signOut()}>
            <LogOut /> Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

function ShellSkeleton() {
  return (
    <div className="flex h-dvh">
      <div className="hidden w-64 space-y-3 border-r bg-sidebar p-4 md:block">
        <Skeleton className="h-8 w-36" />
        <Skeleton className="h-11 w-full" />
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-8 w-full" />
        ))}
      </div>
      <div className="flex-1 space-y-4 p-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 w-full" />
      </div>
    </div>
  );
}
