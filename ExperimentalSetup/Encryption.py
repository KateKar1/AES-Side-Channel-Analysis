# # Collect timing data and visualize results

# import subprocess
# import pandas as pd
# import matplotlib.pyplot as plt

# # --- Step 1: Run timing executables and save results ---
# print("Running timing tests...\n")
# subprocess.run(["./timing_tiny"], stdout=open("tiny_data.csv", "w"))
# subprocess.run(["./timing_bear"], stdout=open("bear_data.csv", "w"))

# # --- Step 2: Load CSV files ---
# tiny = pd.read_csv("tiny_data.csv")
# bear = pd.read_csv("bear_data.csv")

# # --- Histogram with auto zoom ---
# plt.figure(figsize=(8,5))
# plt.hist(tiny["cycles"], bins=60, alpha=0.6, label="Tiny-AES-C", color="steelblue", edgecolor="black")
# plt.hist(bear["cycles"], bins=60, alpha=0.6, label="BearSSL (CT64)", color="orange", edgecolor="black")
# plt.xlabel("CPU cycles per encryption")
# plt.ylabel("Frequency")
# plt.title("Timing Distribution: Tiny-AES-C vs BearSSL")
# plt.legend()
# plt.grid(True, linestyle="--", alpha=0.6)

# # Limit x-axis to 1.2× max data value (auto zoom)
# xmax = max(tiny["cycles"].max(), bear["cycles"].max()) * 1.2
# plt.xlim(0, xmax)

# plt.tight_layout()
# plt.savefig("hist_comparison_pretty.png", dpi=200)
# plt.show()

# # --- Boxplot ---
# plt.figure(figsize=(6,5))
# plt.boxplot(
#     [tiny["cycles"], bear["cycles"]],
#     tick_labels=["Tiny-AES-C", "BearSSL"],
#     patch_artist=True,
#     boxprops=dict(facecolor="lightblue"),
#     medianprops=dict(color="red", linewidth=2)
# )
# plt.ylabel("CPU cycles")
# plt.title("AES Timing Comparison")
# plt.grid(True, linestyle="--", alpha=0.6)
# plt.tight_layout()
# plt.savefig("boxplot_comparison_pretty.png", dpi=200)
# plt.show()


# Encryption.py
# Run AES timing harness, collect data, and visualize statistics.

import subprocess
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns


# -------------------------------------------------
# 1. Run timing executables and collect CSV data
# -------------------------------------------------
def run_timing_executables():
    print("Running timing tests...\n")

    # Tiny-AES-C
    with open("tiny_data.csv", "w") as f_tiny:
        subprocess.run(["./timing_tiny"], stdout=f_tiny, check=True)

    # BearSSL
    with open("bear_data.csv", "w") as f_bear:
        subprocess.run(["./timing_bear"], stdout=f_bear, check=True)


def stats(name, series):
    """Return basic statistics for a pandas Series of cycle counts."""
    return {
        "impl": name,
        "mean": series.mean(),
        "median": series.median(),
        "std": series.std(),
        "cv": series.std() / series.mean(),  # coefficient of variation
        "min": series.min(),
        "max": series.max(),
    }


