import math
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

# ----------------------------------------------------------------------
# Optional SciPy (for accurate p-values). No downloads; just "use if present".
# ----------------------------------------------------------------------
try:
    from scipy import stats as sp_stats
    HAVE_SCIPY = True
except Exception:
    sp_stats = None
    HAVE_SCIPY = False

# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
LIB_ORDER = ["TinyAES", "BearSSL", "OpenSSL"]   # Part 4: include AES-NI (OpenSSL)
MODES = [0, 1, 2]

# ----------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------
def load_all_data():
    files = list(Path(".").glob("timing_*_mode*.csv"))
    if not files:
        raise FileNotFoundError("No timing csv files found. Run the C harness first.")

    dfs = []
    for f in files:
        parts = f.stem.split("_")
        # expected: timing_<Lib>_mode<d>.csv
        if len(parts) < 3:
            continue
        lib = parts[1]
        try:
            mode = int(parts[2].replace("mode", ""))
        except Exception:
            mode = int(parts[2][-1])

        df = pd.read_csv(f, comment="#")
        df["lib"] = lib
        df["mode"] = mode
        dfs.append(df)

    if not dfs:
        raise FileNotFoundError("Found timing_*_mode*.csv but none could be parsed.")

    out = pd.concat(dfs, ignore_index=True)

    # REQUIRED columns (updated: includes xor_key0 + bucket16_xor_key0)
    expected_cols = {
        "run_id", "mode", "first_byte",
        "xor_key0", "bucket16_xor_key0",
        "hw_first", "hw_plain", "cycles", "lib"
    }
    missing = expected_cols - set(out.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    # Normalize types
    out["mode"] = out["mode"].astype(int)
    out["first_byte"] = out["first_byte"].astype(int)
    out["xor_key0"] = out["xor_key0"].astype(int)
    out["bucket16_xor_key0"] = out["bucket16_xor_key0"].astype(int)
    out["hw_first"] = out["hw_first"].astype(int)
    out["hw_plain"] = out["hw_plain"].astype(int)
    out["cycles"] = out["cycles"].astype(float)

    return out

# ----------------------------------------------------------------------
# Basic stats
# ----------------------------------------------------------------------
def summary_stats(series: pd.Series):
    s = series.astype(float)
    return {
        "mean": float(s.mean()),
        "median": float(s.median()),
        "std": float(s.std(ddof=1)),
        "cv": float(s.std(ddof=1) / s.mean()) if s.mean() != 0 else np.nan,
        "min": float(s.min()),
        "max": float(s.max()),
        "n": int(s.shape[0]),
    }

# ----------------------------------------------------------------------
# Multiple comparisons: Holm–Bonferroni correction
# ----------------------------------------------------------------------
def holm_bonferroni(pvals):
    """
    Return Holm-adjusted p-values for a list/array of p-values.
    """
    pvals = np.asarray(pvals, dtype=float)
    m = np.sum(np.isfinite(pvals))
    adj = np.full_like(pvals, np.nan, dtype=float)
    if m == 0:
        return adj

    idx = np.argsort(pvals)
    sorted_p = pvals[idx]
    running_max = 0.0
    rank = 0

    for k in range(len(sorted_p)):
        p = sorted_p[k]
        if not np.isfinite(p):
            continue
        rank += 1
        factor = (m - rank + 1)
        candidate = factor * p
        running_max = max(running_max, candidate)
        adj[idx[k]] = min(running_max, 1.0)

    return adj

# ----------------------------------------------------------------------
# Welch t-test: t, dof, p-value, and effect size (Hedges' g)
# ----------------------------------------------------------------------
def welch_t_test_full(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return {
            "t": np.nan, "dof": np.nan, "p_two": np.nan,
            "mean_diff": np.nan, "hedges_g": np.nan,
            "n1": int(n1), "n2": int(n2)
        }

    m1, m2 = x.mean(), y.mean()
    v1, v2 = x.var(ddof=1), y.var(ddof=1)
    mean_diff = m1 - m2

    denom = np.sqrt(v1 / n1 + v2 / n2)
    if denom == 0:
        return {
            "t": np.nan, "dof": np.nan, "p_two": np.nan,
            "mean_diff": float(mean_diff), "hedges_g": np.nan,
            "n1": int(n1), "n2": int(n2)
        }

    t = mean_diff / denom

    # Welch–Satterthwaite dof
    num = (v1 / n1 + v2 / n2) ** 2
    den = (v1**2) / (n1**2 * (n1 - 1)) + (v2**2) / (n2**2 * (n2 - 1))
    dof = np.nan if den == 0 else num / den

    # Two-sided p-value
    if HAVE_SCIPY and np.isfinite(dof):
        p_two = 2.0 * sp_stats.t.sf(abs(t), df=dof)
    else:
        # fallback normal approximation (reasonable for large dof)
        p_two = 2.0 * (1.0 - 0.5 * (1.0 + math.erf(abs(t) / math.sqrt(2.0))))

    # Effect size: Hedges' g
    df_pooled = (n1 + n2 - 2)
    if df_pooled <= 0:
        hedges_g = np.nan
    else:
        s_pooled = np.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / df_pooled)
        if not np.isfinite(s_pooled) or s_pooled == 0:
            hedges_g = np.nan
        else:
            d = mean_diff / s_pooled
            J = 1.0 - (3.0 / (4.0 * (n1 + n2) - 9.0))
            hedges_g = J * d

    return {
        "t": float(t), "dof": float(dof), "p_two": float(p_two),
        "mean_diff": float(mean_diff), "hedges_g": float(hedges_g),
        "n1": int(n1), "n2": int(n2)
    }

# ----------------------------------------------------------------------
# One-way ANOVA: F, p-value, eta-squared (η²)
# ----------------------------------------------------------------------
def anova_one_way_full(groups):
    groups = [np.asarray(g, dtype=float) for g in groups if len(g) >= 2]
    k = len(groups)
    if k < 2:
        return {"F": np.nan, "df_between": np.nan, "df_within": np.nan, "p": np.nan, "eta2": np.nan}

    all_data = np.concatenate(groups)
    N = len(all_data)
    if N <= k:
        return {"F": np.nan, "df_between": np.nan, "df_within": np.nan, "p": np.nan, "eta2": np.nan}

    grand_mean = all_data.mean()

    ss_between = 0.0
    ss_within = 0.0
    for g in groups:
        n_i = len(g)
        mean_i = g.mean()
        ss_between += n_i * (mean_i - grand_mean) ** 2
        ss_within += ((g - mean_i) ** 2).sum()

    df_between = k - 1
    df_within = N - k
    if df_between <= 0 or df_within <= 0 or ss_within == 0:
        return {"F": np.nan, "df_between": df_between, "df_within": df_within, "p": np.nan, "eta2": np.nan}

    ms_between = ss_between / df_between
    ms_within = ss_within / df_within
    F = ms_between / ms_within

    if HAVE_SCIPY:
        p = sp_stats.f.sf(F, df_between, df_within)
    else:
        p = np.nan

    ss_total = ss_between + ss_within
    eta2 = (ss_between / ss_total) if ss_total > 0 else np.nan

    return {
        "F": float(F),
        "df_between": int(df_between),
        "df_within": int(df_within),
        "p": float(p) if np.isfinite(p) else np.nan,
        "eta2": float(eta2),
    }

# ----------------------------------------------------------------------
# Correlation (Pearson) with p-values if SciPy exists
# ----------------------------------------------------------------------
def pearson_corr(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 3:
        return {"r": np.nan, "p": np.nan}

    if np.std(x) == 0.0 or np.std(y) == 0.0:
        return {"r": np.nan, "p": np.nan}

    if HAVE_SCIPY:
        r, p = sp_stats.pearsonr(x, y)
        return {"r": float(r), "p": float(p)}
    else:
        r = np.corrcoef(x, y)[0, 1]
        return {"r": float(r), "p": np.nan}

# ----------------------------------------------------------------------
# Part 4 helper: estimate leakage vs noise (mode0 total variance vs mode2 noise)
# ----------------------------------------------------------------------
def _trimmed_std(series: pd.Series, lo=0.01, hi=0.99) -> float:
    x = series.astype(float).to_numpy()
    if x.size < 2:
        return np.nan
    qlo, qhi = np.quantile(x, [lo, hi])
    x = x[(x >= qlo) & (x <= qhi)]
    if x.size < 2:
        return np.nan
    return float(np.std(x, ddof=1))

def leakage_noise_summary(df: pd.DataFrame, libs: list[str]):
    col = "cycles_f" if "cycles_f" in df.columns else "cycles"

    rows = []
    for lib in libs:
        d_noise = df[(df["lib"] == lib) & (df["mode"] == 2)][col]
        d_sig   = df[(df["lib"] == lib) & (df["mode"] == 0)][col]

        if len(d_noise) < 2 or len(d_sig) < 2:
            rows.append({
                "lib": lib,
                "n_mode2": int(len(d_noise)),
                "n_mode0": int(len(d_sig)),
                "noise_std": np.nan,
                "total_std": np.nan,
                "leakage_std": np.nan,
                "snr": np.nan,
                "note": "missing data"
            })
            continue

        noise_std = _trimmed_std(d_noise, 0.01, 0.99)
        total_std = _trimmed_std(d_sig,   0.01, 0.99)

        if not np.isfinite(noise_std) or not np.isfinite(total_std):
            leakage_std = np.nan
            snr = np.nan
        else:
            leakage_std = float(np.sqrt(max(0.0, total_std**2 - noise_std**2)))
            snr = float(leakage_std / noise_std) if noise_std > 0 else np.nan

        rows.append({
            "lib": lib,
            "n_mode2": int(len(d_noise)),
            "n_mode0": int(len(d_sig)),
            "noise_std": noise_std,
            "total_std": total_std,
            "leakage_std": leakage_std,
            "snr": snr,
            "note": ""
        })

    return pd.DataFrame(rows)

# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def main():
    df = load_all_data()

    libs_present = sorted(df["lib"].unique())
    libs = [x for x in LIB_ORDER if x in libs_present] + [x for x in libs_present if x not in LIB_ORDER]

    print("Loaded timing data (counts):")
    print(df.groupby(["lib", "mode"]).size())

    # Filter extreme outliers to make distribution plots cleaner (per lib+mode)
    df["cycles_f"] = df.groupby(["lib", "mode"])["cycles"].transform(
        lambda x: x.clip(x.quantile(0.001), x.quantile(0.999))
    )

    # ------------------------------------------------------------------
    # Summary stats (filtered)
    # ------------------------------------------------------------------
    rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        s = summary_stats(g["cycles_f"])
        rows.append({"lib": lib, "mode": mode, **s})
    pd.DataFrame(rows).to_csv("summary_stats.csv", index=False)
    print("Saved: summary_stats.csv")

    # ------------------------------------------------------------------
    # Welch tests per (lib, mode): HW split, even/odd, low/high 128
    # ------------------------------------------------------------------
    welch_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        cycles = g["cycles_f"]

        low_hw = cycles[g["hw_first"] <= 4]
        high_hw = cycles[g["hw_first"] >= 5]
        even = cycles[g["first_byte"] % 2 == 0]
        odd = cycles[g["first_byte"] % 2 == 1]
        low_128 = cycles[g["first_byte"] <= 127]
        high_128 = cycles[g["first_byte"] >= 128]

        r1 = welch_t_test_full(low_hw, high_hw)
        r2 = welch_t_test_full(even, odd)
        r3 = welch_t_test_full(low_128, high_128)

        welch_rows.append({
            "lib": lib, "mode": mode,

            "t_hw_low_vs_high": r1["t"],
            "dof_hw_low_vs_high": r1["dof"],
            "p_hw_low_vs_high": r1["p_two"],
            "mean_diff_hw_low_vs_high": r1["mean_diff"],
            "hedges_g_hw_low_vs_high": r1["hedges_g"],
            "n_low_hw": r1["n1"], "n_high_hw": r1["n2"],

            "t_even_vs_odd": r2["t"],
            "dof_even_vs_odd": r2["dof"],
            "p_even_vs_odd": r2["p_two"],
            "mean_diff_even_vs_odd": r2["mean_diff"],
            "hedges_g_even_vs_odd": r2["hedges_g"],
            "n_even": r2["n1"], "n_odd": r2["n2"],

            "t_firstbyte_0_127_vs_128_255": r3["t"],
            "dof_firstbyte_0_127_vs_128_255": r3["dof"],
            "p_firstbyte_0_127_vs_128_255": r3["p_two"],
            "mean_diff_0_127_vs_128_255": r3["mean_diff"],
            "hedges_g_0_127_vs_128_255": r3["hedges_g"],
            "n_0_127": r3["n1"], "n_128_255": r3["n2"],
        })

    pd.DataFrame(welch_rows).to_csv("welch_tests_per_lib_mode.csv", index=False)
    print("Saved: welch_tests_per_lib_mode.csv")

    # ------------------------------------------------------------------
    # Cross-mode Welch tests per lib (mode0 vs mode1 vs mode2)
    # ------------------------------------------------------------------
    welch_modes = []
    for lib in libs_present:
        for a, b in [(0, 1), (0, 2), (1, 2)]:
            g0 = df[(df["lib"] == lib) & (df["mode"] == a)]["cycles_f"]
            g1 = df[(df["lib"] == lib) & (df["mode"] == b)]["cycles_f"]
            r = welch_t_test_full(g0, g1)
            welch_modes.append({
                "lib": lib, "mode_a": a, "mode_b": b,
                "t": r["t"], "dof": r["dof"], "p": r["p_two"],
                "mean_diff": r["mean_diff"], "hedges_g": r["hedges_g"],
                "n_mode_a": r["n1"], "n_mode_b": r["n2"],
            })

    pd.DataFrame(welch_modes).to_csv("welch_tests_modes.csv", index=False)
    print("Saved: welch_tests_modes.csv")

    # ------------------------------------------------------------------
    # ANOVA per (lib, mode): hw_first groups, first_byte groups
    # plus ANOVA across modes per lib
    # ------------------------------------------------------------------
    anova_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        groups_hw = []
        for hw in sorted(g["hw_first"].unique()):
            arr = g[g["hw_first"] == hw]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_hw.append(arr)
        a_hw = anova_one_way_full(groups_hw)

        groups_fb = []
        for fb in sorted(g["first_byte"].unique()):
            arr = g[g["first_byte"] == fb]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_fb.append(arr)
        a_fb = anova_one_way_full(groups_fb)

        anova_rows.append({
            "lib": lib, "mode": mode,

            "F_hw_first": a_hw["F"],
            "df_between_hw_first": a_hw["df_between"],
            "df_within_hw_first": a_hw["df_within"],
            "p_hw_first": a_hw["p"],
            "eta2_hw_first": a_hw["eta2"],
            "num_hw_groups": len(groups_hw),

            "F_first_byte": a_fb["F"],
            "df_between_first_byte": a_fb["df_between"],
            "df_within_first_byte": a_fb["df_within"],
            "p_first_byte": a_fb["p"],
            "eta2_first_byte": a_fb["eta2"],
            "num_first_byte_groups": len(groups_fb),
        })

    pd.DataFrame(anova_rows).to_csv("anova_per_lib_mode.csv", index=False)
    print("Saved: anova_per_lib_mode.csv")

    anova_modes = []
    for lib in libs_present:
        groups_modes = []
        for mode in sorted(df["mode"].unique()):
            arr = df[(df["lib"] == lib) & (df["mode"] == mode)]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_modes.append(arr)
        a = anova_one_way_full(groups_modes)
        anova_modes.append({
            "lib": lib,
            "F_modes": a["F"],
            "df_between_modes": a["df_between"],
            "df_within_modes": a["df_within"],
            "p_modes": a["p"],
            "eta2_modes": a["eta2"],
            "num_mode_groups": len(groups_modes),
        })

    pd.DataFrame(anova_modes).to_csv("anova_modes_per_lib.csv", index=False)
    print("Saved: anova_modes_per_lib.csv")

    # ------------------------------------------------------------------
    # Correlations (per lib+mode) between timing and hw_first / hw_plain
    # ------------------------------------------------------------------
    corr_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        c1 = pearson_corr(g["cycles_f"].to_numpy(), g["hw_first"].to_numpy())
        c2 = pearson_corr(g["cycles_f"].to_numpy(), g["hw_plain"].to_numpy())
        corr_rows.append({
            "lib": lib, "mode": mode,
            "pearson_r_cycles_vs_hw_first": c1["r"],
            "p_cycles_vs_hw_first": c1["p"],
            "pearson_r_cycles_vs_hw_plain": c2["r"],
            "p_cycles_vs_hw_plain": c2["p"],
        })

    pd.DataFrame(corr_rows).to_csv("correlations_per_lib_mode.csv", index=False)
    print("Saved: correlations_per_lib_mode.csv")

    # ------------------------------------------------------------------
    # NEW (Part 3–aligned): ANOVA by bucket16_xor_key0 per (lib, mode)
    # ------------------------------------------------------------------
    anova_xor_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        groups_b = []
        for b in sorted(g["bucket16_xor_key0"].unique()):
            arr = g[g["bucket16_xor_key0"] == b]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_b.append(arr)
        a_b = anova_one_way_full(groups_b)

        anova_xor_rows.append({
            "lib": lib, "mode": mode,
            "F_bucket16_xor_key0": a_b["F"],
            "df_between_bucket16_xor_key0": a_b["df_between"],
            "df_within_bucket16_xor_key0": a_b["df_within"],
            "p_bucket16_xor_key0": a_b["p"],
            "eta2_bucket16_xor_key0": a_b["eta2"],
            "num_bucket_groups": len(groups_b),
        })

    pd.DataFrame(anova_xor_rows).to_csv("anova_bucket16_xor_key0_per_lib_mode.csv", index=False)
    print("Saved: anova_bucket16_xor_key0_per_lib_mode.csv")

    # ------------------------------------------------------------------
    # NEW: Correlation between cycles and xor_key0 (per lib+mode)
    # ------------------------------------------------------------------
    corr_xor_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        c = pearson_corr(g["cycles_f"].to_numpy(), g["xor_key0"].to_numpy())
        corr_xor_rows.append({
            "lib": lib, "mode": mode,
            "pearson_r_cycles_vs_xor_key0": c["r"],
            "p_cycles_vs_xor_key0": c["p"],
        })

    pd.DataFrame(corr_xor_rows).to_csv("correlations_xor_key0_per_lib_mode.csv", index=False)
    print("Saved: correlations_xor_key0_per_lib_mode.csv")

    # ------------------------------------------------------------------
    # Exploratory scan: TinyAES bucket16 (plaintext) vs rest (per mode)
    # (kept as you had it)
    # ------------------------------------------------------------------
    scan_rows = []
    for mode in sorted(df["mode"].unique()):
        sub = df[(df["mode"] == mode) & (df["lib"] == "TinyAES")].copy()
        if sub.empty:
            continue

        sub["bucket16"] = sub["first_byte"] // 16
        pvals = []
        tmp = []
        buckets = sorted(sub["bucket16"].unique())

        for b in buckets:
            group_b = sub[sub["bucket16"] == b]["cycles_f"].to_numpy()
            group_rest = sub[sub["bucket16"] != b]["cycles_f"].to_numpy()
            r = welch_t_test_full(group_b, group_rest)
            tmp.append((b, r))
            pvals.append(r["p_two"])

        p_adj = holm_bonferroni(pvals)

        for i, (b, r) in enumerate(tmp):
            scan_rows.append({
                "mode": mode,
                "bucket16": b,
                "t": r["t"],
                "dof": r["dof"],
                "p_raw": r["p_two"],
                "p_holm": float(p_adj[i]) if np.isfinite(p_adj[i]) else np.nan,
                "mean_diff": r["mean_diff"],
                "hedges_g": r["hedges_g"],
                "n_bucket": r["n1"],
                "n_rest": r["n2"],
            })

    pd.DataFrame(scan_rows).to_csv("tinyAES_bucket16_scan_holm.csv", index=False)
    print("Saved: tinyAES_bucket16_scan_holm.csv")

    # ------------------------------------------------------------------
    # NEW (Part 3–aligned): TinyAES bucket16_xor_key0 vs rest (per mode)
    # ------------------------------------------------------------------
    scan_xor_rows = []
    for mode in sorted(df["mode"].unique()):
        sub = df[(df["mode"] == mode) & (df["lib"] == "TinyAES")].copy()
        if sub.empty:
            continue

        pvals = []
        tmp = []
        buckets = sorted(sub["bucket16_xor_key0"].unique())

        for b in buckets:
            group_b = sub[sub["bucket16_xor_key0"] == b]["cycles_f"].to_numpy()
            group_rest = sub[sub["bucket16_xor_key0"] != b]["cycles_f"].to_numpy()
            r = welch_t_test_full(group_b, group_rest)
            tmp.append((b, r))
            pvals.append(r["p_two"])

        p_adj = holm_bonferroni(pvals)

        for i, (b, r) in enumerate(tmp):
            scan_xor_rows.append({
                "mode": mode,
                "bucket16_xor_key0": b,
                "t": r["t"],
                "dof": r["dof"],
                "p_raw": r["p_two"],
                "p_holm": float(p_adj[i]) if np.isfinite(p_adj[i]) else np.nan,
                "mean_diff": r["mean_diff"],
                "hedges_g": r["hedges_g"],
                "n_bucket": r["n1"],
                "n_rest": r["n2"],
            })

    pd.DataFrame(scan_xor_rows).to_csv("tinyAES_bucket16_xor_key0_scan_holm.csv", index=False)
    print("Saved: tinyAES_bucket16_xor_key0_scan_holm.csv")

    # ------------------------------------------------------------------
    # Part 4: Leakage/noise summary (includes OpenSSL) -- robust version
    # ------------------------------------------------------------------
    leak_df = leakage_noise_summary(df, [lib for lib in LIB_ORDER if lib in libs_present])
    print("\n=== LEAKAGE REDUCTION SUMMARY (Mode0 total vs Mode2 noise) ===")
    print(leak_df.to_string(index=False))
    leak_df.to_csv("leakage_comparison_part4.csv", index=False)
    print("Saved: leakage_comparison_part4.csv")

    # ------------------------------------------------------------------
    # Plotting per mode  (UNCHANGED)
    # ------------------------------------------------------------------
    for mode in sorted(df["mode"].unique()):
        sub = df[df["mode"] == mode].copy()
        print(f"making plots for mode {mode}...")

        # 1) boxplot comparison (filtered)
        plt.figure(figsize=(7, 5))
        sns.boxplot(
            data=sub,
            x="lib",
            y="cycles_f",
            showfliers=False,
            order=[l for l in LIB_ORDER if l in sub["lib"].unique()],
        )
        plt.title(f"boxplot comparison (mode {mode})")
        plt.ylabel("cpu cycles (filtered)")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"boxplot_mode{mode}.png", dpi=200)
        plt.close()

        # 2) mean cycles vs first plaintext byte (RAW)
        plt.figure(figsize=(10, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            sub_lib = sub[sub["lib"] == lib]
            mean_by_byte = sub_lib.groupby("first_byte")["cycles"].mean()
            plt.plot(mean_by_byte.index, mean_by_byte.values, marker=".", label=lib)
        plt.title(f"mean cycles vs first plaintext byte (mode {mode})")
        plt.xlabel("first byte value (0–255)")
        plt.ylabel("mean cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # 3) MIN cycles vs first plaintext byte (RAW)
        plt.figure(figsize=(10, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            sub_lib = sub[sub["lib"] == lib]
            min_by_byte = sub_lib.groupby("first_byte")["cycles"].min()
            plt.plot(min_by_byte.index, min_by_byte.values, marker=".", label=lib)
        plt.title(f"MIN cycles vs first plaintext byte (mode {mode})")
        plt.xlabel("first byte value (0–255)")
        plt.ylabel("min cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"min_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # 4) mean cycles vs hamming weight of first byte (RAW)
        plt.figure(figsize=(8, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            mean_by_hw = sub[sub["lib"] == lib].groupby("hw_first")["cycles"].mean()
            plt.plot(mean_by_hw.index, mean_by_hw.values, marker="o", label=lib)
        plt.title(f"mean cycles vs hamming weight (first byte) – mode {mode}")
        plt.xlabel("hamming weight of first byte (0–8)")
        plt.ylabel("mean cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_hw_first_mode{mode}.png", dpi=200)
        plt.close()

        # 5) mean cycles vs total hamming weight of plaintext (RAW)
        plt.figure(figsize=(8, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            mean_by_hw_plain = sub[sub["lib"] == lib].groupby("hw_plain")["cycles"].mean()
            plt.plot(mean_by_hw_plain.index, mean_by_hw_plain.values, marker=".", label=lib)
        plt.title(f"mean cycles vs hamming weight (plaintext) – mode {mode}")
        plt.xlabel("hamming weight of plaintext (0–128)")
        plt.ylabel("mean cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_hw_plain_mode{mode}.png", dpi=200)
        plt.close()

        # 6) histogram (filtered)
        plt.figure(figsize=(10, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            sns.histplot(
                sub[sub["lib"] == lib]["cycles_f"],
                bins=40,
                alpha=0.6,
                label=lib,
                edgecolor="black",
            )
        plt.title(f"histogram of AES timings (mode {mode})")
        plt.xlabel("cpu cycles (filtered)")
        plt.ylabel("frequency")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"hist_mode{mode}.png", dpi=200)
        plt.close()

        # 7) bucket-by-16: mean & min cycles vs first_byte//16
        plt.figure(figsize=(9, 5))
        for lib in [l for l in LIB_ORDER if l in sub["lib"].unique()]:
            sub_lib = sub[sub["lib"] == lib].copy()
            sub_lib["bucket16"] = sub_lib["first_byte"] // 16
            mean_by_bucket = sub_lib.groupby("bucket16")["cycles"].mean()
            min_by_bucket = sub_lib.groupby("bucket16")["cycles"].min()

            plt.plot(mean_by_bucket.index, mean_by_bucket.values, marker="o", label=f"{lib} mean")
            plt.plot(min_by_bucket.index, min_by_bucket.values, marker="x", linestyle="--", label=f"{lib} min")

        plt.title(f"cycles vs first_byte//16 (cache-line buckets) – mode {mode}")
        plt.xlabel("first_byte // 16 (0–15)")
        plt.ylabel("cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"bucket16_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # 8) TinyAES bucket16 mean ± SE (RAW)
        if "TinyAES" in sub["lib"].unique():
            tiny = sub[sub["lib"] == "TinyAES"].copy()
            tiny["bucket16"] = tiny["first_byte"] // 16

            stats_bucket = tiny.groupby("bucket16")["cycles"].agg(["mean", "std", "count"])
            stats_bucket["se"] = stats_bucket["std"] / np.sqrt(stats_bucket["count"])

            plt.figure(figsize=(9, 5))
            plt.errorbar(
                stats_bucket.index,
                stats_bucket["mean"],
                yerr=stats_bucket["se"],
                fmt="o-",
                capsize=3,
            )
            plt.title(f"TinyAES: mean±SE cycles vs first_byte//16 – mode {mode}")
            plt.xlabel("first_byte // 16 (0–15)")
            plt.ylabel("cpu cycles (raw)")
            plt.grid(True, linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(f"tinyAES_bucket16_mean_se_mode{mode}.png", dpi=200)
            plt.close()

        # 9) heatmap bucket16 vs timing band (TinyAES only)
        if "TinyAES" in sub["lib"].unique():
            sub_tiny = sub[sub["lib"] == "TinyAES"].copy()
            sub_tiny["bucket16"] = sub_tiny["first_byte"] // 16

            try:
                sub_tiny["band"] = pd.qcut(sub_tiny["cycles"], 5, labels=False)
            except ValueError:
                sub_tiny["band"] = np.nan

            if sub_tiny["band"].notna().any():
                heat = sub_tiny.groupby(["bucket16", "band"]).size().unstack(fill_value=0)
                plt.figure(figsize=(7, 5))
                sns.heatmap(heat, annot=False, cmap="viridis")
                plt.title(f"TinyAES: timing band vs first_byte//16 – mode {mode}")
                plt.xlabel("timing band (0=fast, 4=slow)")
                plt.ylabel("first_byte//16 (0–15)")
                plt.tight_layout()
                plt.savefig(f"tinyAES_heatmap_bucket_band_mode{mode}.png", dpi=200)
                plt.close()

        # 10) |Welch t| per bucket16 vs rest (TinyAES)
        if "TinyAES" in sub["lib"].unique():
            sub_tiny = sub[sub["lib"] == "TinyAES"].copy()
            sub_tiny["bucket16"] = sub_tiny["first_byte"] // 16

            t_values = []
            buckets = sorted(sub_tiny["bucket16"].unique())
            for b in buckets:
                group_b = sub_tiny[sub_tiny["bucket16"] == b]["cycles"]
                group_rest = sub_tiny[sub_tiny["bucket16"] != b]["cycles"]
                r = welch_t_test_full(group_b, group_rest)
                t_values.append(abs(r["t"]) if np.isfinite(r["t"]) else 0.0)

            plt.figure(figsize=(8, 4))
            plt.bar(buckets, t_values)
            plt.title(f"TinyAES: |Welch t| per bucket16 – mode {mode}")
            plt.xlabel("first_byte//16 bucket")
            plt.ylabel("|t-statistic| vs all other buckets")
            plt.grid(True, linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(f"tinyAES_tstat_bucket_mode{mode}.png", dpi=200)
            plt.close()

    print("\nAll plots generated for each mode (TinyAES vs BearSSL vs OpenSSL)\n")
    print("All outputs generated.")

if __name__ == "__main__":
    main()
