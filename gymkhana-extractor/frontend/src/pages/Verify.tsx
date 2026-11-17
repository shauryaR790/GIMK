import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type Field = {
  id: number;
  page_number: number;
  card_index: number;
  field_type: string;
  month: number | null;
  year: number | null;
  crop_path: string;
  exact_visible_text: string | null;
  transcribed_value: string | null;
  corrected_value: string | null;
  confidence: number | null;
  is_blank: number;
  is_unreadable: number;
  review_status: string;
  ink_ratio: number | null;
};

function cropUrl(path: string) {
  const name = path.split(/[/\\]/).pop() || '';
  return `/media/crops/${name}`;
}

export default function Verify() {
  const [items, setItems] = useState<Field[]>([]);
  const [index, setIndex] = useState(0);
  const [corrected, setCorrected] = useState('');
  const [note, setNote] = useState('');
  const [msg, setMsg] = useState('');
  const current = items[index];

  async function load() {
    const rows = await api<Field[]>('/api/v2/fields?status=pending&limit=300');
    setItems(rows);
    setIndex(0);
    setCorrected(rows[0]?.transcribed_value || '');
    setNote('');
  }

  useEffect(() => {
    void load().catch((e) => setMsg(String(e)));
  }, []);

  useEffect(() => {
    setCorrected(current?.corrected_value || current?.transcribed_value || '');
    setNote('');
  }, [current]);

  async function act(action: 'approve' | 'reject' | 'correct' | 'unreadable') {
    if (!current) return;
    await api(`/api/v2/fields/${current.id}/review`, {
      method: 'POST',
      body: JSON.stringify({
        action,
        corrected_value: action === 'correct' ? corrected : undefined,
        reviewer_note: note || undefined,
      }),
    });
    await load();
  }

  if (!items.length) {
    return (
      <div>
        <h2>Verify crops</h2>
        <p className="muted">No pending fields. Run v2 layout/prototype first (CV is free; transcription needs approval).</p>
        {msg ? <pre>{msg}</pre> : null}
      </div>
    );
  }

  return (
    <div>
      <h2>Verify crops (nothing is paid until approved)</h2>
      <p className="muted">
        {index + 1}/{items.length} · page {current.page_number} card {current.card_index} · {current.field_type}
        {current.field_type === 'cell' ? ` · ${current.year}-${current.month}` : ''} · ink={current.ink_ratio?.toFixed(3)}
      </p>
      <div className="grid2">
        <section>
          <img className="page" src={cropUrl(current.crop_path)} alt="crop" />
        </section>
        <section>
          <p>
            Exact visible: <code>{current.exact_visible_text ?? '—'}</code>
          </p>
          <p>
            Model value: <code>{current.transcribed_value ?? 'NULL'}</code>
            {current.is_blank ? ' (blank)' : ''}
            {current.is_unreadable ? ' (unreadable)' : ''}
          </p>
          <p>Confidence: {current.confidence ?? '—'}</p>
          <label>
            Corrected value
            <br />
            <input style={{ width: '100%' }} value={corrected} onChange={(e) => setCorrected(e.target.value)} />
          </label>
          <label>
            Note
            <br />
            <input style={{ width: '100%' }} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="row" style={{ marginTop: 12 }}>
            <button onClick={() => void act('approve')}>Approve</button>
            <button onClick={() => void act('correct')}>Correct + approve</button>
            <button onClick={() => void act('unreadable')}>Mark unreadable</button>
            <button onClick={() => void act('reject')}>Reject</button>
          </div>
          <div className="row">
            <button disabled={index <= 0} onClick={() => setIndex((i) => i - 1)}>
              Previous
            </button>
            <button disabled={index >= items.length - 1} onClick={() => setIndex((i) => i + 1)}>
              Next
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
