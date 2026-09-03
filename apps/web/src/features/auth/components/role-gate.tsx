import type { Permission, Role } from '@salience/contracts';

/**
 * Hides controls the current user cannot use.
 *
 * This is UX, never security. It removes a button that would only produce a 403;
 * the API enforces the same rule independently, and is the only thing that
 * actually decides. Anyone can edit what a browser renders.
 *
 * Prefer `permission` over `role`: capabilities survive a role being renamed or
 * split, and they state what the control needs rather than who currently has it.
 */
interface RoleGateProps {
  children: React.ReactNode;
  /** The user's resolved permissions, from `GET /auth/me`. */
  permissions: Permission[];
  /** The user's role, only needed for the `roles` form of the check. */
  role?: Role;
  permission?: Permission;
  roles?: Role[];
  fallback?: React.ReactNode;
}

export function RoleGate({
  children,
  permissions,
  role,
  permission,
  roles,
  fallback = null,
}: RoleGateProps) {
  if (permission && !permissions.includes(permission)) return <>{fallback}</>;
  if (roles && (!role || !roles.includes(role))) return <>{fallback}</>;
  return <>{children}</>;
}
