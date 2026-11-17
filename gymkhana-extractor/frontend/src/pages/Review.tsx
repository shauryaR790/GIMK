import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type ReviewItem = {
  id: number;
  page_number: number;
  reason: string;
  raw_json: string | null;
  confidence: number | null;
};

export default function Review() {
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [index, setIndex] = useState(0);
  const [edited, setEdited] = useState('');
  const current = items[index];

  async function load() {
    const rows = await api<ReviewItem[]>('/api/review');
    setItems(rows);
    setIndex(0);
    setEdited(rows[0]?.raw_json || '');
  }

  useEffect(() => {
    void load().catch(() => setItems([]));
  }, []);

  useEffect(() => {
    setEdited(current?.raw_json || '');
  }, [current]);

  async function decide(action: 'approve' | 'reject' | 'save') {
    if (!current) return;
    let corrected = null;
    try {
      corrected = edited ? JSON.parse(edited) : null;
    } catch {
      alert('Corrected JSON is invalid');
      return;
    }
    await api(`/api/review/${current.id}`, {
      method: 'POST',
      body: JSON.stringify({ action, corrected }),
    });
    await load();
  }

  if (!current) {
    return <p className="muted">No open review items.</p>;
  }

  return (
    <div className="grid2">
      <section>
        <div className="row">
          <h2 style={{ margin: 0 }}>Page {current.page_number}</h2>
          <button disabled={index <= 0} onClick={() => setIndex((v) => Math.max(0, v - 1))}>
            Prev
          </button>
          <button disabled={index >= items.length - 1} onClick={() => setIndex((v) => Math.min(items.length - 1, v + 1))}>
            Next
          </button>
          <span className="muted">
            {index + 1}/{items.length}
          </span>
        </div>
        <img
          className="page"
          src={`/media/preprocessed/page_${String(current.page_number).padStart(4, '0')}.jpg`}
          onError={(e) => {
            const el = e.currentTarget as HTMLImageElement;
            if (el.src.endsWith('.jpg')) el.src = el.src.replace(/\.jpg$/, '.png');
            else if (el.src.includes('/preprocessed/')) el.src = el.src.replace('/preprocessed/', '/original/').replace(/\.png$/, '.jpg');
            else el.src = el.src.replace(/\.jpg$/, '.png');
          }}
          alt={`Register page ${current.page_number}`}
        />
      </section>
      <section>
        <p>
          Confidence: {current.confidence ?? '—'} · Reason: {current.reason}
        </p>
        <textarea rows={22} value={edited} onChange={(e) => setEdited(e.target.value)} />
        <div className="row">
          <button onClick={() => void decide('approve')}>Approve</button>
          <button onClick={() => void decide('reject')}>Reject</button>
          <button onClick={() => void decide('save')}>Save edits</button>
        </div>
      </section>
    </div>
  );
}
