import { useEffect, useState } from 'react';
import { api } from '../lib/api';

type Job = {
  id: number;
  name: string;
  mode: string;
  status: string;
  start_page: number;
  end_page: number;
  current_page: number | null;
  completed_pages: number;
  failed_pages: number;
  estimated_cost_usd: number | null;
  actual_cost_usd: number | null;
};

export default function Jobs() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  async function refresh() {
    setJobs(await api<Job[]>('/api/jobs'));
  }

  useEffect(() => {
    void refresh().catch(() => setJobs([]));
  }, []);

  async function createPreprocess(pages: number) {
    setBusy(true);
    setMessage('');
    try {
      const job = await api<Job>('/api/jobs', {
        method: 'POST',
        body: JSON.stringify({
          name: `preprocess-1-${pages}`,
          mode: 'preprocess',
          start_page: 1,
          end_page: pages,
          dry_run: false,
        }),
      });
      setMessage(`Created job #${job.id}. Running preprocess…`);
      await api(`/api/jobs/${job.id}/run`, { method: 'POST' });
      await refresh();
      setMessage(`Preprocess finished for pages 1–${pages}.`);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Job failed');
    } finally {
      setBusy(false);
    }
  }

  async function exportAll() {
    const paths = await api<Record<string, string>>('/api/exports', { method: 'POST' });
    setMessage(`Exports written:\n${Object.values(paths).join('\n')}`);
  }

  return (
    <div>
      <h2>Jobs</h2>
      <div className="row">
        <button disabled={busy} onClick={() => void createPreprocess(10)}>
          Preprocess 10 pages
        </button>
        <button disabled={busy} onClick={() => void createPreprocess(50)}>
          Preprocess 50 pages
        </button>
        <button onClick={() => void exportAll()}>Export CSV/Excel</button>
      </div>
      {message ? <pre>{message}</pre> : null}
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Name</th>
            <th>Mode</th>
            <th>Status</th>
            <th>Progress</th>
            <th>Failed</th>
            <th>Est / Actual $</th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => (
            <tr key={job.id}>
              <td>{job.id}</td>
              <td>{job.name}</td>
              <td>{job.mode}</td>
              <td>{job.status}</td>
              <td>
                {job.completed_pages}/{job.end_page - job.start_page + 1}
                {job.current_page ? ` @${job.current_page}` : ''}
              </td>
              <td>{job.failed_pages}</td>
              <td>
                {job.estimated_cost_usd ?? 0} / {job.actual_cost_usd ?? 0}
              </td>
            </tr>
          ))}
          {!jobs.length ? (
            <tr>
              <td colSpan={7} className="muted">
                No jobs yet.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
