import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent, type MouseEvent, type ReactNode } from 'react';
import { Link, Navigate, useNavigate, useOutletContext, useSearchParams, type NavigateFunction } from 'react-router-dom';
import QRCode from 'qrcode';
import { formatINR } from '../../../../shared/domain';
import { ARENA_SPORTS, arenaSlug } from '../../../../shared/activities';
import { priorityLabel } from '../../../../shared/maintenance';
import { api } from '../../../lib/api';
import { gymkhanaPublicOrigin, printActivityQr, printDoorQr } from '../../../lib/printQr';
import { useTitle } from '../../../lib/useTitle';
import { pushToast } from '../../../components/Toast';
import { PosLoading } from '../PosLoading';
import { getDeskMode } from '../staffSession';
import { ChromePagerTools, type BackendChromeContext } from '../odoo/OdooBackendLayout';
import { ChromeRecords, type BoardItem } from '../odoo/chrome';
import { BOOKING_STAGES, BOOKING_STATUS, BookingStages, bookingStageClass, Dropdown, describeAction, whenText } from './record';
import { JOIN_STATUS, joinPayment, type JoinRequest } from './forms';
type Member = {
  id: string;
  name: string;
  mobile: string;
  email: string;
  memberCode: string;
  membershipStatus: string;
  planName: string;
  expiresAt: string | null;
  accessInterest?: string;
  memberType?: string;
  memberTypeLabel?: string;
  address?: string;
  street?: string;
  city?: string;
  dob?: string;
  govtIdLabel?: string;
  coachName?: string;
  isMember?: boolean;
  hereNow?: string;
  hereSport?: string;
  lastInAt?: string;
  visits?: number;
  tappedToday?: boolean;
  consentStatus?: string;
  lastWhatsAppAt?: string;
  lastWhatsAppStatus?: string;
  hasUpcoming?: boolean;
};

type Facility = {
  id: string;
  name: string;
  sport: string;
  location: string;
  capacity: number;
  opensAt: string;
  closesAt: string;
  memberPrice: number;
  guestPrice: number;
  isAvailable: boolean;
  maintenanceStatus: string;
  visitorCount?: number;
  using?: { name: string; member: boolean; coach: string }[];
};

function facilityStage(facility: Facility) {
  const open = facility.isAvailable && facility.maintenanceStatus === 'OK';
  if (!open) return { label: 'Closed', className: 'gk-pill is-closed' };
  if ((facility.visitorCount ?? 0) >= facility.capacity) return { label: 'Fully occupied', className: 'gk-pill is-full' };
  return { label: 'Active', className: 'gk-pill is-active' };
}

type Plan = {
  id: string;
  name: string;
  durationDays: number;
  price: number;
  admissionFee?: number;
  depositFee?: number;
  description: string;
  facilityAccess: string;
  bookingPrivileges: string;
  discountBps: number;
  guestPasses: number;
  renewalDays: number;
  freezeDays: number;
  isActive: boolean;
};

type Booking = {
  id: string;
  memberName: string;
  sport: string;
  facility: string;
  facilityId: string;
  startAt: string;
  endAt: string;
  participants: number;
  amount: number;
  paymentStatus: string;
  status: string;
};

function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [ready, setReady] = useState(false);
  const reload = useCallback(async (options?: { background?: boolean }) => {
    if (!options?.background) setReady(false);
    try {
      setData(await api<T>(path));
      setError('');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not load this page.';
      setError(message);
      if (!options?.background) pushToast(message, 'err');
    } finally {
      if (!options?.background) setReady(true);
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    setError('');
    setReady(false);
    void reload();
  }, [path, reload]);
  return { data, error, reload, ready, loading: !ready };
}

function Shell({ title, children, loading }: { title: string; children: ReactNode; error?: string; loading?: boolean }) {
  useTitle(title);
  if (loading) {
    return (
      <section className="o-track">
        <PosLoading />
      </section>
    );
  }
  return (
    <section className="o-track">
      {children}
    </section>
  );
}

function take<T extends { id: string }>(rows: T[], page: BoardItem[]) {
  const map = new Map(rows.map((row) => [row.id, row]));
  return page.map((item) => map.get(item.id)).filter((row): row is T => Boolean(row));
}

function Head({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="o-track__hello">
      <h2>{title}</h2>
      {children ? <div className="gk-head-actions">{children}</div> : null}
    </header>
  );
}

const MEMBER_CSV_TEMPLATE = `name,mobile,email,plan,activity,trainer,notes
Asha Menon,9811110001,asha@example.com,Monthly,Badminton,,
Kabir Seth,9811110002,,Quarterly,Gym,,
`;

type MemberCsvIssue = { row: number; name: string; reason: string };
type MemberCsvResult = { created: number; skipped: number; errors: MemberCsvIssue[]; skippedRows: MemberCsvIssue[] };

