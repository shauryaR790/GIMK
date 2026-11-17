import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type Due = {
  id: number;
  member_no: string | null;
  full_name: string | null;
  mobile: string | null;
  due_month: number | null;
  next_due_year: number | null;
  membership_start_month: number | null;
  membership_start_year: number | null;
  unpaid_year: number | null;
  unpaid_month: number | null;
  source_page: number | null;
};

const MONTHS = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export default function Renewals() {
  const [rows, setRows] = useState<Due[]>([]);

  useEffect(() => {
    void api<Due[]>('/api/dues').then(setRows).catch(() => setRows([]));
  }, []);

  return (
    <div>
      <h2>Dues (arrow end, no amount)</h2>
      <p className="muted">Members whose year column has an arrow but no payment amount, or a next_due_year set.</p>
      <table>
        <thead>
          <tr>
            <th>M.No</th>
            <th>Name</th>
            <th>Mobile</th>
            <th>Start</th>
            <th>Due month</th>
            <th>Next due year</th>
            <th>Unpaid column</th>
            <th>Page</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.id}-${row.unpaid_year || 'x'}`}>
              <td>{row.member_no || '—'}</td>
              <td>{row.full_name || '—'}</td>
              <td>{row.mobile || '—'}</td>
              <td>
                {row.membership_start_month ? MONTHS[row.membership_start_month] : '—'} {row.membership_start_year || ''}
              </td>
              <td>{row.due_month ? MONTHS[row.due_month] : '—'}</td>
              <td>{row.next_due_year || '—'}</td>
              <td>
                {row.unpaid_year || '—'}
                {row.unpaid_month ? ` / ${MONTHS[row.unpaid_month]}` : ''}
              </td>
              <td>{row.source_page || '—'}</td>
            </tr>
          ))}
          {!rows.length ? (
            <tr>
              <td colSpan={8} className="muted">
                No dues found yet.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
