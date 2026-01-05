import pandas as pd
import numpy as np
from math import sqrt
from pathlib import Path

def analyze(path: str):
    path = Path(path).resolve()
    df = pd.read_csv(path, comment="#")

    # Force numeric types
    df["xor_key0"] = pd.to_numeric(df["xor_key0"], errors="coerce")
    df["chosen_line"] = pd.to_numeric(df["chosen_line"], errors="coerce")
    df["first_byte"] = pd.to_numeric(df["first_byte"], errors="coerce")

    for c in ["line0_t", "line1_t", "line2_t", "line3_t"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # Drop malformed rows
    df = df.dropna(subset=["xor_key0", "chosen_line", "line0_t", "line1_t", "line2_t", "line3_t"]).copy()

    # Convert to ints
    df["xor_key0"] = df["xor_key0"].astype(np.int64)
    df["chosen_line"] = df["chosen_line"].astype(np.int64)

    # IMPORTANT: Pandas Series does not support >>, use NumPy
    xor_arr = df["xor_key0"].to_numpy(dtype=np.int64)
    df["pred_line"] = (np.right_shift(xor_arr, 6) & 0x3).astype(np.int64)

    # Sanity: chosen_line should match argmin of reload times (often the same definition)
    times = df[["line0_t", "line1_t", "line2_t", "line3_t"]].to_numpy(dtype=np.int64)
    df["argmin_line"] = times.argmin(axis=1).astype(np.int64)

    n = len(df)
    acc = float((df["chosen_line"] == df["pred_line"]).mean())
    acc_argmin = float((df["argmin_line"] == df["pred_line"]).mean())

    # Contingency table + chi-square (manual)
    tab = (
        pd.crosstab(df["pred_line"], df["chosen_line"])
        .reindex(index=[0, 1, 2, 3], columns=[0, 1, 2, 3], fill_value=0)
    )
    obs = tab.to_numpy(dtype=float)
    row_sums = obs.sum(axis=1, keepdims=True)
    col_sums = obs.sum(axis=0, keepdims=True)
    total = float(obs.sum())

    exp = row_sums @ (col_sums / total) if total > 0 else np.zeros_like(obs)

    chi2 = float(((obs - exp) ** 2 / np.where(exp == 0, 1, exp)).sum())
    dof = int((obs.shape[0] - 1) * (obs.shape[1] - 1))

    k = min(obs.shape)
    cramers_v = sqrt(chi2 / (total * (k - 1))) if total > 0 else 0.0

    # Hit vs miss gap: compare reload time of predicted line vs average of other 3 lines
    pred = df["pred_line"].to_numpy(dtype=np.int64)
    t_hit = times[np.arange(n), pred]
    t_miss = (times.sum(axis=1) - t_hit) / 3.0
    gap = float(np.mean(t_miss - t_hit))

    # Write per-file summary next to the CSV
    out = path.parent / f"{path.stem}_summary.csv"
    pd.DataFrame([{
        "file": str(path),
        "N": int(n),
        "acc_chosen_eq_pred": acc,
        "acc_argmin_eq_pred": acc_argmin,
        "chi2": chi2,
        "dof": dof,
        "cramers_v": float(cramers_v),
        "mean_miss_minus_hit": gap
    }]).to_csv(out, index=False)

    print(f"Wrote: {out}")

    return {
        "file": str(path),
        "N": int(n),
        "acc_chosen_eq_pred": acc,
        "acc_argmin_eq_pred": acc_argmin,
        "chi2": chi2,
        "dof": dof,
        "cramers_v": float(cramers_v),
        "mean_miss_minus_hit": gap,
    }

def main():
    base = Path(__file__).resolve().parent
    files = [
        base / "cache_TinyAES_mode0.csv",
        base / "cache_TinyAES_mode1.csv",
        base / "cache_TinyAES_mode2.csv",
    ]

    for f in files:
        if not f.exists():
            raise FileNotFoundError(
                f"Could not find {f.name} in: {base}\n"
                f"Move the cache CSVs into that folder, or edit the filenames to include the full path."
            )

    rows = [analyze(str(f)) for f in files]

    combined = base / "cache_TinyAES_ALL_summary.csv"
    pd.DataFrame(rows).to_csv(combined, index=False)
    print(f"Wrote: {combined}")

if __name__ == "__main__":
    main()
