# import subprocess
# import pandas as pd
# import matplotlib.pyplot as plt
# import seaborn as sns


# # -------------------------------------------------
# # 1. Run timing executables and collect CSV data
# # -------------------------------------------------
# def run_timing_executables():
#     print("Running timing tests...\n")

#     # Tiny-AES-C
#     with open("tiny_data.csv", "w") as f_tiny:
#         subprocess.run(["./timing_tiny"], stdout=f_tiny, check=True)

#     # BearSSL
#     with open("bear_data.csv", "w") as f_bear:
#         subprocess.run(["./timing_bear"], stdout=f_bear, check=True)


# def stats(name, series):
#     """Return basic statistics for a pandas Series of cycle counts."""
#     return {
#         "impl": name,
#         "mean": series.mean(),
#         "median": series.median(),
#         "std": series.std(),
#         "cv": series.std() / series.mean(),  # coefficient of variation
#         "min": series.min(),
#         "max": series.max(),
#     }


# def main():
#     # 1. Run C benchmarks
#     run_timing_executables()

#     # 2. Load CSVs (columns: run_id, first_byte, hw_first, hw_plain, cycles)
#     tiny = pd.read_csv("tiny_data.csv")
#     bear = pd.read_csv("bear_data.csv")

#     # 3. Filter extreme noise (keep 0.1%–99.9% range for cycles)
#     tiny_low = tiny["cycles"].quantile(0.001)
#     tiny_high = tiny["cycles"].quantile(0.999)
#     bear_low = bear["cycles"].quantile(0.001)
#     bear_high = bear["cycles"].quantile(0.999)

#     tiny_f = tiny["cycles"].clip(tiny_low, tiny_high)
#     bear_f = bear["cycles"].clip(bear_low, bear_high)

#     # -------------------------------------------------
#     # Global statistics (filtered) + export as CSV
#     # -------------------------------------------------
#     tiny_stats = stats("Tiny-AES-C", tiny_f)
#     bear_stats = stats("BearSSL", bear_f)

#     print("\n=== GLOBAL SUMMARY STATISTICS (filtered) ===")
#     for s in (tiny_stats, bear_stats):
#         print(f"\n{s['impl']}:")
#         print(f"  Mean:   {s['mean']:.2f}")
#         print(f"  Median: {s['median']:.2f}")
#         print(f"  Stddev: {s['std']:.2f}")
#         print(f"  CV:     {s['cv']:.4f} (std/mean)")
#         print(f"  Min:    {s['min']:.2f}")
#         print(f"  Max:    {s['max']:.2f}")

#     speed_ratio = tiny_stats["mean"] / bear_stats["mean"]
#     print(f"\nSpeed ratio Tiny-AES-C / BearSSL (means): {speed_ratio:.2f}x")

#     summary_df = pd.DataFrame([tiny_stats, bear_stats])
#     summary_df.to_csv("summary_stats.csv", index=False)
#     print("\nSummary stats saved to summary_stats.csv\n")

#     # -------------------------------------------------
#     # 4. Correlation: timing vs first-byte value
#     # -------------------------------------------------
#     tiny_by_byte = tiny.groupby("first_byte")["cycles"].mean()
#     bear_by_byte = bear.groupby("first_byte")["cycles"].mean()

#     print("=== Example: first-byte 0x00 vs 0xFF (mean cycles) ===")
#     for val in (0, 255):
#         print(
#             f"Byte {val:3d}: "
#             f"Tiny mean = {tiny_by_byte.get(val, float('nan')):.2f}, "
#             f"Bear mean = {bear_by_byte.get(val, float('nan')):.2f}"
#         )

#     plt.figure(figsize=(10, 5))
#     plt.plot(
#         tiny_by_byte.index,
#         tiny_by_byte.values,
#         label="Tiny-AES-C",
#         marker=".",
#         linestyle="-",
#     )
#     plt.plot(
#         bear_by_byte.index,
#         bear_by_byte.values,
#         label="BearSSL",
#         marker=".",
#         linestyle="-",
#     )
#     plt.xlabel("First plaintext byte value (0–255)")
#     plt.ylabel("Mean CPU cycles (avg over K encryptions)")
#     plt.title("Mean encryption time vs. first plaintext byte")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.legend()
#     plt.tight_layout()
#     plt.savefig("mean_vs_firstbyte.png", dpi=200)
#     plt.show()

#     # -------------------------------------------------
#     # 5. Correlation: timing vs Hamming weight of first byte
#     # -------------------------------------------------
#     tiny_by_hw_first = tiny.groupby("hw_first")["cycles"].mean()
#     bear_by_hw_first = bear.groupby("hw_first")["cycles"].mean()

