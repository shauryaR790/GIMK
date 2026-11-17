import { useState } from 'react';
import { api } from '../lib/api';

export default function V2Jobs() {
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  async function estimate() {
    const est = await api('/api/v2/estimate?pages=10');
    const spend = await api('/api/v2/spend');
    setMessage(JSON.stringify({ est, spend }, null, 2));
  }

  async function runLayoutOnly() {
    setBusy(true);
    setMessage('Running OpenCV layout for pages 1–10 (no Vision API)…');
    try {
      const res = await api('/api/v2/prototype', {
        method: 'POST',
        body: JSON.stringify({ start_page: 1, end_page: 10, transcribe: false, dry_run: false }),
      });
      setMessage(JSON.stringify(res, null, 2));
    } catch (e) {
      setMessage(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h2>v2 prototype controls</h2>
      <p className="muted">Legacy whole-page Vision is disabled. Layout/CV is free. Cell transcription is separate and gated.</p>
      <div className="row">
        <button disabled={busy} onClick={() => void estimate()}>
          Estimate 10 pages
        </button>
        <button disabled={busy} onClick={() => void runLayoutOnly()}>
          Run CV layout pages 1–10 (no API)
        </button>
      </div>
      {message ? <pre>{message}</pre> : null}
    </div>
  );
}
