import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  type PosConfig,
  type PosSession,
  type PosSessionStats,
} from '../../../../shared/domain';
import { api } from '../../../lib/api';
import { useTitle } from '../../../lib/useTitle';
import { usePos } from '../PosContext';
import { OpeningCashModal } from './OpeningCashModal';
import { PosLoading } from '../PosLoading';
import { ActivityBoard, useChromeBoard } from './chrome';

type Card = { config: PosConfig; session: PosSession | null; stats: PosSessionStats };
type Dash = {
  config: PosConfig;
  session: PosSession | null;
  stats: PosSessionStats;
  cards: Card[];
};

export function DashboardPage() {
  useTitle('Sports Centre Overview');
  const navigate = useNavigate();
  const { user } = usePos();
  const [data, setData] = useState<Dash | null>(null);
  const [openingFor, setOpeningFor] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [booting, setBooting] = useState(true);
  const booted = useRef(false);
  const [gym, setGym] = useState<{
    totalMembers: number;
    activeMemberships: number;
    todaysBookings: number;
    todaysRevenue: number;
    currentOccupancy: number;
    capacity: number;
    pendingPayments: number;
    pendingSessionRequests?: number;
  } | null>(null);
  const initial = (user?.name ?? 'S').trim().charAt(0).toUpperCase() || 'S';

  const load = useCallback(async () => {
    const silent = booted.current;
    if (!silent) setBooting(true);
    try {
      const dash = await api<Dash>('/api/pos/dashboard');
      setData(dash);
      try {
        setGym(await api('/api/gym/overview'));
      } catch {
        setGym(null);
      }
    } finally {
      booted.current = true;
      if (!silent) setBooting(false);
    }
  }, []);

  useEffect(() => {
    void load().catch((err) => setError(err instanceof Error ? err.message : 'Failed to load dashboard.'));
    const timer = window.setInterval(() => {
      void load().catch(() => undefined);
    }, 12_000);
    return () => window.clearInterval(timer);
  }, [load]);

  function goFoH(fromId: string) {
    setLeaving(fromId);
    window.setTimeout(() => navigate('/pos/app/register'), 220);
  }

  async function openRegister(openingCash: number) {
    if (!openingFor) return;
    const configId = openingFor;
    await api('/api/pos/session/open', {
      method: 'POST',
      body: JSON.stringify({ openingCash, configId }),
    });
    setOpeningFor(null);
    setLeaving(configId);
    window.setTimeout(() => navigate('/pos/app/register', { replace: true }), 220);
  }

  if (error) return <p className="o-dash-error">{error}</p>;
  if (!data || booting) {
    return <PosLoading minHeight={240} />;
  }

  const card = data.cards?.[0] ?? {
    config: data.config,
    session: data.session,
    stats: data.stats,
  };
  const open = Boolean(card.session);
  const dateLabel = new Date(card.session?.openedAt ?? Date.now()).toLocaleDateString('en-US', {
    month: 'short',
    day: '2-digit',
  });

  const board = [{
    id: card.config.id,
    title: card.config.name,
    subtitle: open ? 'Register open' : 'Register closed',
    meta: gym ? `${gym.currentOccupancy} here now` : 'Loading activity',
    href: '/pos/app/register',
    when: card.session?.openedAt,
  }];
  const { view, pageItems } = useChromeBoard(board);

  if (view === 'activity') {
    return <ActivityBoard items={pageItems} empty="No register yet" />;
  }
  if (view === 'list') {
    return (
      <table className="o-be-table gk-table">
        <thead><tr><th>Register</th><th>Status</th><th>Total members</th></tr></thead>
        <tbody>
          <tr className="is-link" onClick={() => goFoH(card.config.id)}>
            <td><strong>{card.config.name}</strong></td>
            <td>{open ? 'Open' : 'Closed'}</td>
            <td>{gym?.totalMembers ?? '—'}</td>
          </tr>
        </tbody>
      </table>
    );
  }

  return (
    <>
      <div className="o-pos-kanban">
        <article
          className={[
            'o-pos-card',
            open ? 'o-pos-card--open' : '',
            leaving === card.config.id ? 'is-leaving' : '',
          ].filter(Boolean).join(' ')}
        >
          <div className="o-pos-card__top">
            <h2 className="o-pos-card__title">{card.config.name}</h2>
          </div>

          <div className={`o-pos-card__body${open ? '' : ' o-pos-card__body--closed'}`}>
            <div className="o-pos-card__left">
              <div className="o-pos-card__actions">
                {open ? (
                  <>
                    <button
                      type="button"
                      className="o-btn o-btn--primary o-btn--pos"
                      onClick={() => goFoH(card.config.id)}
                    >
                      Continue POS
                    </button>
                    <button
                      type="button"
                      className="o-btn o-btn--pos"
                      onClick={() => goFoH(card.config.id)}
                    >
                      Mobile Menu
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="o-btn o-btn--primary o-btn--pos"
                    onClick={() => setOpeningFor(card.config.id)}
                  >
                    Open Register
                  </button>
                )}
              </div>
              {open ? <span className="o-pos-card__avatar" aria-hidden>{initial}</span> : null}
            </div>

            {open ? (
              <div className="o-pos-card__stats">
                <div className="o-pos-card__stat">
                  <span>Date</span>
                  <strong>{dateLabel}</strong>
                </div>
                <div className="o-pos-card__stat">
                  <span>Total members</span>
                  <strong>{gym?.totalMembers ?? '—'}</strong>
                </div>
                <div className="o-pos-card__stat">
                  <span>Today&apos;s bookings</span>
                  <strong>{gym?.todaysBookings ?? '—'}</strong>
                </div>
                <div className="o-pos-card__stat">
                  <span>Pending requests</span>
                  <strong>{gym?.pendingSessionRequests ?? '—'}</strong>
                </div>
              </div>
            ) : null}
          </div>
        </article>

        {open ? (
          <button
            type="button"
            className="o-pos-new"
            onClick={() => goFoH(card.config.id)}
          >
            <span className="o-pos-new__plus" aria-hidden>+</span>
            <span>New Register</span>
          </button>
        ) : null}
      </div>

      {gym ? (
        <section className="o-track__kpis o-track__kpis--four" style={{ margin: 16 }}>
          <article><span>Total members</span><strong>{gym.totalMembers}</strong></article>
          <article><span>Active memberships</span><strong>{gym.activeMemberships}</strong></article>
          <article className="is-link" onClick={() => navigate('/pos/backend/bookings')} style={{ cursor: 'pointer' }}>
            <span>Today&apos;s bookings</span>
            <strong>{gym.todaysBookings}</strong>
          </article>
          <article className="is-link" onClick={() => navigate('/pos/backend/bookings')} style={{ cursor: 'pointer' }}>
            <span>Pending member requests</span>
            <strong>{gym.pendingSessionRequests ?? 0}</strong>
          </article>
          <article><span>Current occupancy</span><strong>{gym.currentOccupancy}/{gym.capacity}</strong></article>
          <article><span>Available capacity</span><strong>{Math.max(0, gym.capacity - gym.currentOccupancy)}</strong></article>
        </section>
      ) : null}

      {openingFor ? (
        <OpeningCashModal onDiscard={() => setOpeningFor(null)} onOpen={openRegister} />
      ) : null}
    </>
  );
}
