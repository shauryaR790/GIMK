import { useEffect, useMemo, useState } from 'react';
import { api } from '../lib/api';

type Paid = {
  year: number | null;
  amount: number | null;
  month: number | null;
  payment_date: string | null;
};

type Row = {
  member_no: string;
  full_name: string | null;
  due_month: number | null;
  start_year_note: number | null;
  next_due_year: number | null;
  source_page: number | null;
  paid: Paid[];
  unpaid_years: number[];
};

type Pending = {
  member_no: string;
  full_name: string | null;
  mobile: string | null;
  address: string | null;
  status: string;
};

type Batch1Resp = {
  count: number;
  page_span: { min: number; max: number };
  members: Row[];
  review_pending?: Pending[];
  review_pending_count?: number;
  audit: {
    audit?: {
      clean?: number;
      with_issues?: number;
      roster_missing_low_001_100?: string[];
    };
  } | null;
};

const MONTHS = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function monthLabel(m: number | null | undefined) {
  if (!m) return '—';
  return MONTHS[m] || String(m);
}

function paidText(paid: Paid[]) {
  if (!paid.length) return 'none';
  return paid
    .map((p) => {
      const mon = p.month ? monthLabel(p.month) : '?';
      const amt = p.amount != null ? p.amount : '?';
      const when = p.payment_date ? ` ${p.payment_date}` : '';
      return `${p.year}: ${amt} (${mon})${when}`;
    })
    .join(' · ');
}

export default function Batch1() {
  const [data, setData] = useState<Batch1Resp | null>(null);
  const [error, setError] = useState('');
  const [q, setQ] = useState('');

  useEffect(() => {
    api<Batch1Resp>('/api/batch1')
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed'));
  }, []);

  const filtered = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    if (!needle) return data.members;
    return data.members.filter(
      (m) =>
        String(m.member_no).includes(needle) ||
        (m.full_name || '').toLowerCase().includes(needle),
    );
  }, [data, q]);

  const pending = data?.review_pending ?? [];

  if (error) return <p>{error}</p>;
  if (!data) return <p>Loading batch 1…</p>;

  const audit = data.audit?.audit;

  return (
    <div>
      <h1>Batch 1 — payment extract ({data.count})</h1>
      <p className="muted">
        Pages {data.page_span.min}–{data.page_span.max}. Due month = arrow end. Paid month = filled box.
      </p>
      {audit && (
        <p className="stats">
          <span>Clean: {audit.clean ?? '—'}</span>
          <span>Issues: {audit.with_issues ?? '—'}</span>
          <span>Review pending: {data.review_pending_count ?? pending.length}</span>
        </p>
      )}

      <h2 style={{ marginTop: 28 }}>Review pending ({pending.length})</h2>
      <p className="muted">Not yet confirmed from the register scan — needs manual / ChatGPT review.</p>
      <table>
        <thead>
          <tr>
            <th>M.No</th>
            <th>Name</th>
            <th>Mobile</th>
            <th>Address</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {pending.map((m) => (
            <tr key={m.member_no}>
              <td>{m.member_no}</td>
              <td>{m.full_name || '—'}</td>
              <td>{m.mobile || '—'}</td>
              <td>{m.address || '—'}</td>
              <td>{m.status}</td>
            </tr>
          ))}
          {!pending.length ? (
            <tr>
              <td colSpan={5}>None</td>
            </tr>
          ) : null}
        </tbody>
      </table>

      <h2 style={{ marginTop: 28 }}>Scanned batch 1</h2>
      <div className="row">
        <input
          style={{ minWidth: 280 }}
          placeholder="Filter M.No / name"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <span className="muted">{filtered.length} shown</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>M.No</th>
            <th>Name</th>
            <th>Due</th>
            <th>Start note</th>
            <th>Next due</th>
            <th>Page</th>
            <th>Paid</th>
            <th>Unpaid years</th>
          </tr>
        </thead>
        <tbody>
          {filtered.map((m) => (
            <tr key={m.member_no}>
              <td>{m.member_no}</td>
              <td>{m.full_name || '—'}</td>
              <td>{monthLabel(m.due_month)}</td>
              <td>{m.start_year_note ?? '—'}</td>
              <td>{m.next_due_year ?? '—'}</td>
              <td>{m.source_page ?? '—'}</td>
              <td>{paidText(m.paid)}</td>
              <td>{m.unpaid_years.length ? m.unpaid_years.join(', ') : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
