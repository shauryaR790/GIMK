# Why whole-page Vision failed (do not revive)

## Components that caused inaccurate / hallucinated results

1. **`vision.py` whole-page / half-page GPT-4o calls**  
   Model was asked to invent structured JSON (amounts, dates, year_entries) from a full or half card. It filled empty grids with `600`, invented dates, and guessed names when stickers were hard to read.

2. **`pipeline._persist_member` treating model JSON as financial truth**  
   Extracted amounts/paid flags were written straight into `payments` with no cell-level evidence, no crop reference, and `verified=0` never blocking use.

3. **AI used for layout that CV should own**  
   Dual-card splits, due-month-from-arrow, and “which year column” were inferred by the model instead of detecting printed grid lines and cropping cells.

4. **`preprocess._auto_rotate` projection heuristic**  
   Often left open-book spreads upside-down or sideways relative to headers, so the model read the wrong region (or the wrong card) and still returned high confidence.

5. **Member identity collisions**  
   Misread M.No. stamps (e.g. page 16 → `003`) overwrote correct earlier rows (Samajpati). Missing cards (e.g. `004` on a dual spread) were skipped when only one card was returned.

6. **Review UI was JSON-only**  
   No side-by-side crop; operators could not cheaply catch invented amounts.

## Replacement rule

OpenCV establishes geometry and crops. Vision only transcribes a single crop. Empty ink → NULL, no API. Nothing is paid/due until a human approves the crop.
