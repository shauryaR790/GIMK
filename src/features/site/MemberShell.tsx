import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { ApiError, api } from '../../lib/api';
import { clearMemberPass } from '../../lib/memberPass';
import { saveMemberPass } from '../../lib/memberPass';
import { CheckInToast, type CheckInToastInfo } from './CheckInToast';
import { SilkFilm } from './silk';
import './done.css';
import './site.css';
import './member.css';

export type MemberCard = {
  name: string;
  memberCode: string;
  membershipStatus: string;
  startsAt?: string | null;
  expiresAt: string | null;
  registeredAt?: string;
  activities?: string[];
  accessInterest?: string;
  photoUrl?: string;
};

export type MemberRequest = {
  id: string;
  kind: 'JOIN' | 'SESSION' | 'REPORT';
  sport: string;
  status: string;
  notes: string;
  preferredSlot: string;
  preferredSlotLabel: string;
  createdAt: string;
};

export type MemberCtx = {
  member: MemberCard;
  announcements: { id: string; title: string; body: string; created_at: string }[];
  sessions: MemberRequest[];
  reload: () => void;
};

type Home = {
  member: { member: MemberCard } | null;
  announcements?: { id: string; title: string; body: string; created_at: string }[];
  sessions?: MemberRequest[];
};

const LINKS = [
  { to: '/', label: 'Home', end: true },
  { to: '/member', label: 'Dashboard', end: true },
  { to: '/member/bookings/mine', label: 'My Bookings', end: false },
  { to: '/member/bookings', label: 'Bookings', end: true },
  { to: '/member/report', label: 'Report', end: false },
];

type LocState = { checkIn?: CheckInToastInfo };

export function MemberShell() {
  const navigate = useNavigate();
  const location = useLocation();
  const { pathname } = location;
  const [home, setHome] = useState<Home | null>(null);
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const [menu, setMenu] = useState(false);
  const [checkIn, setCheckIn] = useState<CheckInToastInfo | null>(null);

  useEffect(() => {
    document.title = 'Gymkhana';
    document.documentElement.classList.add('gkm-page');
    document.body.classList.add('gkm-page');
    return () => {
      document.documentElement.classList.remove('gkm-page');
      document.body.classList.remove('gkm-page');
    };
  }, []);

  useEffect(() => {
    const state = location.state as LocState | null;
    if (!state?.checkIn) return;
    setCheckIn(state.checkIn);
    navigate(pathname, { replace: true, state: null });
  }, [location.state, navigate, pathname]);

  useEffect(() => {
    setMenu(false);
  }, [pathname]);

  useEffect(() => {
    if (!menu) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenu(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [menu]);

  async function load() {
    setLoading(true);
    setLoadError('');
    try {
      let data = await api<Home>('/api/portal/home');
      if (!data.member?.member) {
        // Re-issue the member cookie from the saved pass before treating this as a
        // genuine sign-out. This also recovers after cookie loss on mobile browsers.
        const session = await api<{ ok?: boolean; memberToken?: string | null }>('/api/portal/session');
        if (session.memberToken) {
          saveMemberPass(session.memberToken);
          data = await api<Home>('/api/portal/home');
        }
      }
      if (!data.member?.member) {
        clearMemberPass();
        setLoadError('Your session is unavailable right now. Please reopen the member site.');
        return;
      }
      setHome(data);
      setLoadError('');
    } catch (err: unknown) {
      // Only an explicit authentication failure should destroy the saved member pass.
      // Transient 5xx/network failures must not log members out.
      if (err instanceof ApiError && err.status === 401) {
        clearMemberPass();
        setLoadError('Your session expired. Please open the member site again.');
        return;
      }
      setLoadError(err instanceof Error ? err.message : 'Could not load your account. Try again.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [navigate]);

  const member = home?.member?.member;
  if (loading && !member) {
    return (
      <main className={`gkm${checkIn ? ' is-cin' : ''}`}>
        <SilkFilm className="gkm-film" />
        {checkIn ? <CheckInToast info={checkIn} onDone={() => setCheckIn(null)} /> : null}
        <section className="gkm-sheet" aria-live="polite">
          <div className="gkm-sheet__card">
            <h1>CHECKING SESSION</h1>
            <p>Restoring your member session…</p>
          </div>
        </section>
      </main>
    );
  }

  if (!member) {
    return (
      <main className={`gkm${checkIn ? ' is-cin' : ''}`}>
        <SilkFilm className="gkm-film" />
        {checkIn ? <CheckInToast info={checkIn} onDone={() => setCheckIn(null)} /> : null}
        {loadError ? (
          <section className="gkm-sheet" role="alert">
            <div className="gkm-sheet__card">
              <h1>ACCOUNT TEMPORARILY UNAVAILABLE</h1>
              <p>{loadError}</p>
              <button type="button" className="gkm-submit" onClick={() => void load()}>TRY AGAIN</button>
            </div>
          </section>
        ) : null}
      </main>
    );
  }

  const ctx: MemberCtx = {
    member,
    announcements: home.announcements ?? [],
    sessions: home.sessions ?? [],
    reload: load,
  };

  return (
    <main className={`gkm${menu ? ' is-menu' : ''}${checkIn ? ' is-cin' : ''}`}>
      <SilkFilm className="gkm-film" />
      {checkIn ? <CheckInToast info={checkIn} onDone={() => setCheckIn(null)} /> : null}
      <button
        type="button"
        className="gkm-burger"
        aria-label={menu ? 'Close menu' : 'Open menu'}
        aria-expanded={menu}
        onClick={() => setMenu((open) => !open)}
      >
        <span /><span /><span />
      </button>
      <div className={`gkm-veil${menu ? ' is-on' : ''}`} onClick={() => setMenu(false)} />
      <aside className={`gkm-side${menu ? ' is-open' : ''}`} aria-hidden={!menu}>
        <button type="button" className="gkm-side__close" aria-label="Close menu" onClick={() => setMenu(false)}>
          <span /><span /><span />
        </button>
        <nav className="gkm-side__nav">
          {LINKS.map((link) => (
            <NavLink key={link.to} to={link.to} end={link.end} className={({ isActive }) => `gkm-side__link${isActive ? ' is-on' : ''}`}>
              {link.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div key={pathname} className="gk-route gkm-route">
        <Outlet context={ctx} />
      </div>
    </main>
  );
}
