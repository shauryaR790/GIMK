import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type Payment = {
  id: number;
  amount: number | null;
  paid: number | boolean;
  payment_date: string | null;
  month: number | null;
  year: number | null;
  full_name: string | null;
  member_no: string | null;
  mobile: string | null;
  source_page: number | null;
};

const MONTHS = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export default function Payments() {
  const [year, setYear] = useState('');
  const [month, setMonth] = useState('');
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<Payment[]>([]);

  useEffect(() => {
    const params = new URLSearchParams();
    if (year) params.set('year', year);
    if (month) params.set('month', month);
    if (q) params.set('q', q);
    void api<Payment[]>(`/api/payments?${params}`).then(setRows).catch(() => setRows([]));
  }, [year, month, q]);

  return (
    <div>
      <h2>Payments / year columns</h2>
      <div className="row">
        <input placeholder="Year" value={year} onChange={(e) => setYear(e.target.value)} />
        <input placeholder="Month 1-12" value={month} onChange={(e) => setMonth(e.target.value)} />
        <input style={{ minWidth: 200 }} placeholder="Search member" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <table>
        <thead>
          <tr>
            <th>M.No</th>
            <th>Name</th>
            <th>Mobile</th>
            <th>Year</th>
            <th>Due month</th>
            <th>Amount</th>
            <th>Paid</th>
            <th>Date</th>
            <th>Page</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id}>
              <td>{row.member_no || '—'}</td>
              <td>{row.full_name || '—'}</td>
              <td>{row.mobile || '—'}</td>
              <td>{row.year ?? '—'}</td>
              <td>{row.month ? MONTHS[row.month] || row.month : '—'}</td>
              <td>{row.amount ?? '—'}</td>
              <td>{row.paid === 1 || row.paid === true ? 'paid' : 'due (no amount)'}</td>
              <td>{row.payment_date || '—'}</td>
              <td>{row.source_page || '—'}</td>
            </tr>
          ))}
          {!rows.length ? (
            <tr>
              <td colSpan={9} className="muted">
                No payments yet.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
