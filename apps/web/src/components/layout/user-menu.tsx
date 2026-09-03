'use client';

import type { CurrentUser } from '@salience/contracts';
import { ChevronsUpDown, LogOut, ShieldCheck, UserRound } from 'lucide-react';
import Link from 'next/link';
import { useTransition } from 'react';

import { Avatar, AvatarFallback, initialsFrom } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { logoutAction } from '@/features/auth/actions';
import { RoleGate } from '@/features/auth/components/role-gate';

/**
 * Identity and the way out.
 *
 * The role is shown, not just the name. In a system where what you can see
 * depends on your role, "why can I not do X" is answered fastest by making the
 * answer permanently visible.
 *
 * Signing out runs the same Server Action the account screen uses, inside a
 * transition so the menu reflects that something is happening rather than
 * appearing to ignore the click while the request is in flight.
 */
export function UserMenu({ user }: { user: CurrentUser }) {
  const [pending, startTransition] = useTransition();

  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="hover:bg-accent/60 focus-visible:ring-ring/40 ease-pulse flex items-center gap-2 rounded-lg py-1 pl-1 pr-2 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2">
        <Avatar>
          <AvatarFallback>{initialsFrom(user.full_name)}</AvatarFallback>
        </Avatar>
        <span className="hidden max-w-[10rem] truncate text-sm font-medium sm:inline">
          {user.full_name}
        </span>
        <ChevronsUpDown className="text-muted-foreground size-3.5 shrink-0" aria-hidden />
        <span className="sr-only">Open account menu</span>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel>Signed in</DropdownMenuLabel>

        <div className="px-2 pb-2">
          <p className="truncate text-sm font-medium">{user.full_name}</p>
          <p className="text-muted-foreground truncate text-xs">{user.email}</p>
          <Badge variant="outline" className="mt-2 gap-1.5">
            <ShieldCheck className="size-3" aria-hidden />
            {user.role}
          </Badge>
        </div>

        <DropdownMenuSeparator />

        <DropdownMenuItem asChild>
          <Link href="/account">
            <UserRound aria-hidden />
            Account &amp; sessions
          </Link>
        </DropdownMenuItem>

        <RoleGate permissions={user.permissions} permission="audit:read">
          <DropdownMenuItem asChild>
            <Link href="/settings/audit">
              <ShieldCheck aria-hidden />
              Audit log
            </Link>
          </DropdownMenuItem>
        </RoleGate>

        <DropdownMenuSeparator />

        <DropdownMenuItem
          destructive
          disabled={pending}
          onSelect={(event) => {
            // Radix would close the menu and unmount the transition mid-flight.
            event.preventDefault();
            startTransition(() => {
              void logoutAction();
            });
          }}
        >
          <LogOut aria-hidden />
          {pending ? 'Signing out…' : 'Sign out'}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
