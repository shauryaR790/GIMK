const KEY = 'ad_pos_staff_session';
const DESK_KEY = 'gk_pos_desk';

export type DeskMode = 'owner' | 'employee' | 'trainer';

export const DESK_HOMES: Record<DeskMode, string> = {
  owner: '/pos',
  employee: '/pos',
  trainer: '/pos/backend/trainer-requests',
};

export const EMPLOYEE_LINKS = [
  { to: '/pos', label: 'Dashboard', end: true },
  { to: '/pos/backend/bookings', label: 'Bookings' },
  { to: '/pos/backend/people', label: 'Active users' },
  { to: '/pos/backend/quickplans', label: 'Quick plans' },
  { to: '/pos/backend/facilities', label: 'Activities' },
  { to: '/pos/backend/manage-activities', label: 'Manage activities' },
  { to: '/pos/backend/maintenance', label: 'Maintenance' },
] as const;

/** Trainer desk: coaching requests, own slots, inventory, maintenance only. */
export const TRAINER_LINKS = [
  { to: '/pos/backend/trainer-requests', label: 'Requests', end: false },
  { to: '/pos/backend/manage-activities', label: 'Manage activities', end: false },
  { to: '/pos/backend/maintenance', label: 'Maintenance', end: false },
] as const;

const TRAINER_PATH_PREFIXES = [
  '/pos/backend/trainer-requests',
  '/pos/backend/manage-activities',
  '/pos/backend/inventory',
  '/pos/backend/maintenance',
  '/pos/login',
] as const;

export const ACTIVE_USER_TABS = [
  { id: 'all', label: 'All', to: '/pos/backend/people' },
  { id: 'in', label: 'In now', to: '/pos/backend/people?tab=in' },
] as const;

export function peopleTabId(pathname: string, tab: string | null) {
  if (pathname.includes('/membership-requests')) return 'requests';
  if (pathname.includes('/plans') && !pathname.includes('/people')) return 'plans';
  if (tab === 'review') return 'all';
  return tab || 'all';
}

export function deskModeFromRole(role: string | null | undefined): DeskMode {
  if (role === 'COACH') return 'trainer';
  if (role === 'SUPER_ADMIN' || role === 'MANAGER') return 'owner';
  return 'employee';
}

export function trainerPathAllowed(pathname: string) {
  const path = pathname.split('?')[0] || pathname;
  return TRAINER_PATH_PREFIXES.some((prefix) => path === prefix || path.startsWith(`${prefix}/`));
}

export function deskLinksFor(mode: DeskMode) {
  return mode === 'trainer' ? TRAINER_LINKS : EMPLOYEE_LINKS;
}

export function markStaffSession() {
  try {
    sessionStorage.setItem(KEY, '1');
  } catch {
    /* ignore */
  }
}

export function setDeskMode(mode: DeskMode) {
  try {
    sessionStorage.setItem(DESK_KEY, mode);
  } catch {
    /* ignore */
  }
}

export function getDeskMode(): DeskMode {
  try {
    const value = sessionStorage.getItem(DESK_KEY);
    if (value === 'employee' || value === 'trainer' || value === 'owner') return value;
  } catch {
    /* ignore */
  }
  return 'owner';
}

export function hasDeskMode() {
  try {
    const value = sessionStorage.getItem(DESK_KEY);
    return value === 'employee' || value === 'trainer' || value === 'owner';
  } catch {
    return false;
  }
}

export function clearStaffSession() {
  try {
    sessionStorage.removeItem(KEY);
    sessionStorage.removeItem(DESK_KEY);
  } catch {
    /* ignore */
  }
}

export function hasStaffSession() {
  try {
    return sessionStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

export function isTrainerDesk(role?: string | null) {
  return role === 'COACH' || getDeskMode() === 'trainer';
}

export function deskAccountName(role?: string | null, name?: string | null) {
  if (isTrainerDesk(role)) return 'Trainer';
  const value = (name || '').trim();
  if (role === 'SUPER_ADMIN' || role === 'MANAGER' || role === 'staff') return 'Admin';
  return value || 'Staff';
}

export function deskRaisedBy(actor?: string | null, trainerNames: string[] = []) {
  const value = (actor || '').trim();
  if (!value) return '—';
  const lower = value.toLowerCase();
  if (lower === 'admin' || lower === 'staff' || lower === 'gymkhana manager') return 'Admin';
  if (lower === 'trainer') return 'Trainer';
  if (trainerNames.some((name) => name.trim().toLowerCase() === lower)) return 'Trainer';
  return value;
}

export function isPeopleListPath(pathname: string) {
  return /\/backend\/people\/?$/.test(pathname);
}

export function deskLinkActive(to: string, pathname: string, end = false) {
  if (end || to === '/pos') return pathname === '/pos' || pathname.endsWith('/pos');
  if (to === '/pos/backend/people') {
    return pathname.startsWith('/pos/backend/people')
      || pathname.startsWith('/pos/backend/visitors')
      || pathname.startsWith('/pos/backend/memberships')
      || pathname.startsWith('/pos/backend/membership-requests')
      || pathname.startsWith('/pos/backend/plans');
  }
  if (to === '/pos/backend/memberships') {
    return pathname.startsWith('/pos/backend/memberships') || pathname.startsWith('/pos/backend/plans');
  }
  if (to === '/pos/backend/classes') {
    return pathname.startsWith('/pos/backend/classes')
      || pathname.startsWith('/pos/backend/trainers')
      || pathname.startsWith('/pos/backend/participants');
  }
  if (to === '/pos/backend/trainer-requests') {
    return pathname.startsWith('/pos/backend/trainer-requests');
  }
  if (to === '/pos/backend/manage-activities') {
    return pathname.startsWith('/pos/backend/manage-activities');
  }
  return pathname.startsWith(to);
}

/** Resolve the communications sub-page from the current POS URL. */
export function communicationsTabId(pathname: string) {
  const match = pathname.match(/\/backend\/communications(?:\/([^/]+))?/);
  const segment = match?.[1];
  if (!segment) return 'overview';
  if (segment === 'reports') return 'reports';
  return segment;
}