def main():
    # 1. Run C benchmarks
    run_timing_executables()

    # 2. Load CSVs (columns: run_id, first_byte, hw_first, hw_plain, cycles)
    tiny = pd.read_csv("tiny_data.csv")
    bear = pd.read_csv("bear_data.csv")

    # 3. Filter extreme noise (keep 0.1%–99.9% range for cycles)
    tiny_low = tiny["cycles"].quantile(0.001)
    tiny_high = tiny["cycles"].quantile(0.999)
    bear_low = bear["cycles"].quantile(0.001)
    bear_high = bear["cycles"].quantile(0.999)

    tiny_f = tiny["cycles"].clip(tiny_low, tiny_high)
    bear_f = bear["cycles"].clip(bear_low, bear_high)

    # -------------------------------------------------
    # Global statistics (filtered) + export as CSV
    # -------------------------------------------------
    tiny_stats = stats("Tiny-AES-C", tiny_f)
    bear_stats = stats("BearSSL", bear_f)

    print("\n=== GLOBAL SUMMARY STATISTICS (filtered) ===")
    for s in (tiny_stats, bear_stats):
        print(f"\n{s['impl']}:")
        print(f"  Mean:   {s['mean']:.2f}")
        print(f"  Median: {s['median']:.2f}")
        print(f"  Stddev: {s['std']:.2f}")
        print(f"  CV:     {s['cv']:.4f} (std/mean)")
        print(f"  Min:    {s['min']:.2f}")
        print(f"  Max:    {s['max']:.2f}")

    speed_ratio = tiny_stats["mean"] / bear_stats["mean"]
    print(f"\nSpeed ratio Tiny-AES-C / BearSSL (means): {speed_ratio:.2f}x")

    summary_df = pd.DataFrame([tiny_stats, bear_stats])
    summary_df.to_csv("summary_stats.csv", index=False)
    print("\nSummary stats saved to summary_stats.csv\n")

    # -------------------------------------------------
    # 4. Correlation: timing vs first-byte value
    # -------------------------------------------------
    tiny_by_byte = tiny.groupby("first_byte")["cycles"].mean()
    bear_by_byte = bear.groupby("first_byte")["cycles"].mean()

    print("=== Example: first-byte 0x00 vs 0xFF (mean cycles) ===")
    for val in (0, 255):
        print(
            f"Byte {val:3d}: "
            f"Tiny mean = {tiny_by_byte.get(val, float('nan')):.2f}, "
            f"Bear mean = {bear_by_byte.get(val, float('nan')):.2f}"
        )

    plt.figure(figsize=(10, 5))
    plt.plot(
        tiny_by_byte.index,
        tiny_by_byte.values,
        label="Tiny-AES-C",
        marker=".",
        linestyle="-",
    )
    plt.plot(
        bear_by_byte.index,
        bear_by_byte.values,
        label="BearSSL",
        marker=".",
        linestyle="-",
    )
    plt.xlabel("First plaintext byte value (0–255)")
    plt.ylabel("Mean CPU cycles (avg over K encryptions)")
    plt.title("Mean encryption time vs. first plaintext byte")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig("mean_vs_firstbyte.png", dpi=200)
    plt.show()

    # -------------------------------------------------
    # 5. Correlation: timing vs Hamming weight of first byte
    # -------------------------------------------------
    tiny_by_hw_first = tiny.groupby("hw_first")["cycles"].mean()
    bear_by_hw_first = bear.groupby("hw_first")["cycles"].mean()

    plt.figure(figsize=(8, 5))
    plt.plot(
        tiny_by_hw_first.index,
        tiny_by_hw_first.values,
        label="Tiny-AES-C",
        marker="o",
    )
    plt.plot(
        bear_by_hw_first.index,
        bear_by_hw_first.values,
        label="BearSSL",
        marker="o",
    )
    plt.xlabel("Hamming weight of first byte (0–8)")
    plt.ylabel("Mean CPU cycles")
    plt.title("Mean time vs. Hamming weight of first plaintext byte")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig("mean_vs_hw_first.png", dpi=200)
    plt.show()

    # -------------------------------------------------
    # 6. Correlation: timing vs Hamming weight of full plaintext
    # -------------------------------------------------
    tiny_by_hw_plain = tiny.groupby("hw_plain")["cycles"].mean()
    bear_by_hw_plain = bear.groupby("hw_plain")["cycles"].mean()

    plt.figure(figsize=(8, 5))
    plt.plot(
        tiny_by_hw_plain.index,
        tiny_by_hw_plain.values,
        label="Tiny-AES-C",
        marker=".",
    )
    plt.plot(
        bear_by_hw_plain.index,
        bear_by_hw_plain.values,
        label="BearSSL",
        marker=".",
    )
    plt.xlabel("Hamming weight of plaintext (0–128)")
    plt.ylabel("Mean CPU cycles")
    plt.title("Mean time vs. Hamming weight of 16-byte plaintext")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig("mean_vs_hw_plain.png", dpi=200)
    plt.show()

    # -------------------------------------------------
    # 7. KDE distribution plot (filtered)
    # -------------------------------------------------
    plt.figure(figsize=(10, 5))
    sns.kdeplot(tiny_f, label="Tiny-AES-C", fill=True, alpha=0.4)
    sns.kdeplot(bear_f, label="BearSSL", fill=True, alpha=0.4)
    plt.xlabel("CPU cycles (avg over K encryptions)")
    plt.ylabel("Density")
    plt.title("AES Timing – KDE Distribution (filtered)")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig("kde_filtered.png", dpi=200)
    plt.show()

    # -------------------------------------------------
    # 8. Boxplot (filtered)
    # -------------------------------------------------
    plt.figure(figsize=(6, 5))
    plt.boxplot(
        [tiny_f, bear_f],
        labels=["Tiny-AES-C", "BearSSL"],
        patch_artist=True,
        boxprops=dict(facecolor="lightblue"),
        medianprops=dict(color="red", linewidth=2),
    )
    plt.ylabel("CPU cycles (avg over K encryptions, filtered)")
    plt.title("AES Timing – Boxplot (filtered, outliers removed)")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig("boxplot_filtered.png", dpi=200)
    plt.show()

    # -------------------------------------------------
    # 9. Histogram (filtered)
    # -------------------------------------------------
    plt.figure(figsize=(10, 5))
    plt.hist(tiny_f, bins=40, alpha=0.6, label="Tiny-AES-C", edgecolor="black")
    plt.hist(bear_f, bins=40, alpha=0.6, label="BearSSL", edgecolor="black")
    plt.xlabel("CPU cycles (avg over K encryptions)")
    plt.ylabel("Frequency")
    plt.title("Zoomed Timing Distribution (filtered data)")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig("hist_filtered.png", dpi=200)
    plt.show()


if __name__ == "__main__":
    main()