#     plt.figure(figsize=(8, 5))
#     plt.plot(
#         tiny_by_hw_first.index,
#         tiny_by_hw_first.values,
#         label="Tiny-AES-C",
#         marker="o",
#     )
#     plt.plot(
#         bear_by_hw_first.index,
#         bear_by_hw_first.values,
#         label="BearSSL",
#         marker="o",
#     )
#     plt.xlabel("Hamming weight of first byte (0–8)")
#     plt.ylabel("Mean CPU cycles")
#     plt.title("Mean time vs. Hamming weight of first plaintext byte")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.legend()
#     plt.tight_layout()
#     plt.savefig("mean_vs_hw_first.png", dpi=200)
#     plt.show()

#     # -------------------------------------------------
#     # 6. Correlation: timing vs Hamming weight of full plaintext
#     # -------------------------------------------------
#     tiny_by_hw_plain = tiny.groupby("hw_plain")["cycles"].mean()
#     bear_by_hw_plain = bear.groupby("hw_plain")["cycles"].mean()

#     plt.figure(figsize=(8, 5))
#     plt.plot(
#         tiny_by_hw_plain.index,
#         tiny_by_hw_plain.values,
#         label="Tiny-AES-C",
#         marker=".",
#     )
#     plt.plot(
#         bear_by_hw_plain.index,
#         bear_by_hw_plain.values,
#         label="BearSSL",
#         marker=".",
#     )
#     plt.xlabel("Hamming weight of plaintext (0–128)")
#     plt.ylabel("Mean CPU cycles")
#     plt.title("Mean time vs. Hamming weight of 16-byte plaintext")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.legend()
#     plt.tight_layout()
#     plt.savefig("mean_vs_hw_plain.png", dpi=200)
#     plt.show()

#     # -------------------------------------------------
#     # 7. KDE distribution plot (filtered)
#     # -------------------------------------------------
#     plt.figure(figsize=(10, 5))
#     sns.kdeplot(tiny_f, label="Tiny-AES-C", fill=True, alpha=0.4)
#     sns.kdeplot(bear_f, label="BearSSL", fill=True, alpha=0.4)
#     plt.xlabel("CPU cycles (avg over K encryptions)")
#     plt.ylabel("Density")
#     plt.title("AES Timing – KDE Distribution (filtered)")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.legend()
#     plt.tight_layout()
#     plt.savefig("kde_filtered.png", dpi=200)
#     plt.show()

#     # -------------------------------------------------
#     # 8. Boxplot (filtered)
#     # -------------------------------------------------
#     plt.figure(figsize=(6, 5))
#     plt.boxplot(
#         [tiny_f, bear_f],
#         labels=["Tiny-AES-C", "BearSSL"],
#         patch_artist=True,
#         boxprops=dict(facecolor="lightblue"),
#         medianprops=dict(color="red", linewidth=2),
#     )
#     plt.ylabel("CPU cycles (avg over K encryptions, filtered)")
#     plt.title("AES Timing – Boxplot (filtered, outliers removed)")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.tight_layout()
#     plt.savefig("boxplot_filtered.png", dpi=200)
#     plt.show()

#     # -------------------------------------------------
#     # 9. Histogram (filtered)
#     # -------------------------------------------------
#     plt.figure(figsize=(10, 5))
#     plt.hist(tiny_f, bins=40, alpha=0.6, label="Tiny-AES-C", edgecolor="black")
#     plt.hist(bear_f, bins=40, alpha=0.6, label="BearSSL", edgecolor="black")
#     plt.xlabel("CPU cycles (avg over K encryptions)")
#     plt.ylabel("Frequency")
#     plt.title("Zoomed Timing Distribution (filtered data)")
#     plt.grid(True, linestyle="--", alpha=0.5)
#     plt.legend()
#     plt.tight_layout()
#     plt.savefig("hist_filtered.png", dpi=200)
#     plt.show()


# if __name__ == "__main__":
#     main()

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path


# -------------------------------------------------
# 1. Load all timing CSVs automatically
# -------------------------------------------------
def load_all_data():
    files = list(Path(".").glob("timing_*_mode*.csv"))
    if not files:
        raise FileNotFoundError("No timing_*.csv files found! Run the C harness first.")

    dfs = []
    for f in files:
        parts = f.stem.split("_")
        lib = parts[1]          # TinyAES or BearSSL
        mode = int(parts[2][-1])  # mode0 → 0
        df = pd.read_csv(f, comment="#")
        df["lib"] = lib
        df["mode"] = mode
        dfs.append(df)
    return pd.concat(dfs, ignore_index=True)


def stats(name, series):
    return {
        "impl": name,
        "mean": series.mean(),
        "median": series.median(),
        "std": series.std(),
        "cv": series.std() / series.mean(),
        "min": series.min(),
        "max": series.max(),
    }


