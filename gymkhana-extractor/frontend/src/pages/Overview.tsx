import { useEffect, useState } from 'react';
import { api } from '../lib/api';

export default function Overview() {
  const [spend, setSpend] = useState<Record<string, unknown> | null>(null);
  const [est, setEst] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([api('/api/v2/spend'), api('/api/v2/estimate?pages=10')])
      .then(([s, e]) => {
        setSpend(s);
        setEst(e);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed'));
  }, []);

  if (error) return <p>{error}</p>;
  if (!spend || !est) return <p>Loading…</p>;

  return (
    <div>
      <h2>v2 cell extraction</h2>
      <p>Legacy whole-page Vision is disabled. Payments stay unverified until crop approval.</p>
      <p className="stats">
        <span>Pending review: {String(spend.pending_review)}</span>
        <span>Approved: {String(spend.approved)}</span>
        <span>
          Spend: ${String(spend.spent_usd)} / ${String(spend.limit_usd)}
        </span>
      </p>
      <h2>Estimate for 10 pages</h2>
      <pre>{JSON.stringify(est, null, 2)}</pre>
    </div>
  );
}
