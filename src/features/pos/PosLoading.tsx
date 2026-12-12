/** Gymkhana register loading shell — use while page data is still fetching. */
export function PosLoading({ minHeight = 280 }: { minHeight?: number }) {
  return (
    <div className="o-loading o-loading--page" style={{ minHeight }} role="status" aria-live="polite" aria-busy="true">
      <div>
        <div className="o-awning" aria-hidden />
        <p className="o-loading__label">Loading…</p>
        <div className="o-loading-bar" aria-hidden>
          <span />
        </div>
      </div>
    </div>
  );
}