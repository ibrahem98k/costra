const trendCanvas = document.getElementById("financial-trend");
const trendSource = document.getElementById("financial-trend-data");
if (trendCanvas && trendSource && window.Chart) {
  const data = JSON.parse(trendSource.textContent);
  const kind = data.kind || "line";
  const unitLabel = data.unitLabel;
  const colors = ["#60a5fa", "#f59e0b", "#a78bfa", "#34d399"];
  const axisAmount = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
  const exactAmount = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
  data.datasets.forEach((series, index) => {
    series.borderColor = colors[index];
    series.backgroundColor = colors[index];
    series.borderWidth = 2;
    series.pointRadius = 2;
    series.data = series.data.map(Number);
  });
  new Chart(trendCanvas, {
    type: kind,
    data,
    options: {
      animation: false,
      maintainAspectRatio: false,
      interaction: { intersect: false, mode: "index" },
      plugins: {
        legend: { labels: { color: "#f1f5f9", usePointStyle: true } },
        tooltip: { callbacks: { label: ({ dataset, parsed }) => `${dataset.label}: ${exactAmount.format(parsed.y)} IQD` } },
      },
      scales: {
        x: {
          title: { text: unitLabel, display: Boolean(unitLabel), color: "#94a3b8" },
          grid: { color: "#1e293b" }, ticks: { color: "#94a3b8", maxRotation: 0, maxTicksLimit: 8 },
        },
        y: {
          title: { text: "IQD", display: true, color: "#94a3b8" },
          grid: { color: "#334155" }, ticks: { color: "#94a3b8", callback: (value) => axisAmount.format(value) },
          beginAtZero: true,
        },
      },
    },
  });
}
