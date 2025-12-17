import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
from pathlib import Path

# ----------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------

def load_all_data():
    files = list(Path(".").glob("timing_*_mode*.csv"))
    if not files:
        raise FileNotFoundError("no timing csv files found, run the c code first")

    dfs = []
    for f in files:
        parts = f.stem.split("_")
        lib = parts[1]          # library name (TinyAES or BearSSL)
        mode = int(parts[2][-1])  # extract mode number from filename
        df = pd.read_csv(f, comment="#")
        df["lib"] = lib
        df["mode"] = mode
        dfs.append(df)
    return pd.concat(dfs, ignore_index=True)

# ----------------------------------------------------------------------
# Basic stats
# ----------------------------------------------------------------------

def stats(name, series):
    return {
        "impl": name,
        "mean": series.mean(),
        "median": series.median(),
        "std": series.std(),
        "cv": series.std() / series.mean(),  # coefficient of variation
        "min": series.min(),
        "max": series.max(),
    }

# ----------------------------------------------------------------------
# Welch's t-test
# ----------------------------------------------------------------------

def welch_t_test(x, y):
    """
    Compute Welch's t-test between two 1D samples x and y.
    Returns (t_stat, dof). No p-value to avoid extra dependencies.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)

    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return np.nan, np.nan

    m1, m2 = x.mean(), y.mean()
    v1, v2 = x.var(ddof=1), y.var(ddof=1)

    denom = np.sqrt(v1 / n1 + v2 / n2)
    if denom == 0:
        return np.nan, np.nan
    t = (m1 - m2) / denom

    num = (v1 / n1 + v2 / n2) ** 2
    den = (v1**2) / (n1**2 * (n1 - 1)) + (v2**2) / (n2**2 * (n2 - 1))
    if den == 0:
        dof = np.nan
    else:
        dof = num / den

    return t, dof

# ----------------------------------------------------------------------
# One-way ANOVA
# ----------------------------------------------------------------------

def anova_one_way(groups):
    """
    One-way ANOVA F-test for k >= 2 groups.
    'groups' is a list of 1D numpy arrays.
    Returns (F, df_between, df_within).
    """
    groups = [np.asarray(g, dtype=float) for g in groups if len(g) >= 2]
    k = len(groups)
    if k < 2:
        return np.nan, np.nan, np.nan

    all_data = np.concatenate(groups)
    N = len(all_data)
    if N <= k:
        return np.nan, np.nan, np.nan

    grand_mean = all_data.mean()

    # between-group sum of squares
    ss_between = 0.0
    for g in groups:
        n_i = len(g)
        mean_i = g.mean()
        ss_between += n_i * (mean_i - grand_mean) ** 2

    # within-group sum of squares
    ss_within = 0.0
    for g in groups:
        mean_i = g.mean()
        ss_within += ((g - mean_i) ** 2).sum()

    df_between = k - 1
    df_within = N - k
    if df_between <= 0 or df_within <= 0 or ss_within == 0:
        return np.nan, df_between, df_within

    ms_between = ss_between / df_between
    ms_within = ss_within / df_within
    F = ms_between / ms_within

    return F, df_between, df_within

# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main():
    # read all csv files and merge them together
    df = load_all_data()
    print("loaded timing data:")
    print(df.groupby(["lib", "mode"]).size())

    # clip extreme outliers to make distribution plots cleaner
    df["cycles_f"] = df.groupby(["lib", "mode"])["cycles"].transform(
        lambda x: x.clip(x.quantile(0.001), x.quantile(0.999))
    )

    # summary statistics per (lib, mode) using filtered cycles
    summary = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        s = stats(f"{lib}_mode{mode}", g["cycles_f"])
        s["lib"], s["mode"] = lib, mode
        summary.append(s)
    pd.DataFrame(summary).to_csv("summary_stats.csv", index=False)
    print("\nsaved summary statistics to summary_stats.csv\n")

    # ------------------------------------------------------------------
    # Welch's t-tests (per (lib, mode)) using filtered cycles
    # ------------------------------------------------------------------
    welch_rows = []

    for (lib, mode), g in df.groupby(["lib", "mode"]):
        cycles_f = g["cycles_f"]

        # W1: low vs high Hamming weight of first byte (<=4 vs >=5)
        low_hw = cycles_f[g["hw_first"] <= 4]
        high_hw = cycles_f[g["hw_first"] >= 5]
        t_hw, df_hw = welch_t_test(low_hw, high_hw)

        # W2: even vs odd first byte
        even = cycles_f[g["first_byte"] % 2 == 0]
        odd = cycles_f[g["first_byte"] % 2 == 1]
        t_even_odd, df_even_odd = welch_t_test(even, odd)

        # W3: first_byte in [0..127] vs [128..255]
        low_128 = cycles_f[g["first_byte"] <= 127]
        high_128 = cycles_f[g["first_byte"] >= 128]
        t_128, df_128 = welch_t_test(low_128, high_128)

        welch_rows.append({
            "lib": lib,
            "mode": mode,
            "t_hw_low_vs_high": t_hw,
            "dof_hw_low_vs_high": df_hw,
            "n_low_hw": len(low_hw),
            "n_high_hw": len(high_hw),
            "t_even_vs_odd": t_even_odd,
            "dof_even_vs_odd": df_even_odd,
            "n_even": len(even),
            "n_odd": len(odd),
            "t_firstbyte_0_127_vs_128_255": t_128,
            "dof_firstbyte_0_127_vs_128_255": df_128,
            "n_0_127": len(low_128),
            "n_128_255": len(high_128),
        })

    welch_df = pd.DataFrame(welch_rows)
    welch_df.to_csv("welch_tests_per_lib_mode.csv", index=False)
    print("saved Welch per-(lib,mode) tests to welch_tests_per_lib_mode.csv")

    # W4: cross-mode comparison for each library
    welch_modes_rows = []
    for lib in df["lib"].unique():
        for m0, m1 in [(0, 1), (0, 2), (1, 2)]:
            g0 = df[(df["lib"] == lib) & (df["mode"] == m0)]["cycles_f"]
            g1 = df[(df["lib"] == lib) & (df["mode"] == m1)]["cycles_f"]
            t_mode, df_mode = welch_t_test(g0, g1)
            welch_modes_rows.append({
                "lib": lib,
                "mode_a": m0,
                "mode_b": m1,
                "t_mode_a_vs_b": t_mode,
                "dof_mode_a_vs_b": df_mode,
                "n_mode_a": len(g0),
                "n_mode_b": len(g1),
            })

    welch_modes_df = pd.DataFrame(welch_modes_rows)
    welch_modes_df.to_csv("welch_tests_modes.csv", index=False)
    print("saved Welch cross-mode tests to welch_tests_modes.csv")

    # ------------------------------------------------------------------
    # ANOVA tests (per (lib, mode)) using filtered cycles
    # ------------------------------------------------------------------
    anova_rows = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        # A1: ANOVA over hw_first = 0..8
        groups_hw = []
        hw_values = sorted(g["hw_first"].unique())
        for hw in hw_values:
            arr = g[g["hw_first"] == hw]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_hw.append(arr)
        F_hw, dfb_hw, dfw_hw = anova_one_way(groups_hw)

        # A2: ANOVA over first_byte values (only groups with >=2 samples)
        groups_fb = []
        fb_values = sorted(g["first_byte"].unique())
        for fb in fb_values:
            arr = g[g["first_byte"] == fb]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_fb.append(arr)
        F_fb, dfb_fb, dfw_fb = anova_one_way(groups_fb)

        anova_rows.append({
            "lib": lib,
            "mode": mode,
            "F_hw_first": F_hw,
            "df_between_hw_first": dfb_hw,
            "df_within_hw_first": dfw_hw,
            "num_hw_groups": len(groups_hw),
            "F_first_byte": F_fb,
            "df_between_first_byte": dfb_fb,
            "df_within_first_byte": dfw_fb,
            "num_first_byte_groups": len(groups_fb),
        })

    anova_df = pd.DataFrame(anova_rows)
    anova_df.to_csv("anova_per_lib_mode.csv", index=False)
    print("saved ANOVA per-(lib,mode) tests to anova_per_lib_mode.csv")

    # A3: ANOVA over modes (0,1,2) for each library
    anova_modes_rows = []
    for lib in df["lib"].unique():
        groups_modes = []
        modes_present = sorted(df["mode"].unique())
        for mode in modes_present:
            arr = df[(df["lib"] == lib) & (df["mode"] == mode)]["cycles_f"].to_numpy()
            if len(arr) >= 2:
                groups_modes.append(arr)
        F_modes, dfb_modes, dfw_modes = anova_one_way(groups_modes)
        anova_modes_rows.append({
            "lib": lib,
            "F_modes": F_modes,
            "df_between_modes": dfb_modes,
            "df_within_modes": dfw_modes,
            "num_mode_groups": len(groups_modes),
        })

    anova_modes_df = pd.DataFrame(anova_modes_rows)
    anova_modes_df.to_csv("anova_modes_per_lib.csv", index=False)
    print("saved ANOVA over modes to anova_modes_per_lib.csv")

    # ------------------------------------------------------------------
    # Plotting per mode
    # ------------------------------------------------------------------
    for mode in sorted(df["mode"].unique()):
        sub = df[df["mode"] == mode]
        print(f"making plots for mode {mode}...")

        # 1. kde distribution (filtered)
        plt.figure(figsize=(10, 5))
        sns.kdeplot(
            data=sub, x="cycles_f", hue="lib", fill=True, alpha=0.4, linewidth=1.2
        )
        plt.title(f"kde distribution (mode {mode})")
        plt.xlabel("cpu cycles (filtered)")
        plt.ylabel("density")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"kde_mode{mode}.png", dpi=200)
        plt.close()

        # 2. boxplot comparison (filtered)
        plt.figure(figsize=(6, 5))
        sns.boxplot(
            data=sub,
            x="lib",
            y="cycles_f",
            showfliers=False,
            palette="Set2",
        )
        plt.title(f"boxplot comparison (mode {mode})")
        plt.ylabel("cpu cycles (filtered)")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"boxplot_mode{mode}.png", dpi=200)
        plt.close()

        # 3. mean cycles vs first plaintext byte (RAW)
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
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

        # 3b. MIN cycles vs first plaintext byte (RAW)
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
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

        # 4. mean cycles vs hamming weight of first byte (RAW)
        plt.figure(figsize=(8, 5))
        for lib in sub["lib"].unique():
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

        # 5. mean cycles vs total hamming weight of plaintext (RAW)
        plt.figure(figsize=(8, 5))
        for lib in sub["lib"].unique():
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

        # 6. histogram for visual comparison (filtered)
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
            sns.histplot(
                sub[sub["lib"] == lib]["cycles_f"],
                bins=40,
                alpha=0.6,
                label=lib,
                edgecolor="black",
            )
        plt.title(f"histogram of aes timings (mode {mode})")
        plt.xlabel("cpu cycles (filtered)")
        plt.ylabel("frequency")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"hist_mode{mode}.png", dpi=200)
        plt.close()

        # 7. Welch HW comparison plot (low vs high HW, filtered)
        plt.figure(figsize=(8, 5))
        for lib in sub["lib"].unique():
            g_lib = sub[sub["lib"] == lib]
            low = g_lib[g_lib["hw_first"] <= 4]["cycles_f"]
            high = g_lib[g_lib["hw_first"] >= 5]["cycles_f"]

            if len(low) > 1:
                sns.kdeplot(low, fill=True, alpha=0.3, label=f"{lib} low HW (<=4)")
            if len(high) > 1:
                sns.kdeplot(high, fill=True, alpha=0.3, label=f"{lib} high HW (>=5)")

        plt.title(f"Welch groups – low vs high HW (mode {mode})")
        plt.xlabel("cpu cycles (filtered)")
        plt.ylabel("density")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"welch_hw_groups_mode{mode}.png", dpi=200)
        plt.close()

        # 8. Scatter cycles vs first byte (filtered)
        plt.figure(figsize=(10, 5))
        sns.scatterplot(
            data=sub,
            x="first_byte",
            y="cycles_f",
            hue="lib",
            alpha=0.3,
            s=8,
        )
        plt.title(f"cycles vs first byte (mode {mode})")
        plt.xlabel("first byte (0–255)")
        plt.ylabel("cpu cycles (filtered)")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"scatter_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # 9. ANOVA-style residuals vs HW(first byte) (filtered)
        plt.figure(figsize=(10, 5))
        means_hw = sub.groupby("hw_first")["cycles_f"].transform("mean")
        residuals = sub["cycles_f"] - means_hw

        sns.scatterplot(
            x=sub["hw_first"],
            y=residuals,
            hue=sub["lib"],
            alpha=0.3,
            s=8,
        )
        plt.axhline(0, linestyle="--", linewidth=1)
        plt.title(f"ANOVA residuals vs HW(first byte) (mode {mode})")
        plt.xlabel("hamming weight of first byte (0–8)")
        plt.ylabel("residual cycles (filtered)")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"anova_residuals_hw_mode{mode}.png", dpi=200)
        plt.close()

        # --------------------------------------------------------------
        # 10. Bucket-by-16: mean & min cycles vs first_byte//16
        # --------------------------------------------------------------
        plt.figure(figsize=(9, 5))
        for lib in sub["lib"].unique():
            sub_lib = sub[sub["lib"] == lib].copy()
            sub_lib["bucket16"] = sub_lib["first_byte"] // 16
            mean_by_bucket = sub_lib.groupby("bucket16")["cycles"].mean()
            min_by_bucket = sub_lib.groupby("bucket16")["cycles"].min()

            plt.plot(mean_by_bucket.index,
                     mean_by_bucket.values,
                     marker="o",
                     label=f"{lib} mean")
            plt.plot(min_by_bucket.index,
                     min_by_bucket.values,
                     marker="x",
                     linestyle="--",
                     label=f"{lib} min")

        plt.title(f"cycles vs first_byte//16 (cache-line buckets) – mode {mode}")
        plt.xlabel("first_byte // 16 (0–15)")
        plt.ylabel("cpu cycles (raw)")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"bucket16_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # --------------------------------------------------------------
        # 10b. Leakage-focused: TinyAES bucket16 mean ± standard error
        # --------------------------------------------------------------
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

        # --------------------------------------------------------------
        # 11. Fraction of "fast" runs vs first byte (per lib)
        # --------------------------------------------------------------
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
            sub_lib = sub[sub["lib"] == lib]
            thr = sub_lib["cycles"].quantile(0.20)  # 20th percentile

            frac_fast = (
                sub_lib.assign(is_fast=sub_lib["cycles"] <= thr)
                       .groupby("first_byte")["is_fast"]
                       .mean()
            )
            plt.plot(frac_fast.index,
                     frac_fast.values,
                     marker=".",
                     label=f"{lib} (thr={thr:.0f})")

        plt.title(f"fraction of fast runs vs first byte – mode {mode}")
        plt.xlabel("first byte (0–255)")
        plt.ylabel("fraction cycles <= 20th percentile")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"fraction_fast_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # --------------------------------------------------------------
        # 12. Distribution comparison: "fast" vs "slow" byte sets
        #      (TinyAES only, heuristic groups based on first_byte % 16)
        # --------------------------------------------------------------
        for lib in sub["lib"].unique():
            if lib != "TinyAES":
                continue
            sub_tiny = sub[sub["lib"] == lib]

            fast_group = sub_tiny[sub_tiny["first_byte"] % 16 < 4]["cycles"]
            slow_group = sub_tiny[
                (sub_tiny["first_byte"] % 16 >= 8) &
                (sub_tiny["first_byte"] % 16 < 12)
            ]["cycles"]

            if len(fast_group) < 10 or len(slow_group) < 10:
                continue

            plt.figure(figsize=(8, 5))
            sns.kdeplot(fast_group, fill=True, alpha=0.4,
                        label="fast bytes (mod16 < 4)")
            sns.kdeplot(slow_group, fill=True, alpha=0.4,
                        label="slow bytes (mod16 in 8..11)")
            plt.title(f"TinyAES: cycle distributions for two byte sets – mode {mode}")
            plt.xlabel("cpu cycles (raw)")
            plt.ylabel("density")
            plt.legend()
            plt.grid(True, linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(f"tinyAES_fast_vs_slow_mode{mode}.png", dpi=200)
            plt.close()

        # --------------------------------------------------------------
        # 13. Heatmap: bucket16 vs timing band (TinyAES only)
        # --------------------------------------------------------------
        for lib in sub["lib"].unique():
            if lib != "TinyAES":
                continue
            sub_tiny = sub[sub["lib"] == lib].copy()
            sub_tiny["bucket16"] = sub_tiny["first_byte"] // 16

            # discretise cycles into 5 quantile bands (0 = fast, 4 = slow)
            try:
                sub_tiny["band"] = pd.qcut(sub_tiny["cycles"], 5, labels=False)
            except ValueError:
                # not enough unique values
                continue

            heat = (
                sub_tiny.groupby(["bucket16", "band"])
                        .size()
                        .unstack(fill_value=0)
            )

            plt.figure(figsize=(7, 5))
            sns.heatmap(heat, annot=False, cmap="viridis")
            plt.title(f"TinyAES: timing band vs first_byte//16 – mode {mode}")
            plt.xlabel("timing band (0=fast, 4=slow)")
            plt.ylabel("first_byte//16 (0–15)")
            plt.tight_layout()
            plt.savefig(f"tinyAES_heatmap_bucket_band_mode{mode}.png", dpi=200)
            plt.close()

        # --------------------------------------------------------------
        # 14. t-statistic per bucket16 vs all other buckets (TinyAES)
        # --------------------------------------------------------------
        for lib in sub["lib"].unique():
            if lib != "TinyAES":
                continue
            sub_tiny = sub[sub["lib"] == lib].copy()
            sub_tiny["bucket16"] = sub_tiny["first_byte"] // 16

            t_values = []
            buckets = sorted(sub_tiny["bucket16"].unique())
            for b in buckets:
                group_b = sub_tiny[sub_tiny["bucket16"] == b]["cycles"]
                group_rest = sub_tiny[sub_tiny["bucket16"] != b]["cycles"]
                t_b, _ = welch_t_test(group_b, group_rest)
                t_values.append(abs(t_b))

            plt.figure(figsize=(8, 4))
            plt.bar(buckets, t_values)
            plt.title(f"TinyAES: |Welch t| per bucket16 – mode {mode}")
            plt.xlabel("first_byte//16 bucket")
            plt.ylabel("|t-statistic| vs all other buckets")
            plt.grid(True, linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(f"tinyAES_tstat_bucket_mode{mode}.png", dpi=200)
            plt.close()

    print("\nall plots generated for each mode (TinyAES vs BearSSL)\n")

# ----------------------------------------------------------------------

if __name__ == "__main__":
    main()


# import pandas as pd
# import matplotlib.pyplot as plt
# import seaborn as sns
# import numpy as np
# from pathlib import Path

# # ----------------------------------------------------------------------
# # Data loading
# # ----------------------------------------------------------------------

# def load_all_data():
#     files = list(Path(".").glob("timing_*_mode*.csv"))
#     if not files:
#         raise FileNotFoundError("no timing csv files found, run the C code first")

#     dfs = []
#     for f in files:
#         parts = f.stem.split("_")
#         lib = parts[1]
#         mode = int(parts[2][-1])
#         df = pd.read_csv(f, comment="#")
#         df["lib"] = lib
#         df["mode"] = mode
#         dfs.append(df)

#     return pd.concat(dfs, ignore_index=True)

# # ----------------------------------------------------------------------
# # Basic stats
# # ----------------------------------------------------------------------

# def stats(name, series):
#     return {
#         "impl": name,
#         "mean": series.mean(),
#         "median": series.median(),
#         "std": series.std(),
#         "cv": series.std() / series.mean(),
#         "min": series.min(),
#         "max": series.max(),
#     }

# # ----------------------------------------------------------------------
# # Welch's t-test
# # ----------------------------------------------------------------------

# def welch_t_test(x, y):
#     x = np.asarray(x, dtype=float)
#     y = np.asarray(y, dtype=float)

#     n1, n2 = len(x), len(y)
#     if n1 < 2 or n2 < 2:
#         return np.nan, np.nan

#     m1, m2 = x.mean(), y.mean()
#     v1, v2 = x.var(ddof=1), y.var(ddof=1)

#     denom = np.sqrt(v1 / n1 + v2 / n2)
#     if denom == 0:
#         return np.nan, np.nan

#     t = (m1 - m2) / denom

#     num = (v1 / n1 + v2 / n2) ** 2
#     den = (v1**2) / (n1**2 * (n1 - 1)) + (v2**2) / (n2**2 * (n2 - 1))

#     dof = np.nan if den == 0 else num / den
#     return t, dof

# # ----------------------------------------------------------------------
# # One-way ANOVA
# # ----------------------------------------------------------------------

# def anova_one_way(groups):
#     groups = [np.asarray(g, dtype=float) for g in groups if len(g) >= 2]
#     k = len(groups)
#     if k < 2:
#         return np.nan, np.nan, np.nan

#     all_d = np.concatenate(groups)
#     N = len(all_d)
#     if N <= k:
#         return np.nan, np.nan, np.nan

#     grand = all_d.mean()

#     ss_between = sum(len(g) * (g.mean() - grand) ** 2 for g in groups)
#     ss_within = sum(((g - g.mean()) ** 2).sum() for g in groups)

#     dfb = k - 1
#     dfw = N - k
#     if dfw <= 0 or ss_within == 0:
#         return np.nan, dfb, dfw

#     F = (ss_between / dfb) / (ss_within / dfw)
#     return F, dfb, dfw

# # ----------------------------------------------------------------------
# # Main
# # ----------------------------------------------------------------------

# def main():
#     df = load_all_data()
#     print("Loaded timing data:")
#     print(df.groupby(["lib", "mode"]).size())

#     # filter extreme outliers
#     df["cycles_f"] = df.groupby(["lib", "mode"])["cycles"].transform(
#         lambda x: x.clip(x.quantile(0.001), x.quantile(0.999))
#     )

#     # Summary statistics
#     summary = []
#     for (lib, mode), g in df.groupby(["lib", "mode"]):
#         s = stats(f"{lib}_mode{mode}", g["cycles_f"])
#         s["lib"], s["mode"] = lib, mode
#         summary.append(s)
#     pd.DataFrame(summary).to_csv("summary_stats.csv", index=False)

#     # Welch tests per (lib,mode)
#     welch_rows = []
#     for (lib, mode), g in df.groupby(["lib", "mode"]):
#         cycles = g["cycles_f"]

#         low = cycles[g["hw_first"] <= 4]
#         high = cycles[g["hw_first"] >= 5]
#         t_hw, df_hw = welch_t_test(low, high)

#         even = cycles[g["first_byte"] % 2 == 0]
#         odd = cycles[g["first_byte"] % 2 == 1]
#         t_even, df_even = welch_t_test(even, odd)

#         low128 = cycles[g["first_byte"] <= 127]
#         high128 = cycles[g["first_byte"] >= 128]
#         t_128, df_128 = welch_t_test(low128, high128)

#         welch_rows.append({
#             "lib": lib,
#             "mode": mode,
#             "t_hw_low_vs_high": t_hw,
#             "dof_hw_low_vs_high": df_hw,
#             "t_even_vs_odd": t_even,
#             "dof_even_vs_odd": df_even,
#             "t_0_127_vs_128_255": t_128,
#             "dof_0_127_vs_128_255": df_128,
#         })

#     pd.DataFrame(welch_rows).to_csv("welch_tests_per_lib_mode.csv", index=False)

#     # ANOVA
#     anova_rows = []
#     for (lib, mode), g in df.groupby(["lib", "mode"]):
#         groups_hw = [g[g["hw_first"] == hw]["cycles_f"] for hw in sorted(g["hw_first"].unique())]
#         groups_hw = [x for x in groups_hw if len(x) >= 2]
#         Fhw, dbh, dwh = anova_one_way(groups_hw)

#         groups_fb = [g[g["first_byte"] == fb]["cycles_f"] for fb in sorted(g["first_byte"].unique())]
#         groups_fb = [x for x in groups_fb if len(x) >= 2]
#         Ffb, dbf, dwf = anova_one_way(groups_fb)

#         anova_rows.append({
#             "lib": lib,
#             "mode": mode,
#             "F_hw_first": Fhw,
#             "F_first_byte": Ffb,
#             "df_between_hw": dbh,
#             "df_within_hw": dwh,
#             "df_between_fb": dbf,
#             "df_within_fb": dwf,
#         })

#     pd.DataFrame(anova_rows).to_csv("anova_per_lib_mode.csv", index=False)

#     # ------------------------------------------------------------------
#     # PLOTTING — CLEAN VERSION WITH ONLY THE SELECTED PLOTS
#     # ------------------------------------------------------------------

#     for mode in sorted(df["mode"].unique()):
#         sub = df[df["mode"] == mode]
#         print(f"Generating plots for mode {mode}...")

#         # 1. KDE distribution
#         plt.figure(figsize=(10, 5))
#         sns.kdeplot(data=sub, x="cycles_f", hue="lib", fill=True, alpha=0.4)
#         plt.title(f"KDE distribution (mode {mode})")
#         plt.tight_layout()
#         plt.savefig(f"kde_mode{mode}.png")
#         plt.close()

#         # 2. Boxplot
#         plt.figure(figsize=(5, 5))
#         sns.boxplot(data=sub, x="lib", y="cycles_f", showfliers=False)
#         plt.title(f"Boxplot (mode {mode})")
#         plt.tight_layout()
#         plt.savefig(f"boxplot_mode{mode}.png")
#         plt.close()

#         # 3. Mean cycles vs first byte
#         plt.figure(figsize=(10, 5))
#         for lib in sub["lib"].unique():
#             m = sub[sub["lib"] == lib].groupby("first_byte")["cycles"].mean()
#             plt.plot(m.index, m.values, marker=".", label=lib)
#         plt.title(f"Mean cycles vs first byte (mode {mode})")
#         plt.legend()
#         plt.tight_layout()
#         plt.savefig(f"mean_vs_firstbyte_mode{mode}.png")
#         plt.close()

#         # 4. MIN cycles vs first byte
#         plt.figure(figsize=(10, 5))
#         for lib in sub["lib"].unique():
#             mn = sub[sub["lib"] == lib].groupby("first_byte")["cycles"].min()
#             plt.plot(mn.index, mn.values, marker=".", label=lib)
#         plt.title(f"MIN cycles vs first byte (mode {mode})")
#         plt.legend()
#         plt.tight_layout()
#         plt.savefig(f"min_vs_firstbyte_mode{mode}.png")
#         plt.close()

#         # 5. Bucket16 mean/min cycles
#         plt.figure(figsize=(9, 5))
#         for lib in sub["lib"].unique():
#             sl = sub[sub["lib"] == lib].copy()
#             sl["bucket16"] = sl["first_byte"] // 16
#             mean_b = sl.groupby("bucket16")["cycles"].mean()
#             min_b = sl.groupby("bucket16")["cycles"].min()
#             plt.plot(mean_b.index, mean_b.values, marker="o", label=f"{lib} mean")
#             plt.plot(min_b.index, min_b.values, marker="x", linestyle="--", label=f"{lib} min")
#         plt.title(f"Bucket16 mean/min cycles (mode {mode})")
#         plt.legend()
#         plt.tight_layout()
#         plt.savefig(f"bucket16_vs_firstbyte_mode{mode}.png")
#         plt.close()

#         # 6. Welch HW groups (low HW vs high HW)
#         plt.figure(figsize=(8, 5))
#         for lib in sub["lib"].unique():
#             sl = sub[sub["lib"] == lib]
#             low = sl[sl["hw_first"] <= 4]["cycles_f"]
#             high = sl[sl["hw_first"] >= 5]["cycles_f"]
#             if len(low) > 1:
#                 sns.kdeplot(low, fill=True, alpha=0.3, label=f"{lib} HW<=4")
#             if len(high) > 1:
#                 sns.kdeplot(high, fill=True, alpha=0.3, label=f"{lib} HW>=5")
#         plt.title(f"Welch HW groups (mode {mode})")
#         plt.legend()
#         plt.tight_layout()
#         plt.savefig(f"welch_hw_groups_mode{mode}.png")
#         plt.close()

#         # 7. TinyAES heatmap (bucket16 × timing band)
#         if "TinyAES" in sub["lib"].unique():
#             tiny = sub[sub["lib"] == "TinyAES"].copy()
#             tiny["bucket16"] = tiny["first_byte"] // 16
#             try:
#                 tiny["band"] = pd.qcut(tiny["cycles"], 5, labels=False)
#             except ValueError:
#                 pass
#             else:
#                 heat = tiny.groupby(["bucket16", "band"]).size().unstack(fill_value=0)
#                 plt.figure(figsize=(7, 5))
#                 sns.heatmap(heat, cmap="viridis")
#                 plt.title(f"TinyAES heatmap (mode {mode})")
#                 plt.tight_layout()
#                 plt.savefig(f"tinyAES_heatmap_bucket_band_mode{mode}.png")
#                 plt.close()

#         # 8. TinyAES t-statistic per bucket16
#         if "TinyAES" in sub["lib"].unique():
#             tiny = sub[sub["lib"] == "TinyAES"].copy()
#             tiny["bucket16"] = tiny["first_byte"] // 16
#             t_values = []
#             buckets = sorted(tiny["bucket16"].unique())
#             for b in buckets:
#                 group = tiny[tiny["bucket16"] == b]["cycles"]
#                 rest = tiny[tiny["bucket16"] != b]["cycles"]
#                 t, _ = welch_t_test(group, rest)
#                 t_values.append(abs(t))
#             plt.figure(figsize=(8, 4))
#             plt.bar(buckets, t_values)
#             plt.title(f"TinyAES |t| per bucket16 (mode {mode})")
#             plt.tight_layout()
#             plt.savefig(f"tinyAES_tstat_bucket_mode{mode}.png")
#             plt.close()

#     print("\nAll plots generated.\n")

# # ----------------------------------------------------------------------

# if __name__ == "__main__":
#     main()
