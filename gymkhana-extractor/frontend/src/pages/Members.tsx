import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type Member = {
  id: number;
  member_no: string | null;
  full_name: string | null;
  address: string | null;
  landline: string | null;
  mobile: string | null;
  phone: string | null;
  membership_start_month: number | null;
  membership_start_year: number | null;
  due_month: number | null;
  next_due_year: number | null;
  source_page: number | null;
  confidence: number | null;
  paid_count?: number;
  unpaid_count?: number;
  last_amount?: number | null;
  paid_years?: string | null;
  unpaid_years?: string | null;
};

type Payment = {
  id: number;
  year: number | null;
  month: number | null;
  amount: number | null;
  paid: number | boolean;
  payment_date: string | null;
  notes: string | null;
};

const MONTHS = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function monthLabel(m: number | null | undefined) {
  if (!m) return '—';
  return MONTHS[m] || String(m);
}

function isPaid(v: number | boolean | null | undefined) {
  return v === 1 || v === true;
}

function memberNoSortKey(no: string | null | undefined) {
  const digits = String(no || '').replace(/\D/g, '');
  return digits ? Number(digits) : Number.POSITIVE_INFINITY;
}

function sortMembers(list: Member[]) {
  return [...list].sort((a, b) => {
    const na = memberNoSortKey(a.member_no);
    const nb = memberNoSortKey(b.member_no);
    if (na !== nb) return na - nb;
    return String(a.member_no || '').localeCompare(String(b.member_no || ''));
  });
}

export default function Members() {
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<Member[]>([]);
  const [selected, setSelected] = useState<{ member: Member; payments: Payment[] } | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void api<Member[]>(`/api/members?q=${encodeURIComponent(q)}`)
        .then((data) => setRows(sortMembers(data)))
        .catch(() => setRows([]));
    }, 200);
    return () => window.clearTimeout(t);
  }, [q]);

  return (
    <div className="grid2">
      <section>
        <div className="row">
          <input
            style={{ minWidth: 240 }}
            placeholder="Search name / M.No / mobile"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <span className="muted">{rows.length} members</span>
        </div>
        <table>
          <thead>
            <tr>
              <th>M.No</th>
              <th>Name</th>
              <th>Mobile</th>
              <th>Start</th>
              <th>Due month</th>
              <th>Amount</th>
              <th>Paid years</th>
              <th>Unpaid / next due</th>
              <th>Page</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.id}
                style={{ cursor: 'pointer' }}
                onClick={() => void api<{ member: Member; payments: Payment[] }>(`/api/members/${row.id}`).then(setSelected)}
              >
                <td>{row.member_no || '—'}</td>
                <td>{row.full_name || '—'}</td>
                <td>{row.mobile || row.phone || '—'}</td>
                <td>
                  {monthLabel(row.membership_start_month)} {row.membership_start_year || ''}
                </td>
                <td>{monthLabel(row.due_month)}</td>
                <td>{row.last_amount ?? '—'}</td>
                <td>{row.paid_years || '—'}</td>
                <td>
                  {row.unpaid_years || '—'}
                  {row.next_due_year ? ` (next ${row.next_due_year})` : ''}
                </td>
                <td>{row.source_page || '—'}</td>
              </tr>
            ))}
            {!rows.length ? (
              <tr>
                <td colSpan={9} className="muted">
                  No members yet.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </section>
      <aside>
        {selected ? (
          <div>
            <h2>
              {selected.member.full_name || 'Member'} ({selected.member.member_no || '—'})
            </h2>
            <p>{selected.member.address || 'No address'}</p>
            <p>
              Landline: {selected.member.landline || '—'} · Mobile: {selected.member.mobile || selected.member.phone || '—'}
            </p>
            <p>
              Start: {monthLabel(selected.member.membership_start_month)} {selected.member.membership_start_year || '—'} · Due
              month: {monthLabel(selected.member.due_month)} · Next due year: {selected.member.next_due_year || '—'}
            </p>
            <h2>Year columns</h2>
            <table>
              <thead>
                <tr>
                  <th>Year</th>
                  <th>Due month</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {selected.payments.map((p) => (
                  <tr key={p.id}>
                    <td>{p.year ?? '—'}</td>
                    <td>{monthLabel(p.month)}</td>
                    <td>{p.amount ?? '—'}</td>
                    <td>{isPaid(p.paid) ? 'paid' : 'due (no amount)'}</td>
                    <td>{p.payment_date || '—'}</td>
                  </tr>
                ))}
                {!selected.payments.length ? (
                  <tr>
                    <td colSpan={5} className="muted">
                      No year entries.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">Select a member.</p>
        )}
      </aside>
    </div>
  );
}