function PeopleActions({
  addLabel,
  onAdd,
  onImported,
}: {
  addLabel: string;
  onAdd: () => void;
  onImported: () => Promise<void>;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const chrome = useOutletContext<BackendChromeContext>();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<MemberCsvResult | null>(null);

  function downloadTemplate() {
    const blob = new Blob([MEMBER_CSV_TEMPLATE], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'gymkhana-members.csv';
    link.click();
    URL.revokeObjectURL(url);
  }

  async function takeFile(file?: File | null) {
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      const csv = await file.text();
      const data = await api<MemberCsvResult>('/api/gym/members/import', { method: 'POST', body: JSON.stringify({ csv }) });
      setResult(data);
      setOpen(true);
      if (data.created) {
        pushToast(data.created === 1 ? '1 member added from CSV' : `${data.created} members added from CSV`);
        await onImported();
      } else if (!data.errors.length) {
        pushToast('No new members in that file.');
      }
    } catch (err) {
      pushToast(err instanceof Error ? err.message : 'Could not read that CSV.', 'err');
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  }

  return (
    <>
      <header className="o-track__hello gk-user-head">
        <button type="button" className="gk-btn" aria-expanded={open} disabled={busy} onClick={() => setOpen((value) => !value)}>
          {busy ? 'Uploading…' : 'Upload CSV'}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv,text/plain"
          hidden
          onChange={(event: ChangeEvent<HTMLInputElement>) => void takeFile(event.target.files?.[0])}
        />
        <ChromePagerTools
          search={chrome.search}
          setSearch={chrome.setSearch}
          pagerLabel={chrome.pagerLabel}
          pager={chrome.pager}
          view={chrome.view}
          setView={chrome.setView}
        />
        <button type="button" className="gk-btn" onClick={onAdd}>{addLabel}</button>
      </header>
      {open ? (
        <div className="gk-csv">
          <p>Upload a CSV of members. Needed columns are <strong>name</strong> and <strong>mobile</strong>. Optional: email, plan, activity, trainer, notes.</p>
          <div className="gk-csv__actions">
            <button type="button" className="gk-btn" onClick={downloadTemplate}>Download template</button>
            <button type="button" className="gk-btn" disabled={busy} onClick={() => fileRef.current?.click()}>Choose file</button>
          </div>
          {result ? (
            <>
              <p className="gk-csv__result">
                Added {result.created}. Skipped {result.skipped} already on file.
                {result.errors.length ? ` ${result.errors.length} row${result.errors.length === 1 ? '' : 's'} need a fix.` : ''}
              </p>
              {result.errors.length || result.skippedRows.length ? (
                <ul className="gk-csv__errors">
                  {result.errors.slice(0, 8).map((row) => (
                    <li key={`err-${row.row}-${row.reason}`}>Row {row.row} · {row.name} — {row.reason}</li>
                  ))}
                  {result.skippedRows.slice(0, 4).map((row) => (
                    <li key={`skip-${row.row}-${row.reason}`}>Row {row.row} · {row.name} — {row.reason}</li>
                  ))}
                </ul>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

/** Excel blanks were filled with 6900000xxx placeholders so DB rows stay unique. */
function phoneLabel(mobile?: string) {
  const digits = (mobile || '').replace(/\D/g, '');
  if (!digits) return '—';
  if (/^6900{4}\d+$/.test(digits) || digits.startsWith('6900000')) return '—';
  return mobile || '—';
}

function when(iso: string) {
  return new Date(iso).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', day: '2-digit', month: 'short' });
}

function dayLabel(ymd: string, today: string) {
  if (ymd === today) return 'Today';
  const noon = Date.parse(`${ymd}T12:00:00+05:30`);
  if (Date.parse(`${today}T12:00:00+05:30`) - noon === 86_400_000) return 'Yesterday';
  return new Date(noon).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short' });
}

function clock(iso: string) {
  return new Date(iso).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
}

function elapsed(iso: string, until?: string | null) {
  const ms = (until ? new Date(until).getTime() : Date.now()) - new Date(iso).getTime();
  const minutes = Math.max(0, Math.floor(ms / 60000));
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${String(minutes % 60).padStart(2, '0')}m`;
}

function stop(event: MouseEvent) {
  event.stopPropagation();
}

function memberProfilePath(id: string) {
  return `/pos/backend/people/${id}`;
}

function openMemberRow(event: MouseEvent<HTMLTableRowElement>, navigate: NavigateFunction, id: string) {
  const target = event.target as HTMLElement;
  if (target.closest('a, button, input, textarea, select, label')) return;
  navigate(memberProfilePath(id));
}

async function act(work: () => Promise<unknown>, done: string, reload: () => Promise<void>) {
  try {
    await work();
    pushToast(done);
    await reload();
  } catch (err) {
    pushToast(err instanceof Error ? err.message : 'That did not work.', 'err');
  }
}

const MEMBER_FILTERS = [
  { value: '', label: 'This tab' },
  { value: 'expired', label: 'Expired memberships' },
  { value: 'expiring7', label: 'Expiring in 7 days' },
  { value: 'expiring14', label: 'Expiring in 14 days' },
  { value: 'expiring30', label: 'Expiring in 30 days' },
  { value: 'registered_recent', label: 'Recently registered' },
  { value: 'renewed_recent', label: 'Recently renewed' },
  { value: 'upcoming_bookings', label: 'Upcoming bookings' },
  { value: 'no_upcoming', label: 'No upcoming bookings' },
  { value: 'with_trainer', label: 'Assigned to a trainer' },
  { value: 'no_trainer', label: 'No trainer' },
];

const MEMBER_TYPE_FILTERS = [
  { value: '', label: 'All types' },
  { value: 'general', label: 'General' },
  { value: 'life', label: 'Life' },
  { value: 'dependent', label: 'Dependent' },
  { value: 'corporate', label: 'Corporate' },
  { value: 'institutional', label: 'Institutional' },
];

function memberSeq(code?: string | null) {
  const digits = String(code || '').replace(/\D/g, '');
  return digits ? Number(digits) : Number.POSITIVE_INFINITY;
}

function sortMembersByCode(list: Member[]) {
  return [...list].sort((a, b) => memberSeq(a.memberCode) - memberSeq(b.memberCode) || a.name.localeCompare(b.name));
}

function foldSearch(value: string) {
  return value
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function memberSearchParts(member: Member) {
  const foldedName = foldSearch(member.name);
  const tokens = foldedName.split(' ').filter(Boolean);
  const compactName = foldedName.replace(/\s+/g, '');
  const code = foldSearch(member.memberCode || '').replace(/\s+/g, '');
  const codeDigits = String(member.memberCode || '').replace(/\D/g, '').replace(/^0+/, '');
  const phone = String(member.mobile || '').replace(/\D/g, '');
  return { foldedName, tokens, compactName, code, codeDigits, phone };
}

function memberMatchesQuery(member: Member, raw: string) {
  const query = foldSearch(raw);
  if (!query) return true;
  const parts = memberSearchParts(member);
  const compactQuery = query.replace(/\s+/g, '');
  const queryDigits = raw.replace(/\D/g, '').replace(/^0+/, '');
  if (parts.foldedName.includes(query) || parts.compactName.includes(compactQuery)) return true;
  if (parts.code.includes(compactQuery) || (queryDigits.length >= 2 && (parts.codeDigits.includes(queryDigits) || parts.phone.includes(queryDigits)))) return true;
  return query.split(' ').filter(Boolean).every((token) => (
    parts.tokens.some((part) => part === token || part.startsWith(token) || part.includes(token))
    || parts.compactName.includes(token)
    || parts.code.includes(token)
    || parts.phone.includes(token)
  ));
}

function memberSearchRank(member: Member, raw: string) {
  const query = foldSearch(raw);
  const compactQuery = query.replace(/\s+/g, '');
  const parts = memberSearchParts(member);
  const last = query.split(' ').filter(Boolean).at(-1) || query;
  if (parts.compactName === compactQuery || parts.foldedName === query) return 0;
  if (parts.foldedName.startsWith(query) || parts.compactName.startsWith(compactQuery)) return 1;
  if (parts.tokens.some((token) => token === last || token.startsWith(last))) return 2;
  if (parts.foldedName.includes(query) || parts.compactName.includes(compactQuery)) return 3;
  if (parts.code === compactQuery || parts.code.includes(compactQuery) || parts.codeDigits === compactQuery) return 4;
  return 5;
}

export function MembersPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const tab = (params.get('tab') || 'all') as string;
  const rawTab = params.get('tab');
  const [extraFilter, setExtraFilter] = useState('');
  const [memberType, setMemberType] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [sport, setSport] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const tabFilter = tab === 'in' ? 'in' : tab === 'members' ? 'ACTIVE' : tab === 'expiring' ? 'expiring' : 'all';
  const filter = extraFilter || tabFilter;
  const query = new URLSearchParams({ filter });
  if (memberType) query.set('memberType', memberType);
  if (sport) query.set('sport', sport);
  if (from) query.set('from', from);
  if (to) query.set('to', to);
  const people = useLoad<{ members: Member[] }>(`/api/gym/members?${query.toString()}`);
  const plansLoad = useLoad<{ plans: Plan[] }>('/api/gym/plans');
  const facs = useLoad<{ facilities: Facility[] }>('/api/gym/facilities');
  const members = sortMembersByCode(people.data?.members ?? []);
  const plans = plansLoad.data?.plans ?? [];
  const sports = Array.from(new Set((facs.data?.facilities ?? []).map((row) => row.sport).filter(Boolean))).sort();
  useEffect(() => {
    if (tab === 'requests' || tab === 'review' || tab === 'plans') return;
    const timer = window.setInterval(() => { void people.reload({ background: true }); }, 8000);
    return () => window.clearInterval(timer);
  }, [tab, people.reload]);
  if (rawTab && rawTab !== 'all' && rawTab !== 'in') {
    return <Navigate to="/pos/backend/people" replace />;
  }
  if (tab === 'requests') {
    return (
      <Shell title="Active users">
        <PeopleActions
          addLabel="Add member"
          onAdd={() => navigate('/pos/backend/people/new')}
          onImported={people.reload}
        />
        <JoinRequestsList route="STAFF" embedded />
      </Shell>
    );
  }
  const error = tab === 'plans' ? plansLoad.error : people.error;
  const loading = tab === 'plans' ? plansLoad.loading : people.loading;
  return (
    <Shell title="Active users" error={error} loading={loading}>
      <PeopleActions
        addLabel={tab === 'plans' ? 'Create plan' : 'Add member'}
        onAdd={() => navigate(tab === 'plans' ? '/pos/backend/plans/new' : '/pos/backend/people/new')}
        onImported={people.reload}
      />
      {tab === 'in' ? (
        <div className="gk-toolbar" style={{ marginBottom: 12 }}>
          <button
            type="button"
            className="gk-btn gk-btn--primary"
            onClick={() => {
              void printDoorQr().catch((err: unknown) => pushToast(err instanceof Error ? err.message : 'Could not print the QR.'));
            }}
          >
            Print QR
          </button>
        </div>
      ) : null}
      {tab !== 'in' && tab !== 'plans' ? (
        <div className="gk-comms-filters">
          <Dropdown label="Type" value={memberType} options={MEMBER_TYPE_FILTERS} onChange={(value) => { setMemberType(value); setPicked([]); }} />
          <Dropdown label="Filter" value={extraFilter} options={MEMBER_FILTERS} onChange={(value) => { setExtraFilter(value); setPicked([]); }} />
          <Dropdown label="Sport" value={sport} options={[{ value: '', label: 'Any sport' }, ...sports.map((row) => ({ value: row, label: row }))]} onChange={setSport} />
          <label>Registered from <input type="date" value={from} onChange={(event) => setFrom(event.target.value)} /></label>
          <label>to <input type="date" value={to} onChange={(event) => setTo(event.target.value)} /></label>
        </div>
      ) : null}
      {tab === 'plans' ? (
        <ChromeRecords
          loaded={plansLoad.ready}
          items={plans.map((plan) => ({
            id: plan.id,
            title: plan.name,
            subtitle: `Admission ${formatINR(plan.admissionFee ?? 0)} · Deposit ${formatINR(plan.depositFee ?? 0)} · Yearly ${formatINR(plan.price)}`,
            meta: plan.isActive ? 'Active plan' : 'Off',
            href: `/pos/backend/plans/${plan.id}`,
          }))}
          empty="No plans yet — create one from this page"
        >
          {(page) => (
            <table className="o-be-table gk-table">
              <thead>
                <tr>
                  <th>Plan</th>
                  <th>Admission</th>
                  <th>Deposit</th>
                  <th>Yearly</th>
                  <th>Days</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {take(plans, page).map((plan) => (
                  <tr key={plan.id} className="is-link" onClick={() => navigate(`/pos/backend/plans/${plan.id}`)}>
                    <td>
                      <strong>{plan.name}</strong>
                      <div className="gk-muted">{plan.description || '—'}</div>
                    </td>
                    <td>{formatINR(plan.admissionFee ?? 0)}</td>
                    <td>{formatINR(plan.depositFee ?? 0)}</td>
                    <td>{formatINR(plan.price)}</td>
                    <td>{plan.durationDays}</td>
                    <td>{plan.isActive ? 'Active' : 'Off'}</td>
                    <td className="gk-actions" onClick={stop}>
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm"
                        onClick={() => void act(() => api(`/api/gym/plans/${plan.id}`, { method: 'PATCH', body: JSON.stringify({ ...plan, isActive: !plan.isActive }) }), plan.isActive ? 'Plan turned off' : 'Plan turned on', plansLoad.reload)}
                      >
                        {plan.isActive ? 'Turn off' : 'Turn on'}
                      </button>
                    </td>
                  </tr>
                ))}
                {!plans.length ? <tr><td colSpan={7} className="o-be-table__empty">No plans yet — create one from this page</td></tr> : null}
              </tbody>
            </table>
          )}
        </ChromeRecords>
      ) : (
        <ChromeRecords
          pageSize={300}
          loaded={people.ready}
          items={members.map((member) => ({
            id: member.id,
            title: member.name,
            subtitle: `${member.mobile} ${member.memberCode} ${member.memberTypeLabel || member.accessInterest || ''} ${member.address || member.city || ''} ${member.govtIdLabel ?? ''} ${member.hereSport || member.hereNow || ''} ${member.consentStatus ?? ''}`,
            meta: member.hereNow
              ? `${member.hereSport || member.accessInterest || 'In'} · ${member.hereNow}`
              : member.memberTypeLabel || member.planName || member.membershipStatus,
            href: memberProfilePath(member.id),
            onOpen: () => navigate(memberProfilePath(member.id)),
            when: member.lastInAt || undefined,
          }))}
          empty={tab === 'in' ? 'No one is in yet — they appear here after they scan the door QR' : 'No members yet — add one from this page'}
        >
          {(page) => (
            <table className="o-be-table gk-table">
              <thead>
                <tr>
                  {tab === 'in' ? (
                    <>
                      <th>Name</th>
                      <th>Activity</th>
                      <th>Facility</th>
                      <th>Phone</th>
                      <th>In since</th>
                      <th />
                    </>
                  ) : (
                    <>
                      <th />
                      <th>Name</th>
                      <th>Type</th>
                      <th>Phone</th>
                      <th>Email</th>
                      <th>Address</th>
                      <th>Member ID</th>
                      <th>Plan</th>
                      <th>Expires</th>
                      <th />
                    </>
                  )}
                </tr>
              </thead>
              <tbody>
                {take(members, page).map((member) => (
                  <tr
                    key={member.id}
                    className="is-link"
                    tabIndex={0}
                    role="link"
                    onClick={(event) => openMemberRow(event, navigate, member.id)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        navigate(memberProfilePath(member.id));
                      }
                    }}
                  >
                    {tab === 'in' ? (
                      <>
                        <td>
                          <Link className="gk-row-link" to={memberProfilePath(member.id)} onClick={stop}>
                            <strong>{member.name}</strong>
                          </Link>
                          <div className="gk-muted">{member.memberCode || 'Member'}</div>
                        </td>
                        <td>{member.hereSport || member.accessInterest || '—'}</td>
                        <td><strong>{member.hereNow || '—'}</strong></td>
                        <td>{phoneLabel(member.mobile)}</td>
                        <td>{member.lastInAt ? when(member.lastInAt) : '—'}</td>
                        <td className="gk-actions" onClick={stop}>
                          {phoneLabel(member.mobile) !== '—' ? (
                            <a className="gk-btn gk-btn--sm" href={`tel:+91${(member.mobile || '').replace(/\D/g, '').slice(-10)}`}>Call</a>
                          ) : null}
                          <Link className="gk-btn gk-btn--sm" to={memberProfilePath(member.id)} onClick={stop}>Profile</Link>
                        </td>
                      </>
                    ) : (
                      <>
                        <td className="gk-actions" onClick={stop}>
                          <input
                            type="checkbox"
                            checked={picked.includes(member.id)}
                            aria-label={`Select ${member.name}`}
                            onChange={() => setPicked((current) => current.includes(member.id) ? current.filter((id) => id !== member.id) : [...current, member.id])}
                          />
                        </td>
                        <td>
                          <Link className="gk-row-link" to={memberProfilePath(member.id)} onClick={stop}>
                            <strong>{member.name}</strong>
                          </Link>
                          <div className="gk-muted">{member.hereNow ? `${member.hereSport || member.accessInterest || 'In'} · ${member.hereNow}` : member.memberCode}{member.isMember ? ' · Member' : ''}</div>
                        </td>
                        <td>{member.memberTypeLabel || member.accessInterest || '—'}</td>
                        <td>{phoneLabel(member.mobile)}</td>
                        <td>{member.email || '—'}</td>
                        <td className="gk-wrap">{member.address || member.street || member.city || '—'}</td>
                        <td>{member.memberCode || '—'}</td>
                        <td>{member.planName || member.membershipStatus || '—'}</td>
                        <td>{member.expiresAt ? member.expiresAt.slice(0, 10) : '—'}</td>
                        <td className="gk-actions" onClick={stop}>
                          <Link className="gk-btn gk-btn--sm" to={memberProfilePath(member.id)} onClick={stop}>Profile</Link>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
                {people.ready && !members.length ? (
                  <tr>
                    <td colSpan={tab === 'in' ? 6 : 10} className="o-be-table__empty">
                      {tab === 'in'
                        ? 'No one is in yet — they appear here after they scan the door QR'
                        : 'No members yet — add one from this page'}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          )}
        </ChromeRecords>
      )}
    </Shell>
  );
}

type ArenaPerson = { id: string; name: string; inside: boolean };
type ArenaBoard = { sport: string; slug: string; facilityId: string; inside: number; people: ArenaPerson[] };

function arenaPeople(people: ArenaPerson[]) {
  return [...people].sort((left, right) => Number(right.inside) - Number(left.inside) || left.name.localeCompare(right.name));
}

export function FacilitiesPage() {
  const navigate = useNavigate();
  const { data, error, reload, loading } = useLoad<{ facilities: Facility[] }>('/api/gym/facilities');
  const boardLoad = useLoad<{ boards: ArenaBoard[] }>('/api/gym/activities');
  const [codes, setCodes] = useState<Record<string, string>>({});
  const facilities = data?.facilities ?? [];
  const boards = boardLoad.data?.boards ?? [];
  useEffect(() => {
    const timer = window.setInterval(() => {
      void reload({ background: true });
      void boardLoad.reload({ background: true });
    }, 8000);
    return () => window.clearInterval(timer);
  }, [reload, boardLoad.reload]);
  useEffect(() => {
    const origin = gymkhanaPublicOrigin();
    for (const board of boardLoad.data?.boards ?? []) {
      void QRCode.toDataURL(`${origin}/in/${board.slug}`, { margin: 0, width: 108 }).then((url) => {
        setCodes((current) => (current[board.slug] === url ? current : { ...current, [board.slug]: url }));
      });
    }
  }, [boardLoad.data]);
  return (
    <Shell title="Activities" error={error || boardLoad.error} loading={loading || boardLoad.loading}>
      <Head title="Activities">
        <button
          type="button"
          className="gk-btn gk-btn--primary"
          onClick={() => {
            void printDoorQr().catch((err: unknown) => pushToast(err instanceof Error ? err.message : 'Could not print the QR.'));
          }}
        >
          Print QR
        </button>
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/facilities/new')}>Add facility</button>
      </Head>
      <div className="gk-arenas">
        {boards.map((board) => {
          const people = arenaPeople(board.people);
          return (
          <article key={board.sport} className="gk-arena">
            <header className="gk-arena__head">
              <div>
                <h3>{board.sport}</h3>
                <p>{board.inside} in · {board.people.length} registered</p>
              </div>
              <div className="gk-arena__qr">
                {codes[board.slug] ? <img src={codes[board.slug]} alt={`Scan with camera to enter ${board.sport}`} width={72} height={72} /> : <span className="gk-arena__qr-slot" />}
                <em>Camera</em>
                <button type="button" className="gk-btn gk-btn--sm" onClick={() => void printActivityQr(board.sport, board.slug)}>Print</button>
              </div>
            </header>
            <button
              type="button"
              className={`gk-arena__field is-${arenaSlug(board.sport)}`}
              aria-label={`${board.sport} court`}
              onClick={() => board.facilityId && navigate(`/pos/backend/facilities/${board.facilityId}`)}
            >
              <span className="gk-arena__paint" />
              <span className="gk-arena__mark" />
              <span className="gk-arena__gear" />
            </button>
            <div className="gk-arena__people" aria-label={`${board.inside} in, ${board.people.length} registered on ${board.sport}`}>
              {people.map((person) => (
                <span
                  key={person.id}
                  className={`gk-dot${person.inside ? ' is-in' : ''}`}
                  title={`${person.name}${person.inside ? ' · in' : ' · out'}`}
                />
              ))}
            </div>
          </article>
          );
        })}
      </div>
      <ChromeRecords
        items={facilities.map((facility) => ({
          id: facility.id,
          title: facility.name,
          subtitle: facility.sport,
          meta: facility.isAvailable && facility.maintenanceStatus === 'OK' ? 'Open' : 'Blocked',
          href: `/pos/backend/facilities/${facility.id}`,
        }))}
        empty="No facilities yet — add one from this page"
      >
        {(page) => (
          <table className="o-be-table gk-table">
            <thead>
              <tr><th>Facility</th><th>Timings</th><th>People</th><th>Amount</th><th>Status</th><th /></tr>
            </thead>
            <tbody>
              {take(facilities, page).map((facility) => {
                const open = facility.isAvailable && facility.maintenanceStatus === 'OK';
                const stage = facilityStage(facility);
                const people = facility.using ?? [];
                return (
                  <tr key={facility.id} className="is-link" onClick={() => navigate(`/pos/backend/facilities/${facility.id}`)}>
                    <td><strong>{facility.name}</strong><div className="gk-muted">{facility.location}</div></td>
                    <td>{facility.opensAt}–{facility.closesAt}</td>
                    <td>
                      {facility.visitorCount ?? 0}
                      {people.map((person) => (
                        <div key={person.name} className="gk-muted">{person.name} · {person.member ? 'Member' : 'Visitor'}</div>
                      ))}
                    </td>
                    <td>{formatINR(facility.memberPrice)}<div className="gk-muted">{formatINR(facility.guestPrice)} guest</div></td>
                    <td><span className={stage.className}>{stage.label}</span></td>
                    <td className="gk-actions" onClick={stop}>
                      {open ? <button type="button" className="gk-btn gk-btn--sm" onClick={() => navigate(`/pos/backend/bookings/new?facility=${facility.id}`)}>Book</button> : null}
                      {open ? (
                        <button
                          type="button"
                          className="gk-btn gk-btn--sm"
                          onClick={() => void act(() => api(`/api/gym/facilities/${facility.id}/maintenance`, { method: 'POST', body: JSON.stringify({ title: 'Blocked', block: true }) }), `${facility.name} blocked`, reload)}
                        >
                          Block
                        </button>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
              {!facilities.length ? <tr><td colSpan={6} className="o-be-table__empty">No facilities yet — add one from this page</td></tr> : null}
            </tbody>
          </table>
        )}
      </ChromeRecords>
    </Shell>
  );
}

export function QuickPlansPage() {
  const navigate = useNavigate();
  const { data, error, reload, loading } = useLoad<{ plans: Plan[] }>('/api/gym/plans');
  const plans = (data?.plans ?? []).filter((plan) => plan.isActive);
  useEffect(() => {
    const timer = window.setInterval(() => { void reload({ background: true }); }, 15000);
    return () => window.clearInterval(timer);
  }, [reload]);
  return (
    <Shell title="Quick plans" error={error} loading={loading}>
      <Head title="Quick plans">
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/people?tab=plans')}>Manage plans</button>
        <button type="button" className="gk-btn gk-btn--primary" onClick={() => navigate('/pos/backend/plans/new')}>Create plan</button>
      </Head>
      <div className="gk-quickplans">
        {plans.map((plan) => (
          <button
            key={plan.id}
            type="button"
            className="gk-plan-card"
            onClick={() => navigate(`/pos/backend/plans/${plan.id}`)}
          >
            <h3>{plan.name}</h3>
            <p>{plan.description || 'Membership plan'}</p>
            <dl>
              <div><dt>Admission</dt><dd>{formatINR(plan.admissionFee ?? 0)}</dd></div>
              <div><dt>Deposit</dt><dd>{formatINR(plan.depositFee ?? 0)}</dd></div>
              <div><dt>Yearly</dt><dd>{formatINR(plan.price)}</dd></div>
            </dl>
            <span className="gk-plan-card__meta">{plan.durationDays} days</span>
          </button>
        ))}
        {!plans.length ? <p className="o-be-table__empty gk-empty-line">No active plans yet — create one from Manage plans</p> : null}
      </div>
    </Shell>
  );
}

export function BookingsPage() {
  const navigate = useNavigate();
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const [date, setDate] = useState(today);
  const [facilityId, setFacilityId] = useState('');
  const [view, setView] = useState<'day' | 'week'>('day');
  const [stage, setStage] = useState('all');
  const [confirmingId, setConfirmingId] = useState('');
  const facilities = useLoad<{ facilities: Facility[] }>('/api/gym/facilities');
  const path = `/api/gym/bookings?date=${view === 'day' ? date : ''}&facilityId=${facilityId}`;
  const { data, error, reload: reloadBookings, loading: bookingsLoading } = useLoad<{ bookings: Booking[] }>(path);
  const { data: pendingData, error: pendingError, reload: reloadPending, loading: pendingLoading } = useLoad<{ requests: JoinRequest[] }>('/api/gym/join-requests?route=STAFF');
  const pendingSessions = useMemo(
    () => (pendingData?.requests ?? []).filter((row) => row.kind === 'SESSION' && (row.status === 'NEW' || row.status === 'CONTACTED')),
    [pendingData],
  );
  useEffect(() => {
    const timer = window.setInterval(() => {
      void reloadPending({ background: true });
      void reloadBookings({ background: true });
    }, 5000);
    return () => window.clearInterval(timer);
  }, [reloadBookings, reloadPending]);
  const rows = useMemo(() => {
    const list = data?.bookings ?? [];
    const byFacility = (left: Booking, right: Booking) => left.facility.localeCompare(right.facility) || left.startAt.localeCompare(right.startAt);
    if (view === 'day') return [...list].sort(byFacility);
    const start = new Date(`${date}T00:00:00+05:30`).getTime();
    const end = start + 7 * 24 * 60 * 60 * 1000;
    return list.filter((row) => {
      const t = new Date(row.startAt).getTime();
      return t >= start && t < end;
    }).sort(byFacility);
  }, [data, view, date]);
  const shown = useMemo(() => {
    if (stage === 'all') return rows;
    if (stage === 'CANCELLED') return rows.filter((row) => row.status === 'CANCELLED' || row.status === 'NO_SHOW');
    return rows.filter((row) => row.status === stage);
  }, [rows, stage]);
  const pageError = error || pendingError;

  async function confirmSession(row: JoinRequest) {
    if (confirmingId) return;
    setConfirmingId(row.id);
    try {
      const result = await api<{ request: JoinRequest; booking?: Booking }>(`/api/gym/join-requests/${row.id}/approve`, { method: 'POST', body: '{}' });
      pushToast('Booking confirmed');
      if (result.booking?.startAt) {
        setDate(new Date(result.booking.startAt).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }));
        setView('day');
        setStage('all');
      }
      await Promise.all([reloadPending(), reloadBookings()]);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : 'Could not confirm booking.', 'err');
    } finally {
      setConfirmingId('');
    }
  }

  return (
    <Shell title="Bookings" error={pageError} loading={facilities.loading || bookingsLoading || pendingLoading}>
      <Head title="Bookings">
        <button type="button" className="gk-btn" onClick={() => setView(view === 'day' ? 'week' : 'day')}>{view === 'day' ? 'Week view' : 'Day view'}</button>
        <button type="button" className="gk-btn" onClick={() => navigate(`/pos/backend/bookings/new?date=${date}${facilityId ? `&facility=${facilityId}` : ''}`)}>Create booking</button>
      </Head>
      {pendingSessions.length ? (
        <section className="gk-book-pending" aria-label="Pending member booking requests">
          <div className="gk-section-row">
            <h3 className="gk-section">Pending from member site ({pendingSessions.length})</h3>
          </div>
          <table className="o-be-table gk-table">
            <thead>
              <tr>{['Member', 'Sport', 'Requested slot', 'Notes', 'Status', ''].map((label) => <th key={label || 'actions'}>{label}</th>)}</tr>
            </thead>
            <tbody>
              {pendingSessions.map((row) => (
                <tr
                  key={row.id}
                  className="is-link"
                  onClick={() => navigate(`/pos/backend/membership-requests/${row.id}`)}
                >
                  <td>
                    <strong>{row.name}</strong>
                    <div className="gk-muted">{row.mobile || row.email || row.ref}</div>
                  </td>
                  <td>{row.sport || '—'}</td>
                  <td>{row.preferredSlotLabel || (row.preferredSlot ? when(row.preferredSlot) : '—')}</td>
                  <td>{row.notes || '—'}</td>
                  <td><span className={`gk-pill is-join-${row.status.toLowerCase()}`}>{JOIN_STATUS[row.status] ?? row.status}</span></td>
                  <td className="gk-actions">
                    <button
                      type="button"
                      className="gk-btn gk-btn--sm gk-btn--primary"
                      disabled={confirmingId === row.id}
                      onClick={(event) => {
                        stop(event);
                        void confirmSession(row);
                      }}
                    >
                      {confirmingId === row.id ? 'Confirming…' : 'Confirm booking'}
                    </button>
                    <button
                      type="button"
                      className="gk-btn gk-btn--sm gk-btn--primary"
                      onClick={(event) => {
                        stop(event);
                        navigate(`/pos/backend/membership-requests/${row.id}`);
                      }}
                    >
                      Review
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
      <div className="gk-toolbar">
        <input className="gk-input gk-input--date" type="date" value={date} aria-label="Date" onChange={(event) => setDate(event.target.value)} />
        <Dropdown
          label="Facility"
          value={facilityId}
          onChange={setFacilityId}
          options={[{ value: '', label: 'All facilities' }, ...(facilities.data?.facilities ?? []).map((facility) => ({ value: facility.id, label: facility.name }))]}
        />
        <div className="gk-stages" role="group" aria-label="Filter by stage">
          {[{ id: 'all', label: 'All stages' }, ...BOOKING_STAGES].map((entry) => (
            <button
              key={entry.id}
              type="button"
              className={`gk-pill${entry.id === 'all' ? '' : ` ${bookingStageClass(entry.id)}`}${stage === entry.id ? ' is-on' : ''}`}
              aria-pressed={stage === entry.id}
              onClick={() => setStage(entry.id)}
            >
              {entry.label}
            </button>
          ))}
        </div>
      </div>
      <ChromeRecords
        items={shown.map((row) => ({
          id: row.id,
          title: row.memberName,
          subtitle: row.facility,
          meta: BOOKING_STATUS[row.status] ?? row.status,
          href: `/pos/backend/bookings/${row.id}`,
          when: row.startAt,
        }))}
        empty={
          pendingSessions.length
            ? 'No confirmed bookings yet — approve a pending member request above'
            : rows.length
              ? 'No bookings in this stage'
              : 'No bookings yet — create one for this day, or wait for a member-site request'
        }
      >
        {(page) => (
          <table className="o-be-table gk-table">
            <thead>
              <tr>{['Visitor', 'Facility', 'Start', 'End', 'People', 'Amount', 'Payment', 'Status'].map((label) => <th key={label}>{label}</th>)}</tr>
            </thead>
            <tbody>
              {take(shown, page).map((row) => (
                <tr key={row.id} className="is-link" onClick={() => navigate(`/pos/backend/bookings/${row.id}`)}>
                  <td><strong>{row.memberName}</strong><div className="gk-muted">{row.sport}</div></td>
                  <td>{row.facility}</td>
                  <td>{view === 'day' ? clock(row.startAt) : when(row.startAt)}</td>
                  <td>{clock(row.endAt)}</td>
                  <td>{row.participants}</td>
                  <td>{formatINR(row.amount)}</td>
                  <td>{row.paymentStatus === 'PAID' ? 'Paid' : 'Due'}</td>
                  <td><BookingStages status={row.status} /></td>
                </tr>
              ))}
              {!shown.length ? (
                <tr>
                  <td colSpan={8} className="o-be-table__empty">
                    {pendingSessions.length
                      ? 'No confirmed bookings yet — approve a pending member request above'
                      : rows.length
                        ? 'No bookings in this stage'
                        : 'No bookings yet — create one for this day, or wait for a member-site request'}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        )}
      </ChromeRecords>
    </Shell>
  );
}

export function MembershipsPage() {
  const navigate = useNavigate();
  const { data, error, reload, loading } = useLoad<{ plans: Plan[] }>('/api/gym/plans');
  const holders = useLoad<{ members: Member[] }>('/api/gym/members?filter=ACTIVE');
  const members = holders.data?.members ?? [];
  const plans = data?.plans ?? [];
  return (
    <Shell title="Memberships" error={error} loading={loading || holders.loading}>
      <Head title="Memberships">
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/plans/new')}>Create plan</button>
      </Head>
      <ChromeRecords
        items={[
          ...members.map((member) => ({
            id: member.id,
            title: member.name,
            subtitle: member.planName || member.membershipStatus,
            meta: member.coachName || member.mobile,
            href: `/pos/backend/visitors/${member.id}`,
            when: member.expiresAt ?? undefined,
          })),
          ...plans.map((plan) => ({
            id: plan.id,
            title: plan.name,
            subtitle: `${plan.durationDays} days`,
            meta: plan.isActive ? 'Active plan' : 'Off',
            href: `/pos/backend/plans/${plan.id}`,
          })),
        ]}
        empty="No paid memberships yet — sell a plan and the member appears here"
      >
        {(page) => (
          <>
            <table className="o-be-table gk-table">
              <thead><tr><th>Member</th><th>Phone</th><th>Plan</th><th>Status</th><th>Expires</th><th>Trainer</th></tr></thead>
              <tbody>
                {take(members, page).map((member) => (
                  <tr key={member.id} className="is-link" onClick={() => navigate(`/pos/backend/visitors/${member.id}`)}>
                    <td><strong>{member.name}</strong><div className="gk-muted">{member.memberCode}</div></td>
                    <td>{member.mobile}</td>
                    <td>{member.planName || '—'}</td>
                    <td>{member.membershipStatus}</td>
                    <td>{member.expiresAt ? member.expiresAt.slice(0, 10) : '—'}</td>
                    <td>{member.coachName || '—'}</td>
                  </tr>
                ))}
                {!members.length ? <tr><td colSpan={6} className="o-be-table__empty">No paid memberships yet — sell a plan and the member appears here</td></tr> : null}
              </tbody>
            </table>
            <h3 className="gk-section">Plans</h3>
            <table className="o-be-table gk-table">
              <thead><tr><th>Plan</th><th>Days</th><th>Price</th><th>Discount</th><th>Guest passes</th><th>Freeze</th><th>Access</th><th>Status</th><th /></tr></thead>
              <tbody>
                {take(plans, page).map((plan) => (
                  <tr key={plan.id} className="is-link" onClick={() => navigate(`/pos/backend/plans/${plan.id}`)}>
                    <td><strong>{plan.name}</strong><div className="gk-muted">{plan.description || '—'}</div></td>
                    <td>{plan.durationDays}</td>
                    <td>{formatINR(plan.price)}</td>
                    <td>{plan.discountBps / 100}%</td>
                    <td>{plan.guestPasses}</td>
                    <td>{plan.freezeDays} days</td>
                    <td>{plan.facilityAccess === 'ALL' ? 'All facilities' : plan.facilityAccess}</td>
                    <td>{plan.isActive ? 'Active' : 'Off'}</td>
                    <td className="gk-actions" onClick={stop}>
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm"
                        onClick={() => void act(() => api(`/api/gym/plans/${plan.id}`, { method: 'PATCH', body: JSON.stringify({ ...plan, isActive: !plan.isActive }) }), plan.isActive ? 'Plan turned off' : 'Plan turned on', reload)}
                      >
                        {plan.isActive ? 'Turn off' : 'Turn on'}
                      </button>
                    </td>
                  </tr>
                ))}
                {!plans.length ? <tr><td colSpan={9} className="o-be-table__empty">No plans yet — create one from this page</td></tr> : null}
              </tbody>
            </table>
          </>
        )}
      </ChromeRecords>
    </Shell>
  );
}

type ClassRow = { id: string; name: string; category: string; trainer_name: string | null; trainer_phone: string | null; trainer_email: string | null; schedule: string; duration_minutes: number; capacity: number; price: number; description: string; is_private: number };
type TrainerRow = { id: string; name: string; phone: string; email?: string; specialization: string; availability: string; isActive?: boolean };
type Registration = { id: string; class_id: string; class_name?: string; class_schedule?: string; trainer_name?: string | null; trainer_phone?: string | null; name: string; status: string; attended: number };

export function ClassesPage() {
  const navigate = useNavigate();
  const { data, error, reload, loading } = useLoad<{ classes: ClassRow[]; trainers: TrainerRow[]; registrations: Registration[] }>('/api/gym/classes');
  const [form, setForm] = useState({ name: '', category: '', schedule: '', trainerId: '', capacity: 12, price: 400, description: '' });
  async function add(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim() || !form.schedule.trim()) {
      pushToast('Enter the class name and schedule.', 'err');
      return;
    }
    await act(() => api('/api/gym/classes', { method: 'POST', body: JSON.stringify(form) }), 'Class created', reload);
    setForm({ ...form, name: '', category: '', schedule: '', trainerId: '' });
  }
  const classes = data?.classes ?? [];
  const trainers = data?.trainers ?? [];
  const registrations = data?.registrations ?? [];
  const taken = (classId: string) => registrations.filter((row) => row.class_id === classId && row.status === 'REGISTERED').length;
  return (
    <Shell title="Classes" error={error} loading={loading}>
      <Head title="Classes and coaching" />
      <form className="gk-inline" onSubmit={(event) => void add(event)}>
        <input className="gk-input" placeholder="Class name" aria-label="Class name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
        <input className="gk-input" placeholder="Category" aria-label="Category" value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })} />
        <input className="gk-input" placeholder="Schedule" aria-label="Schedule" value={form.schedule} onChange={(event) => setForm({ ...form, schedule: event.target.value })} />
        <Dropdown
          label="Trainer"
          placeholder="Trainer"
          value={form.trainerId}
          onChange={(value) => setForm({ ...form, trainerId: value })}
          options={[{ value: '', label: 'No trainer yet' }, ...trainers.map((trainer) => ({ value: trainer.id, label: `${trainer.name} · ${trainer.specialization}` }))]}
        />
        <button type="submit" className="gk-btn">Create</button>
      </form>
      <div className="gk-section-row">
        <h3 className="gk-section">Trainers</h3>
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/trainers/new')}>Add trainer</button>
      </div>
      <ChromeRecords
        items={[
          ...classes.map((row) => ({ id: row.id, title: row.name, subtitle: row.trainer_name || row.category, meta: row.schedule, href: `/pos/backend/participants/new?class=${row.id}` })),
          ...trainers.map((trainer) => ({ id: trainer.id, title: trainer.name, subtitle: trainer.specialization, meta: trainer.availability || 'Trainer', href: `/pos/backend/trainers/${trainer.id}` })),
          ...registrations.map((row) => ({ id: row.id, title: row.name, subtitle: row.class_name || 'Class', meta: row.status === 'WAITLIST' ? 'Waitlist' : row.status === 'ATTENDED' ? 'Attended' : 'Registered' })),
        ]}
        empty="No classes yet — create one on the line above"
      >
        {(page) => (
          <>
            <table className="o-be-table gk-table">
              <thead><tr><th>Class</th><th>Trainer</th><th>Contact</th><th>Schedule</th><th>Places</th><th>Price</th><th /></tr></thead>
              <tbody>
                {take(classes, page).map((row) => (
                  <tr key={row.id}>
                    <td><strong>{row.name}</strong><div className="gk-muted">{row.category || (row.is_private ? 'Private' : 'Group')}{row.description ? ` · ${row.description}` : ''}</div></td>
                    <td>{row.trainer_name || '—'}</td>
                    <td>{row.trainer_phone || '—'}<div className="gk-muted">{row.trainer_email || ''}</div></td>
                    <td>{row.schedule} · {row.duration_minutes}m</td>
                    <td>{taken(row.id)} of {row.capacity}</td>
                    <td>{formatINR(row.price)}</td>
                    <td className="gk-actions">
                      <button type="button" className="gk-btn gk-btn--sm" onClick={() => navigate(`/pos/backend/participants/new?class=${row.id}`)}>Add participant</button>
                    </td>
                  </tr>
                ))}
                {!classes.length ? <tr><td colSpan={7} className="o-be-table__empty">No classes yet — create one on the line above</td></tr> : null}
              </tbody>
            </table>
            <table className="o-be-table gk-table">
              <thead><tr><th>Name</th><th>Sport</th><th>Phone</th><th>Email</th><th>Hours</th><th>Status</th></tr></thead>
              <tbody>
                {take(trainers, page).map((trainer) => (
                  <tr key={trainer.id} className="is-link" onClick={() => navigate(`/pos/backend/trainers/${trainer.id}`)}>
                    <td><strong>{trainer.name}</strong></td>
                    <td>{trainer.specialization}</td>
                    <td>{trainer.phone || '—'}</td>
                    <td>{trainer.email || '—'}</td>
                    <td>{trainer.availability || '—'}</td>
                    <td>{trainer.isActive === false ? 'Inactive' : 'Active'}</td>
                  </tr>
                ))}
                {!trainers.length ? <tr><td colSpan={6} className="o-be-table__empty">No trainers yet — add one from this page</td></tr> : null}
              </tbody>
            </table>
            <h3 className="gk-section">Participants</h3>
            <table className="o-be-table gk-table">
              <thead><tr><th>Name</th><th>Class</th><th>Trainer</th><th>Status</th><th /></tr></thead>
              <tbody>
                {take(registrations, page).map((row) => (
                  <tr key={row.id}>
                    <td><strong>{row.name}</strong></td>
                    <td>{row.class_name || '—'}{row.class_schedule ? <div className="gk-muted">{row.class_schedule}</div> : null}</td>
                    <td>{row.trainer_name || '—'}{row.trainer_phone ? <div className="gk-muted">{row.trainer_phone}</div> : null}</td>
                    <td>{row.status === 'WAITLIST' ? 'Waitlist' : row.status === 'ATTENDED' ? 'Attended' : 'Registered'}</td>
                    <td className="gk-actions">
                      <button type="button" className="gk-btn gk-btn--sm" onClick={() => void act(() => api(`/api/gym/registrations/${row.id}/remove`, { method: 'POST', body: '{}' }), `${row.name} removed`, reload)}>Remove</button>
                    </td>
                  </tr>
                ))}
                {!registrations.length ? <tr><td colSpan={5} className="o-be-table__empty">No participants yet — add one from a class row</td></tr> : null}
              </tbody>
            </table>
          </>
        )}
      </ChromeRecords>
    </Shell>
  );
}

const ROLE_LABELS: Record<string, string> = {
  SUPER_ADMIN: 'Owner',
  MANAGER: 'Manager',
  RECEPTIONIST: 'Receptionist',
  CASHIER: 'Cashier',
  COACH: 'Trainer',
  FACILITY_MANAGER: 'Facility manager',
  INVENTORY_MANAGER: 'Inventory manager',
  staff: 'Staff',
};

export function EmployeesPage() {
  const { data, error, reload, loading } = useLoad<{
    employees: { id: string; name: string; email: string; role: string; phone: string; specialization: string; schedule_json: string }[];
    attendance: { id: string; user_id: string; status: string; noted_at: string; actor: string }[];
    audit: { id: string; actor: string; action: string; entity: string; message: string; created_at: string }[];
  }>('/api/gym/employees');
  const employees = data?.employees ?? [];
  const nameOf = (id: string) => employees.find((row) => row.id === id)?.name ?? 'Former employee';
  const roleOptions = Object.entries(ROLE_LABELS).filter(([value]) => value !== 'staff').map(([value, label]) => ({ value, label }));
  function mark(id: string, status: 'IN' | 'OUT') {
    void act(() => api(`/api/gym/employees/${id}/attendance`, { method: 'POST', body: JSON.stringify({ status }) }), status === 'IN' ? 'Clocked in' : 'Clocked out', reload);
  }
  return (
    <Shell title="Employees" error={error} loading={loading}>
      <Head title="Employees" />
      <ChromeRecords
        items={employees.map((row) => ({
          id: row.id,
          title: row.name,
          subtitle: ROLE_LABELS[row.role] ?? row.role,
          meta: row.specialization || row.email,
        }))}
        empty="No employees yet"
      >
        {(page) => (
          <table className="o-be-table gk-table">
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Phone</th><th>Focus</th><th /></tr></thead>
            <tbody>
              {take(employees, page).map((row) => (
                <tr key={row.id}>
                  <td><strong>{row.name}</strong></td>
                  <td>{row.email}</td>
                  <td>
                    <Dropdown
                      label={`${row.name} role`}
                      value={row.role}
                      options={roleOptions.some((option) => option.value === row.role) ? roleOptions : [{ value: row.role, label: ROLE_LABELS[row.role] ?? row.role }, ...roleOptions]}
                      onChange={(role) => void act(() => api(`/api/gym/employees/${row.id}`, { method: 'PATCH', body: JSON.stringify({ role }) }), 'Role updated', reload)}
                    />
                  </td>
                  <td>{row.phone || '—'}</td>
                  <td>{row.specialization || '—'}</td>
                  <td className="gk-actions">
                    <button type="button" className="gk-btn gk-btn--sm" onClick={() => mark(row.id, 'IN')}>Clock in</button>
                    <button type="button" className="gk-btn gk-btn--sm" onClick={() => mark(row.id, 'OUT')}>Clock out</button>
                  </td>
                </tr>
              ))}
              {!employees.length ? <tr><td colSpan={6} className="o-be-table__empty">No employees yet</td></tr> : null}
            </tbody>
          </table>
        )}
      </ChromeRecords>
      <h3 className="gk-section">Attendance</h3>
      <table className="o-be-table gk-table">
        <thead><tr><th>Employee</th><th>Status</th><th>When</th><th>Recorded by</th></tr></thead>
        <tbody>
          {(data?.attendance ?? []).map((row) => (
            <tr key={row.id}>
              <td><strong>{nameOf(row.user_id)}</strong></td>
              <td><span className={`gk-pill is-${row.status === 'IN' ? 'confirmed' : 'completed'}`}>{row.status === 'IN' ? 'Clocked in' : 'Clocked out'}</span></td>
              <td>{whenText(row.noted_at)}</td>
              <td>{row.actor || '—'}</td>
            </tr>
          ))}
          {!(data?.attendance ?? []).length ? <tr><td colSpan={4} className="o-be-table__empty">No attendance yet — clock an employee in from the table above</td></tr> : null}
        </tbody>
      </table>
      <h3 className="gk-section">Activity</h3>
      <table className="o-be-table gk-table">
        <thead><tr><th>When</th><th>Who</th><th>What happened</th><th>Area</th></tr></thead>
        <tbody>
          {(data?.audit ?? []).map((row) => (
            <tr key={row.id}>
              <td>{whenText(row.created_at)}</td>
              <td><strong>{row.actor === 'seed' ? 'Demo data' : row.actor}</strong></td>
              <td>{describeAction(row.action, row.message)}</td>
              <td>{row.entity ? row.entity[0].toUpperCase() + row.entity.slice(1) : '—'}</td>
            </tr>
          ))}
          {!(data?.audit ?? []).length ? <tr><td colSpan={4} className="o-be-table__empty">No activity yet</td></tr> : null}
        </tbody>
      </table>
    </Shell>
  );
}

type TaskRow = {
  id: string;
  title: string;
  notes: string;
  status: string;
  starts_at: string;
  ends_at: string | null;
  facility: string;
  facility_id: string;
  facility_status: string;
  actor?: string;
  category: string;
  priority: string;
  assigned_to: string;
  cost: number;
};

const PRIORITY_RANK: Record<string, number> = { URGENT: 0, HIGH: 1, NORMAL: 2, LOW: 3 };

function byUrgency(a: TaskRow, b: TaskRow) {
  if ((a.status === 'OPEN') !== (b.status === 'OPEN')) return a.status === 'OPEN' ? -1 : 1;
  if (a.status === 'OPEN') return (PRIORITY_RANK[a.priority] ?? 2) - (PRIORITY_RANK[b.priority] ?? 2) || b.starts_at.localeCompare(a.starts_at);
  return (b.ends_at ?? '').localeCompare(a.ends_at ?? '');
}

export function MaintenancePage() {
  const navigate = useNavigate();
  const { data, error, reload, loading } = useLoad<{ records: TaskRow[] }>('/api/gym/maintenance');
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('all');
  const [facility, setFacility] = useState('all');
  const records = data?.records ?? [];
  const open = records.filter((row) => row.status === 'OPEN');
  const since = Date.now() - 30 * 86_400_000;
  const recent = records.filter((row) => row.status !== 'OPEN' && row.ends_at && new Date(row.ends_at).getTime() >= since);
  const closedFacilities = new Set(open.filter((row) => row.facility_status === 'MAINTENANCE').map((row) => row.facility_id)).size;
  const facilityOptions = useMemo(() => {
    const seen = new Map<string, string>();
    for (const row of records) seen.set(row.facility_id, row.facility);
    return [{ value: 'all', label: 'All facilities' }, ...[...seen.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([value, label]) => ({ value, label }))];
  }, [records]);
  const needle = q.trim().toLowerCase();
  const rows = records
    .filter((row) => {
      if (status !== 'all' && row.status !== status) return false;
      if (facility !== 'all' && row.facility_id !== facility) return false;
      if (needle && !`${row.title} ${row.notes} ${row.facility} ${row.category} ${row.assigned_to} ${row.actor ?? ''}`.toLowerCase().includes(needle)) return false;
      return true;
    })
    .sort(byUrgency);
  return (
    <Shell title="Maintenance" error={error} loading={loading}>
      <Head title="Maintenance">
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/maintenance/new')}>Add task</button>
      </Head>
      <section className="o-track__status">
        <article className="o-track__stat o-track__stat--plain"><span>Open tasks</span><strong>{open.length}</strong><em>Waiting to be fixed</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>Urgent or high</span><strong>{open.filter((row) => row.priority === 'URGENT' || row.priority === 'HIGH').length}</strong><em>Fix these first</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>Facilities closed</span><strong>{closedFacilities}</strong><em>Blocked for bookings</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>Spent</span><strong>{formatINR(recent.reduce((sum, row) => sum + row.cost, 0))}</strong><em>{recent.length} tasks done in 30 days</em></article>
      </section>
      <div className="gk-toolbar">
        <input className="gk-input" value={q} placeholder="Search task, facility or person" aria-label="Search maintenance" onChange={(event) => setQ(event.target.value)} />
        <Dropdown
          label="Task status"
          value={status}
          onChange={setStatus}
          options={[
            { value: 'all', label: 'All tasks' },
            { value: 'OPEN', label: 'Open' },
            { value: 'CLOSED', label: 'Done' },
          ]}
        />
        <Dropdown label="Facility" value={facility} onChange={setFacility} options={facilityOptions} />
      </div>
      <ChromeRecords
        items={rows.map((row) => ({
          id: row.id,
          title: row.title,
          subtitle: row.facility,
          meta: row.status === 'OPEN' ? priorityLabel(row.priority) : 'Done',
          href: `/pos/backend/maintenance/${row.id}`,
          when: row.starts_at,
        }))}
        empty={records.length ? 'No tasks match these filters' : 'No maintenance tasks yet — add one from this page'}
      >
        {(page) => (
      <table className="o-be-table gk-table gk-trainer-maintenance">
        <thead><tr><th>Done</th><th>Task</th><th>Facility</th><th>Priority</th><th>Assigned to</th><th>Raised by</th><th>Status</th><th>Cost</th></tr></thead>
        <tbody>
          {take(rows, page).map((row) => (
            <tr key={row.id} className={`is-link${row.status === 'CLOSED' ? ' is-done' : ''}`} onClick={() => navigate(`/pos/backend/maintenance/${row.id}`)}>
              <td onClick={stop}>
                <input
                  type="checkbox"
                  className="gk-check"
                  aria-label={`Mark ${row.title} done`}
                  checked={row.status !== 'OPEN'}
                  disabled={row.status !== 'OPEN'}
                  onChange={() => void act(() => api(`/api/gym/maintenance/${row.id}/close`, { method: 'POST', body: '{}' }), 'Task done', reload)}
                />
              </td>
              <td className="gk-wrap"><strong>{row.title}</strong><div className="gk-muted">{row.category}{row.notes ? ` · ${row.notes}` : ''}</div></td>
              <td>{row.facility}{row.status === 'OPEN' && row.facility_status === 'MAINTENANCE' ? <div className="gk-muted">Closed for bookings</div> : null}</td>
              <td><span className={`gk-pill is-prio-${row.priority.toLowerCase()}`}>{priorityLabel(row.priority)}</span></td>
              <td>{row.assigned_to || '—'}</td>
              <td>{row.actor || '—'}<div className="gk-muted">{when(row.starts_at)}</div></td>
              <td>{row.status === 'OPEN' ? 'Open' : 'Done'}{row.status !== 'OPEN' && row.ends_at ? <div className="gk-muted">{when(row.ends_at)}</div> : null}</td>
              <td>{row.cost ? formatINR(row.cost) : '—'}</td>
            </tr>
          ))}
          {!rows.length ? (
            <tr>
              <td colSpan={8} className="o-be-table__empty">{records.length ? 'No tasks match these filters' : 'No maintenance tasks yet — add one from this page'}</td>
            </tr>
          ) : null}
        </tbody>
      </table>
        )}
      </ChromeRecords>
    </Shell>
  );
}

type ShiftRow = {
  id: string;
  type: string;
  subjectId: string;
  name: string;
  roleLabel: string;
  phone: string;
  startedAt: string;
  endedAt: string | null;
  bookings: number;
  checkIns: number;
  sessions: number;
};

export function ShiftPage() {
  const navigate = useNavigate();
  const desk = getDeskMode();
  const { data, error, reload, loading } = useLoad<{ shifts: ShiftRow[] }>('/api/gym/shifts');
  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 30000);
    return () => window.clearInterval(timer);
  }, []);
  const kind = desk === 'trainer' ? 'TRAINER' : desk === 'employee' ? 'STAFF' : null;
  const rows = (data?.shifts ?? []).filter((row) => !kind || row.type === kind);
  const open = rows.filter((row) => !row.endedAt);
  const closed = rows.filter((row) => row.endedAt);
  const startTo = desk === 'trainer' ? '/pos/backend/shift/new?role=trainer' : '/pos/backend/shift/new';
  const title = desk === 'trainer' ? 'My shift' : 'Shift';
  return (
    <Shell title={title} error={error} loading={loading}>
      <Head title={title}>
        <button type="button" className="gk-btn" onClick={() => navigate(startTo)}>Start my shift</button>
      </Head>
      <ChromeRecords
        items={[...open, ...closed].map((row) => ({
          id: row.id,
          title: row.name,
          subtitle: row.roleLabel || (row.type === 'TRAINER' ? 'Trainer' : 'Staff'),
          meta: row.endedAt ? 'Finished' : 'On shift',
          href: `/pos/backend/shift/${row.id}`,
          when: row.startedAt,
        }))}
        empty="No one is on shift — start a shift from this page"
      >
        {(page) => (
          <>
            {take(open, page).length ? (
              <div className="gk-shifts">
                {take(open, page).map((row) => (
                  <article key={row.id} className="gk-shift" onClick={() => navigate(`/pos/backend/shift/${row.id}`)}>
                    <header>
                      <span className="gk-shift__avatar">{row.name.trim().charAt(0).toUpperCase()}</span>
                      <div>
                        <strong>{row.name}</strong>
                        <em>{row.roleLabel || (row.type === 'TRAINER' ? 'Trainer' : 'Staff')}</em>
                      </div>
                      <span className="gk-shift__live">On shift</span>
                    </header>
                    <p className="gk-shift__clock">{elapsed(row.startedAt)}</p>
                    <dl>
                      <div><dt>Started</dt><dd>{clock(row.startedAt)}</dd></div>
                      <div><dt>Bookings</dt><dd>{row.bookings}</dd></div>
                      <div><dt>Check-ins</dt><dd>{row.checkIns}</dd></div>
                      {row.type === 'TRAINER' ? <div><dt>Sessions</dt><dd>{row.sessions}</dd></div> : null}
                    </dl>
                    <footer onClick={stop}>
                      <button type="button" className="gk-btn" onClick={() => navigate(`/pos/backend/shift/${row.id}`)}>{row.type === 'TRAINER' ? 'Log sessions' : 'Open shift'}</button>
                      <button type="button" className="gk-btn" onClick={() => void act(() => api(`/api/gym/shifts/${row.id}/end`, { method: 'POST', body: '{}' }), `${row.name} clocked out`, reload)}>Clock out</button>
                    </footer>
                  </article>
                ))}
              </div>
            ) : <p className="o-be-table__empty gk-empty-line">No one is on shift — start a shift from this page</p>}
            <h3 className="gk-section">Earlier shifts</h3>
            <table className="o-be-table gk-table">
              <thead><tr><th>Name</th><th>Role</th><th>Started</th><th>Ended</th><th>Hours</th><th>Bookings</th><th>Check-ins</th><th>Sessions</th></tr></thead>
              <tbody>
                {take(closed, page).map((row) => (
                  <tr key={row.id} className="is-link" onClick={() => navigate(`/pos/backend/shift/${row.id}`)}>
                    <td><strong>{row.name}</strong></td>
                    <td>{row.roleLabel || (row.type === 'TRAINER' ? 'Trainer' : 'Staff')}</td>
                    <td>{when(row.startedAt)}</td>
                    <td>{row.endedAt ? when(row.endedAt) : '—'}</td>
                    <td>{elapsed(row.startedAt, row.endedAt)}</td>
                    <td>{row.bookings}</td>
                    <td>{row.checkIns}</td>
                    <td>{row.type === 'TRAINER' ? row.sessions : '—'}</td>
                  </tr>
                ))}
                {!closed.length ? <tr><td colSpan={8} className="o-be-table__empty">No finished shifts yet</td></tr> : null}
              </tbody>
            </table>
          </>
        )}
      </ChromeRecords>
    </Shell>
  );
}

type SessionRow = {
  id: string;
  shiftId: string;
  trainerName: string;
  date: string;
  startTime: string;
  minutes: number;
  facility: string;
  activity: string;
  kind: string;
  people: number;
  visitors: string;
  amount: number;
  payment: string;
};

export function SessionsPage() {
  const navigate = useNavigate();
  const { data, error, loading } = useLoad<{ sessions: SessionRow[] }>('/api/gym/sessions');
  const [trainer, setTrainer] = useState('all');
  const [period, setPeriod] = useState('week');
  const sessions = data?.sessions ?? [];
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const weekStart = new Date(Date.parse(`${today}T12:00:00+05:30`) - 6 * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const trainerOptions = useMemo(() => {
    const seen = new Map<string, string>();
    for (const row of sessions) seen.set(row.trainerName, row.trainerName);
    return [{ value: 'all', label: 'All trainers' }, ...[...seen.keys()].sort().map((name) => ({ value: name, label: name }))];
  }, [sessions]);
  const rows = sessions.filter((row) => {
    if (trainer !== 'all' && row.trainerName !== trainer) return false;
    if (period === 'today' && row.date !== today) return false;
    if (period === 'week' && row.date < weekStart) return false;
    return true;
  });
  const span = period === 'today' ? 'Today' : period === 'week' ? 'Last 7 days' : 'All time';
  const collected = rows.filter((row) => row.payment.startsWith('Paid')).reduce((sum, row) => sum + row.amount, 0);
  const due = rows.filter((row) => row.payment === 'Due').reduce((sum, row) => sum + row.amount, 0);
  return (
    <Shell title="Sessions" error={error} loading={loading}>
      <Head title="Sessions">
        <button type="button" className="gk-btn" onClick={() => navigate('/pos/backend/shift/new?role=trainer')}>Log sessions</button>
      </Head>
      <section className="o-track__status">
        <article className="o-track__stat o-track__stat--plain"><span>Sessions</span><strong>{rows.length}</strong><em>{span}</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>Hours coached</span><strong>{(rows.reduce((sum, row) => sum + row.minutes, 0) / 60).toFixed(1).replace(/\.0$/, '')}</strong><em>{span}</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>People coached</span><strong>{rows.reduce((sum, row) => sum + row.people, 0)}</strong><em>{span}</em></article>
        <article className="o-track__stat o-track__stat--plain"><span>Collected</span><strong>{formatINR(collected)}</strong><em>{due ? `${formatINR(due)} still due` : 'Nothing due'}</em></article>
      </section>
      <div className="gk-toolbar">
        <Dropdown
          label="Period"
          value={period}
          onChange={setPeriod}
          options={[
            { value: 'today', label: 'Today' },
            { value: 'week', label: 'Last 7 days' },
            { value: 'all', label: 'All sessions' },
          ]}
        />
        <Dropdown label="Trainer" value={trainer} onChange={setTrainer} options={trainerOptions} />
      </div>
      <ChromeRecords
        items={rows.map((row) => ({
          id: row.id,
          title: row.activity,
          subtitle: row.trainerName,
          meta: `${row.facility || 'Floor'} · ${row.people} people`,
          href: `/pos/backend/shift/${row.shiftId}`,
          when: `${row.date}T${row.startTime}:00+05:30`,
        }))}
        empty={sessions.length ? 'No sessions match these filters' : 'No sessions yet — trainers log them from their shift at the end of the day'}
      >
        {(page) => (
          <table className="o-be-table gk-table">
            <thead><tr><th>Date</th><th>Trainer</th><th>Time</th><th>Session</th><th>Facility</th><th>People</th><th>Visitors</th><th>Amount</th></tr></thead>
            <tbody>
              {take(rows, page).map((row) => (
                <tr key={row.id} className="is-link" onClick={() => navigate(`/pos/backend/shift/${row.shiftId}`)}>
                  <td>{dayLabel(row.date, today)}</td>
                  <td><strong>{row.trainerName}</strong></td>
                  <td>{row.startTime}<div className="gk-muted">{row.minutes} min</div></td>
                  <td>{row.activity}<div className="gk-muted">{row.kind}</div></td>
                  <td>{row.facility || '—'}</td>
                  <td>{row.people}</td>
                  <td className="gk-wrap">{row.visitors || '—'}</td>
                  <td>{row.amount ? formatINR(row.amount) : '—'}<div className="gk-muted">{row.payment}</div></td>
                </tr>
              ))}
              {!rows.length ? (
                <tr>
                  <td colSpan={8} className="o-be-table__empty">{sessions.length ? 'No sessions match these filters' : 'No sessions yet — trainers log them from their shift at the end of the day'}</td>
                </tr>
              ) : null}
            </tbody>
          </table>
        )}
      </ChromeRecords>
    </Shell>
  );
}

function JoinRequestsList({
  route,
  embedded = false,
  lockedTrainerId,
}: {
  route: 'TRAINER' | 'STAFF';
  embedded?: boolean;
  lockedTrainerId?: string;
}) {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const title = route === 'TRAINER' ? 'Trainer requests' : 'Desk requests';
  const base = route === 'TRAINER' ? '/pos/backend/trainer-requests' : '/pos/backend/membership-requests';
  const { data, error, reload, loading } = useLoad<{ requests: JoinRequest[] }>(`/api/gym/join-requests?route=${route}`);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('open');
  const kindParam = params.get('kind');
  const [kind, setKind] = useState(kindParam === 'SESSION' || kindParam === 'JOIN' || kindParam === 'REPORT' ? kindParam : 'all');
  const [trainer, setTrainer] = useState('all');
  useEffect(() => {
    if (lockedTrainerId) setTrainer(lockedTrainerId);
  }, [lockedTrainerId]);
  useEffect(() => {
    if (kindParam === 'SESSION' || kindParam === 'JOIN' || kindParam === 'REPORT' || kindParam === 'all') setKind(kindParam);
  }, [kindParam]);
  const requests = data?.requests ?? [];
  const trainerOptions = useMemo(() => {
    const seen = new Map<string, string>();
    for (const row of requests) if (row.trainerId) seen.set(row.trainerId, row.trainerName);
    return [
      { value: 'all', label: 'All trainers' },
      { value: '', label: 'Any trainer' },
      ...[...seen.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([value, label]) => ({ value, label })),
    ];
  }, [requests]);
  const needle = q.trim().toLowerCase();
  const rows = requests.filter((row) => {
    if (status === 'open' && row.status !== 'NEW' && row.status !== 'CONTACTED') return false;
    if (status !== 'open' && status !== 'all' && row.status !== status) return false;
    if (kind === 'JOIN' && row.kind && row.kind !== 'JOIN') return false;
    if (kind === 'SESSION' && row.kind !== 'SESSION') return false;
    if (kind === 'REPORT' && row.kind !== 'REPORT') return false;
    if (lockedTrainerId && row.trainerId && row.trainerId !== lockedTrainerId) return false;
    if (route === 'TRAINER' && !lockedTrainerId && trainer !== 'all' && row.trainerId !== trainer) return false;
    if (
      needle
      && !`${row.ref} ${row.name} ${row.mobile} ${row.email} ${row.sport} ${row.trainerName} ${row.planName} ${row.notes} ${row.preferredSlotLabel} ${row.kind ?? ''}`.toLowerCase().includes(needle)
    ) return false;
    return true;
  });
  const count = (value: string) => requests.filter((row) => row.status === value).length;
  const kindCount = (value: string) => requests.filter((row) => (row.kind ?? 'JOIN') === value && (row.status === 'NEW' || row.status === 'CONTACTED')).length;
  const paidWaiting = requests.filter((row) => row.paymentStatus === 'PAID' && (row.status === 'NEW' || row.status === 'CONTACTED') && (row.kind ?? 'JOIN') === 'JOIN').length;
  const openCount = requests.filter((row) => row.status === 'NEW' || row.status === 'CONTACTED').length;
  const columns = route === 'TRAINER' ? 6 : 8;
  const body = (
    <>
      <section className="o-track__status">
        {route === 'TRAINER' ? (
          <>
            <article className="o-track__stat o-track__stat--plain"><span>Waiting</span><strong>{openCount}</strong><em>Tap a name, then Approve</em></article>
            <article className="o-track__stat o-track__stat--plain"><span>Sessions</span><strong>{kindCount('SESSION')}</strong><em>Book a court</em></article>
            <article className="o-track__stat o-track__stat--plain"><span>Reports</span><strong>{kindCount('REPORT')}</strong><em>Mark seen when done</em></article>
          </>
        ) : (
          <>
            <article className="o-track__stat o-track__stat--plain"><span>New</span><strong>{count('NEW')}</strong><em>Waiting for a call</em></article>
            <article className="o-track__stat o-track__stat--plain"><span>Open sessions</span><strong>{kindCount('SESSION')}</strong><em>From the member site</em></article>
            <article className="o-track__stat o-track__stat--plain"><span>Open reports</span><strong>{kindCount('REPORT')}</strong><em>From the member site</em></article>
            <article className="o-track__stat o-track__stat--plain"><span>Paid, not approved</span><strong>{paidWaiting}</strong><em>Approve to start the plan</em></article>
          </>
        )}
      </section>
      <div className="gk-toolbar">
        <input className="gk-input" value={q} placeholder={route === 'TRAINER' ? 'Search name or phone' : 'Search name, phone, ref, purpose'} aria-label={`Search ${title.toLowerCase()}`} onChange={(event) => setQ(event.target.value)} />
        <Dropdown
          label="Request status"
          value={status}
          onChange={setStatus}
          options={route === 'TRAINER'
            ? [
              { value: 'open', label: 'Needs action' },
              { value: 'APPROVED', label: 'Done' },
              { value: 'DECLINED', label: 'Declined' },
              { value: 'all', label: 'Everything' },
            ]
            : [
              { value: 'open', label: 'Open requests' },
              { value: 'NEW', label: 'New' },
              { value: 'CONTACTED', label: 'Contacted' },
              { value: 'APPROVED', label: 'Approved' },
              { value: 'DECLINED', label: 'Declined' },
              { value: 'all', label: 'All requests' },
            ]}
        />
        {route === 'STAFF' ? (
          <Dropdown
            label="Request kind"
            value={kind}
            onChange={setKind}
            options={[
              { value: 'all', label: 'All kinds' },
              { value: 'JOIN', label: 'Membership' },
              { value: 'SESSION', label: 'Session bookings' },
              { value: 'REPORT', label: 'Reports' },
            ]}
          />
        ) : null}
        {route === 'TRAINER' && !lockedTrainerId ? <Dropdown label="Trainer" value={trainer} onChange={setTrainer} options={trainerOptions} /> : null}
      </div>
      <ChromeRecords
        items={rows.map((row) => ({
          id: row.id,
          title: row.name,
          subtitle: row.kind === 'SESSION' ? `${row.sport} session` : row.kind === 'REPORT' ? 'Report' : row.sport,
          meta: row.kind === 'SESSION' ? (row.preferredSlotLabel || 'Session') : row.kind === 'REPORT' ? (row.notes || 'Report') : (row.preferredSlotLabel || 'Needs approve'),
          href: `${base}/${row.id}`,
          when: row.createdAt,
        }))}
        empty={requests.length ? 'No requests match these filters' : route === 'TRAINER' ? 'No trainer requests yet — they arrive when someone registers with a trainer' : 'No requests yet — they arrive when someone registers or books a session'}
      >
        {(page) => (
      <table className={`o-be-table gk-table${route === 'TRAINER' ? ' gk-trainer-requests' : ''}`}>
        <thead>
          <tr>
            {route === 'TRAINER' ? (
              <>
                <th>Name</th>
                <th>Phone</th>
                <th>Sport</th>
                <th>Time</th>
                <th>Status</th>
                <th />
              </>
            ) : (
              <>
                <th>Request</th>
                <th>Applicant</th>
                <th>Contact</th>
                <th>Sport</th>
                <th>Type</th>
                <th>Detail</th>
                <th>Status</th>
                <th />
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {take(rows, page).map((row) => (
            <tr key={row.id} className="is-link" onClick={() => navigate(`${base}/${row.id}`)}>
              {route === 'TRAINER' ? (
                <>
                  <td><strong>{row.name}</strong><div className="gk-muted">{whenText(row.createdAt)}</div></td>
                  <td>{row.mobile || '—'}</td>
                  <td>{row.sport || (row.kind === 'REPORT' ? 'Report' : '—')}</td>
                  <td>{row.preferredSlotLabel || (row.kind === 'REPORT' ? '—' : 'Any time')}</td>
                  <td><span className={`gk-pill is-join-${row.status.toLowerCase()}`}>{JOIN_STATUS[row.status] ?? row.status}</span></td>
                  <td className="gk-actions">
                    <a className="gk-btn gk-btn--sm" href={`tel:+91${row.mobile}`} onClick={stop}>Call</a>
                    {(row.status === 'NEW' || row.status === 'CONTACTED') ? (
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm gk-btn--primary"
                        onClick={(event) => {
                          stop(event);
                          navigate(`${base}/${row.id}`);
                        }}
                      >
                        Open
                      </button>
                    ) : null}
                  </td>
                </>
              ) : (
                <>
                  <td><strong>{row.ref}</strong><div className="gk-muted">{whenText(row.createdAt)}</div></td>
                  <td><strong>{row.name}</strong><div className="gk-muted">{row.age != null ? `${row.age} yrs` : '—'}</div></td>
                  <td>{row.mobile}<div className="gk-muted">{row.email}{row.hasPassword ? ' · login set' : ''}{row.hasPortrait ? ' · photo' : ''}</div></td>
                  <td>{row.sport}{row.kind === 'SESSION' && row.preferredSlotLabel ? <div className="gk-muted">{row.preferredSlotLabel}</div> : null}</td>
                  <td>{row.kind === 'SESSION' ? 'Session' : row.kind === 'REPORT' ? 'Report' : 'Membership'}{row.kind !== 'SESSION' && row.govtIdLabel ? <div className="gk-muted">{row.govtIdLabel}</div> : null}</td>
                  <td>{row.kind === 'SESSION' ? 'Session request' : row.kind === 'REPORT' ? 'Member report' : row.planName ? `${row.planName} · ${formatINR(row.amount)}` : 'No plan yet'}<div className="gk-muted">{row.kind === 'SESSION' ? (row.preferredSlotLabel || 'Awaiting desk') : row.kind === 'REPORT' ? (row.notes || 'Awaiting desk') : row.becomeMember ? 'Wants membership' : row.isMember ? 'Says member' : joinPayment(row)}</div></td>
                  <td><span className={`gk-pill is-join-${row.status.toLowerCase()}`}>{JOIN_STATUS[row.status] ?? row.status}</span></td>
                  <td className="gk-actions">
                    <a className="gk-btn gk-btn--sm" href={`tel:+91${row.mobile}`} onClick={stop}>Call</a>
                    {row.kind === 'SESSION' && (row.status === 'NEW' || row.status === 'CONTACTED') ? (
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm gk-btn--primary"
                        onClick={(event) => {
                          stop(event);
                          void act(() => api(`/api/gym/join-requests/${row.id}/approve`, { method: 'POST', body: '{}' }), 'Booking confirmed', reload);
                        }}
                      >
                        Confirm booking
                      </button>
                    ) : null}
                    {row.status === 'NEW' ? (
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm"
                        onClick={(event) => {
                          stop(event);
                          void act(() => api(`/api/gym/join-requests/${row.id}/contacted`, { method: 'POST', body: '{}' }), 'Marked contacted', reload);
                        }}
                      >
                        Contacted
                      </button>
                    ) : null}
                  </td>
                </>
              )}
            </tr>
          ))}
          {!rows.length ? (
            <tr>
              <td colSpan={columns} className="o-be-table__empty">
                {requests.length ? 'No requests match these filters' : route === 'TRAINER' ? 'No trainer requests yet — they arrive when someone registers with a trainer' : 'No requests yet — they arrive when someone registers on the site'}
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
        )}
      </ChromeRecords>
    </>
  );
  if (embedded) return body;
  return (
    <Shell title={title} error={error} loading={loading}>
      <Head title={title} />
      {body}
    </Shell>
  );
}

export function TrainerRequestsPage() {
  const desk = getDeskMode();
  const { data } = useLoad<{ trainer: { id: string } | null }>('/api/gym/me/trainer');
  const locked = desk === 'trainer' ? data?.trainer?.id : undefined;
  return <JoinRequestsList route="TRAINER" lockedTrainerId={locked} />;
}

export function MembershipRequestsPage() {
  return <JoinRequestsList route="STAFF" />;
}

type AttendanceRow = {
  id: string;
  customer_id: string | null;
  member_name: string;
  facility_name: string;
  checked_in_at: string;
  checked_out_at: string | null;
  checked_in_by: string;
};

export function TrainerActivitiesPage() {
  const [sport, setSport] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [busyId, setBusyId] = useState('');
  const membersLoad = useLoad<{ members: Member[] }>('/api/gym/members?filter=all');
  const boardsLoad = useLoad<{ boards: ArenaBoard[] }>('/api/gym/activities');
  const historyLoad = useLoad<{ checkIns: AttendanceRow[] }>('/api/gym/checkins');
  const members = sortMembersByCode(membersLoad.data?.members ?? []);
  const boards = boardsLoad.data?.boards ?? [];
  const board = boards.find((row) => row.sport === sport);
  const rosterIds = new Set((board?.people ?? []).map((person) => person.id));
  const needle = query.trim();
  const rosterAll = members.filter((member) => rosterIds.has(member.id));
  const roster = needle ? rosterAll.filter((member) => memberMatchesQuery(member, needle)) : rosterAll;
  const matches = needle
    ? members
      .filter((member) => memberMatchesQuery(member, needle))
      .sort((a, b) => memberSearchRank(a, needle) - memberSearchRank(b, needle) || a.name.localeCompare(b.name))
    : [];
  const error = membersLoad.error || boardsLoad.error || historyLoad.error;
  const loading = membersLoad.loading || boardsLoad.loading || historyLoad.loading;

  async function setInside(member: Member, inside: boolean) {
    if (busyId || !sport) return;
    setBusyId(member.id);
    try {
      await api('/api/gym/activity-attendance', {
        method: 'POST',
        body: JSON.stringify({ customerId: member.id, sport, inside }),
      });
      pushToast(`${member.name} marked ${inside ? `in at ${sport}` : 'out'}`);
      await Promise.all([membersLoad.reload(), boardsLoad.reload(), historyLoad.reload()]);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : 'Could not update attendance.', 'err');
    } finally {
      setBusyId('');
    }
  }

  async function addMember(member: Member) {
    if (busyId || !sport) return;
    setBusyId(member.id);
    try {
      await api('/api/gym/activity-members', {
        method: 'POST',
        body: JSON.stringify({ customerId: member.id, sport }),
      });
      pushToast(`${member.name} added to ${sport}`);
      setQuery('');
      await boardsLoad.reload();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : 'Could not add that member.', 'err');
    } finally {
      setBusyId('');
    }
  }

  async function removeMember(member: Member) {
    if (busyId || !sport) return;
    setBusyId(member.id);
    try {
      await api('/api/gym/activity-members', {
        method: 'DELETE',
        body: JSON.stringify({ customerId: member.id, sport }),
      });
      pushToast(`${member.name} removed from ${sport}`);
      await Promise.all([membersLoad.reload(), boardsLoad.reload(), historyLoad.reload()]);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : 'Could not remove that member.', 'err');
    } finally {
      setBusyId('');
    }
  }

  if (!sport) {
    return (
      <Shell title="Manage activities" error={error} loading={loading}>
        <Head title="Manage activities" />
        <div className="gk-arenas">
          {boards.map((entry) => {
            const people = arenaPeople(entry.people);
            return (
              <article key={entry.sport} className="gk-arena">
                <header className="gk-arena__head">
                  <div>
                    <h3>{entry.sport}</h3>
                    <p>{entry.inside} in · {entry.people.length} registered</p>
                  </div>
                </header>
                <button
                  type="button"
                  className={`gk-arena__field is-${arenaSlug(entry.sport)}`}
                  aria-label={`Manage ${entry.sport}`}
                  onClick={() => { setSport(entry.sport); setQuery(''); }}
                >
                  <span className="gk-arena__paint" />
                  <span className="gk-arena__mark" />
                  <span className="gk-arena__gear" />
                </button>
                <div className="gk-arena__people" aria-label={`${entry.inside} in, ${entry.people.length} registered on ${entry.sport}`}>
                  {people.map((person) => (
                    <span
                      key={person.id}
                      className={`gk-dot${person.inside ? ' is-in' : ''}`}
                      title={`${person.name}${person.inside ? ' · in' : ' · out'}`}
                    />
                  ))}
                </div>
              </article>
            );
          })}
        </div>
      </Shell>
    );
  }

  return (
    <Shell title={sport} error={error} loading={loading}>
      <Head title={sport}>
        <button type="button" className="gk-btn" onClick={() => { setSport(null); setQuery(''); }}>All activities</button>
      </Head>
      <section className="gk-activity-control" aria-label="Activity attendance">
        <div className="gk-activity-control__top">
          <Dropdown
            label="Activity"
            value={sport}
            options={ARENA_SPORTS.map((name) => ({ value: name, label: name }))}
            onChange={(value) => { setSport(value); setQuery(''); }}
          />
          <label className="gk-activity-search">
            <span>Find a member for {sport}</span>
            <input
              className="gk-input"
              value={query}
              placeholder="Name, initials, member number or phone"
              aria-label={`Search members for ${sport}`}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <div className="gk-activity-count">
            <strong>{board?.inside ?? 0}</strong>
            <span>inside now</span>
          </div>
        </div>
        <div className="gk-activity-dots" aria-label={`${board?.inside ?? 0} members inside ${sport}`}>
          {(board?.people ?? []).map((person) => (
            <span key={person.id} className={`gk-activity-box${person.inside ? ' is-in' : ''}`} title={`${person.name} · ${person.inside ? 'in' : 'out'}`} />
          ))}
        </div>
      </section>

      {query ? (
        <section className="gk-activity-add" aria-label={`Search members for ${sport}`}>
          <h3>Search results</h3>
          {matches.slice(0, 12).map((member) => {
            const already = rosterIds.has(member.id);
            return (
              <div key={member.id} className={`gk-activity-add__row${already ? ' is-on' : ''}`}>
                <span><strong>{member.name}</strong><small>{member.memberCode || 'No member number'} · {phoneLabel(member.mobile)}</small></span>
                {already ? (
                  <span className="gk-activity-add__on">Already on {sport}</span>
                ) : (
                  <button type="button" className="gk-btn gk-btn--sm gk-btn--primary" disabled={Boolean(busyId)} onClick={() => void addMember(member)}>
                    {busyId === member.id ? 'Adding…' : `Add to ${sport}`}
                  </button>
                )}
              </div>
            );
          })}
          {!matches.length ? <p className="o-be-table__empty">No members match that search</p> : null}
        </section>
      ) : null}

      <ChromeRecords
        items={roster.map((member) => ({
          id: member.id,
          title: member.name,
          subtitle: `${member.memberCode || 'No member number'} · ${phoneLabel(member.mobile)}`,
          meta: member.hereNow ? `In · ${member.hereSport || member.hereNow}` : 'Out',
        }))}
        empty={rosterAll.length ? `No members on ${sport} match that search` : `No members added to ${sport} yet — search above to add one`}
      >
        {(page) => (
          <table className="o-be-table gk-table gk-trainer-roster">
            <thead><tr><th>Member</th><th>Member No</th><th>Current activity</th><th>Status</th><th /></tr></thead>
            <tbody>
              {take(roster, page).map((member) => {
                const inSelected = Boolean(member.hereNow && arenaSlug(member.hereSport || member.hereNow) === arenaSlug(sport));
                return (
                  <tr key={member.id}>
                    <td><strong>{member.name}</strong><div className="gk-muted">{phoneLabel(member.mobile)}</div></td>
                    <td>{member.memberCode || '—'}</td>
                    <td>{member.hereSport || member.hereNow || '—'}</td>
                    <td><span className={`gk-attendance-state ${member.hereNow ? 'is-in' : 'is-out'}`}>{member.hereNow ? 'In' : 'Out'}</span></td>
                    <td className="gk-actions">
                      {member.hereNow ? (
                        <>
                          {!inSelected ? <button type="button" className="gk-btn gk-btn--sm" disabled={Boolean(busyId)} onClick={() => void setInside(member, true)}>Move to {sport}</button> : null}
                          <button type="button" className="gk-btn gk-btn--sm" disabled={Boolean(busyId)} onClick={() => void setInside(member, false)}>{busyId === member.id ? 'Saving…' : 'Mark out'}</button>
                        </>
                      ) : (
                        <button type="button" className="gk-btn gk-btn--sm gk-btn--primary" disabled={Boolean(busyId)} onClick={() => void setInside(member, true)}>
                          {busyId === member.id ? 'Saving…' : 'Mark in'}
                        </button>
                      )}
                      <button
                        type="button"
                        className="gk-btn gk-btn--sm gk-member-remove"
                        disabled={Boolean(busyId)}
                        onClick={() => void removeMember(member)}
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </ChromeRecords>

      <h3 className="gk-section">Recent attendance history</h3>
      <div className="o-be-table-wrap">
        <table className="o-be-table gk-table gk-trainer-history">
          <thead><tr><th>Member</th><th>Activity</th><th>In</th><th>Out</th><th>Recorded by</th></tr></thead>
          <tbody>
            {(historyLoad.data?.checkIns ?? []).filter((row) => arenaSlug(row.facility_name).includes(arenaSlug(sport))).slice(0, 30).map((row) => (
              <tr key={row.id}>
                <td>{row.member_name}</td>
                <td>{row.facility_name}</td>
                <td>{when(row.checked_in_at)}</td>
                <td>{row.checked_out_at ? when(row.checked_out_at) : 'Inside now'}</td>
                <td>{row.checked_in_by || 'Desk'}</td>
              </tr>
            ))}
            {!(historyLoad.data?.checkIns ?? []).some((row) => arenaSlug(row.facility_name).includes(arenaSlug(sport))) ? <tr><td colSpan={5} className="o-be-table__empty">No attendance history for {sport} yet</td></tr> : null}
          </tbody>
        </table>
      </div>
    </Shell>
  );
}

export function NotificationsPage() {
  const { data, error, reload, loading } = useLoad<{ notifications: { id: string; title: string; body: string; created_at: string; read_at: string | null }[] }>('/api/gym/notifications');
  const rows = data?.notifications ?? [];
  return (
    <Shell title="Notifications" error={error} loading={loading}>
      <Head title="Notifications" />
      <ChromeRecords
        items={rows.map((row) => ({
          id: row.id,
          title: row.title,
          subtitle: row.body,
          meta: row.read_at ? 'Read' : 'New',
          when: row.created_at,
        }))}
        empty="No notifications yet"
      >
        {(page) => (
          <table className="o-be-table gk-table">
            <thead><tr><th>Title</th><th>Message</th><th>When</th><th /></tr></thead>
            <tbody>
              {take(rows, page).map((row) => (
                <tr key={row.id} className={row.read_at ? 'is-done' : ''}>
                  <td><strong>{row.title}</strong></td>
                  <td>{row.body}</td>
                  <td>{whenText(row.created_at)}</td>
                  <td className="gk-actions">
                    {row.read_at ? 'Read' : <button type="button" className="gk-btn gk-btn--sm" onClick={() => void act(() => api(`/api/gym/notifications/${row.id}/read`, { method: 'POST', body: '{}' }), 'Marked read', reload)}>Mark read</button>}
                  </td>
                </tr>
              ))}
              {!rows.length ? <tr><td colSpan={4} className="o-be-table__empty">No notifications yet</td></tr> : null}
            </tbody>
          </table>
        )}
      </ChromeRecords>
    </Shell>
  );
}