# -------------------------------------------------
# 2. Main analysis
# -------------------------------------------------
def main():
    df = load_all_data()
    print("Loaded timing data:")
    print(df.groupby(["lib", "mode"]).size())

    # Filter extreme noise (0.1–99.9%)
    df["cycles_f"] = df.groupby(["lib", "mode"])["cycles"].transform(
        lambda x: x.clip(x.quantile(0.001), x.quantile(0.999))
    )

    # Summary stats per library and mode
    summary = []
    for (lib, mode), g in df.groupby(["lib", "mode"]):
        s = stats(f"{lib}_mode{mode}", g["cycles_f"])
        s["lib"], s["mode"] = lib, mode
        summary.append(s)
    pd.DataFrame(summary).to_csv("summary_stats.csv", index=False)

    print("\nSummary stats per library and mode saved to summary_stats.csv\n")

    # -------------------------------------------------
    # Generate plots per mode (Tiny vs BearSSL)
    # -------------------------------------------------
    for mode in sorted(df["mode"].unique()):
        sub = df[df["mode"] == mode]
        print(f"Generating plots for mode {mode}...")

        # ---------- 1. KDE distribution ----------
        plt.figure(figsize=(10, 5))
        sns.kdeplot(
            data=sub, x="cycles_f", hue="lib", fill=True, alpha=0.4, linewidth=1.2
        )
        plt.title(f"KDE Distribution (Mode {mode})")
        plt.xlabel("CPU cycles (avg over K encryptions)")
        plt.ylabel("Density")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"kde_mode{mode}.png", dpi=200)
        plt.close()

        # ---------- 2. Boxplot ----------
        plt.figure(figsize=(6, 5))
        sns.boxplot(
            data=sub,
            x="lib",
            y="cycles_f",
            showfliers=False,
            palette="Set2",
        )
        plt.title(f"Boxplot Comparison (Mode {mode})")
        plt.ylabel("CPU cycles (filtered)")
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"boxplot_mode{mode}.png", dpi=200)
        plt.close()

        # ---------- 3. Mean cycles vs first byte ----------
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
            mean_by_byte = sub[sub["lib"] == lib].groupby("first_byte")["cycles_f"].mean()
            plt.plot(
                mean_by_byte.index, mean_by_byte.values, marker=".", label=lib
            )
        plt.title(f"Mean Cycles vs First Plaintext Byte (Mode {mode})")
        plt.xlabel("First byte value (0–255)")
        plt.ylabel("Mean CPU cycles")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_firstbyte_mode{mode}.png", dpi=200)
        plt.close()

        # ---------- 4. Mean cycles vs Hamming weight (first byte) ----------
        plt.figure(figsize=(8, 5))
        for lib in sub["lib"].unique():
            mean_by_hw = sub[sub["lib"] == lib].groupby("hw_first")["cycles_f"].mean()
            plt.plot(mean_by_hw.index, mean_by_hw.values, marker="o", label=lib)
        plt.title(f"Mean Cycles vs Hamming Weight (First Byte) – Mode {mode}")
        plt.xlabel("Hamming weight of first byte (0–8)")
        plt.ylabel("Mean CPU cycles")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_hw_first_mode{mode}.png", dpi=200)
        plt.close()

        # ---------- 5. Mean cycles vs Hamming weight (full plaintext) ----------
        plt.figure(figsize=(8, 5))
        for lib in sub["lib"].unique():
            mean_by_hw_plain = sub[sub["lib"] == lib].groupby("hw_plain")["cycles_f"].mean()
            plt.plot(mean_by_hw_plain.index, mean_by_hw_plain.values, marker=".", label=lib)
        plt.title(f"Mean Cycles vs HW(Plaintext) – Mode {mode}")
        plt.xlabel("Hamming weight of plaintext (0–128)")
        plt.ylabel("Mean CPU cycles")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"mean_vs_hw_plain_mode{mode}.png", dpi=200)
        plt.close()

        # ---------- 6. Histogram ----------
        plt.figure(figsize=(10, 5))
        for lib in sub["lib"].unique():
            sns.histplot(
                sub[sub["lib"] == lib]["cycles_f"],
                bins=40,
                alpha=0.6,
                label=lib,
                edgecolor="black",
            )
        plt.title(f"Histogram of AES Timings (Mode {mode})")
        plt.xlabel("CPU cycles (avg over K encryptions)")
        plt.ylabel("Frequency")
        plt.legend()
        plt.grid(True, linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(f"hist_mode{mode}.png", dpi=200)
        plt.close()

    print("\n✅ All mode-specific plots generated (TinyAES vs BearSSL side-by-side)\n")


if __name__ == "__main__":
    main()
