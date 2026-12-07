
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Load simulated IoT dataset
df = pd.read_csv(BASE_DIR / "dataset" / "simulated_iot_data.csv")

# Calculate container-wise averages
container_avg = df.groupby("container_id")[
    ["temperature", "humidity", "vibration"]
].mean()

# Chart 1: Average Temperature
plt.figure(figsize=(8, 5))
container_avg["temperature"].plot(kind="bar")
plt.title("Container-wise Average Temperature")
plt.xlabel("Container ID")
plt.ylabel("Temperature (°C)")
plt.xticks(rotation=0)
plt.tight_layout()
plt.savefig(BASE_DIR / "analysis" / "container_avg_temperature.png", dpi=300)
plt.close()

# Chart 2: Average Humidity
plt.figure(figsize=(8, 5))
container_avg["humidity"].plot(kind="bar")
plt.title("Container-wise Average Humidity")
plt.xlabel("Container ID")
plt.ylabel("Humidity (%)")
plt.xticks(rotation=0)
plt.tight_layout()
plt.savefig(BASE_DIR / "analysis" / "container_avg_humidity.png", dpi=300)
plt.close()

# Chart 3: Average Vibration
plt.figure(figsize=(8, 5))
container_avg["vibration"].plot(kind="bar")
plt.title("Container-wise Average Vibration")
plt.xlabel("Container ID")
plt.ylabel("Vibration")
plt.xticks(rotation=0)
plt.tight_layout()
plt.savefig(BASE_DIR / "analysis" / "container_avg_vibration.png", dpi=300)
plt.close()

print("All 3 visualizations generated successfully!")
print("\nContainer-wise averages:")
print(container_avg.round(2))
