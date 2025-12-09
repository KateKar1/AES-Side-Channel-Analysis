# Collect timing data and visualize results

import subprocess
import pandas as pd
import matplotlib.pyplot as plt

# --- Step 1: Run timing executables and save results ---
print("Running timing tests...\n")
subprocess.run(["./timing_tiny"], stdout=open("tiny_data.csv", "w"))
subprocess.run(["./timing_bear"], stdout=open("bear_data.csv", "w"))

# --- Step 2: Load CSV files ---
tiny = pd.read_csv("tiny_data.csv")
bear = pd.read_csv("bear_data.csv")

# --- Histogram with auto zoom ---
plt.figure(figsize=(8,5))
plt.hist(tiny["cycles"], bins=60, alpha=0.6, label="Tiny-AES-C", color="steelblue", edgecolor="black")
plt.hist(bear["cycles"], bins=60, alpha=0.6, label="BearSSL (CT64)", color="orange", edgecolor="black")
plt.xlabel("CPU cycles per encryption")
plt.ylabel("Frequency")
plt.title("Timing Distribution: Tiny-AES-C vs BearSSL")
plt.legend()
plt.grid(True, linestyle="--", alpha=0.6)

# Limit x-axis to 1.2× max data value (auto zoom)
xmax = max(tiny["cycles"].max(), bear["cycles"].max()) * 1.2
plt.xlim(0, xmax)

plt.tight_layout()
plt.savefig("hist_comparison_pretty.png", dpi=200)
plt.show()

# --- Boxplot ---
plt.figure(figsize=(6,5))
plt.boxplot(
    [tiny["cycles"], bear["cycles"]],
    tick_labels=["Tiny-AES-C", "BearSSL"],
    patch_artist=True,
    boxprops=dict(facecolor="lightblue"),
    medianprops=dict(color="red", linewidth=2)
)
plt.ylabel("CPU cycles")
plt.title("AES Timing Comparison")
plt.grid(True, linestyle="--", alpha=0.6)
plt.tight_layout()
plt.savefig("boxplot_comparison_pretty.png", dpi=200)
plt.show()