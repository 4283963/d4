import os
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Iceberg Order & Slippage Analysis Dashboard</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0f172a;
            color: #e2e8f0;
            padding: 20px;
        }

        .header {
            text-align: center;
            margin-bottom: 30px;
        }

        .header h1 {
            font-size: 2rem;
            color: #60a5fa;
            margin-bottom: 5px;
        }

        .header p {
            color: #94a3b8;
        }

        .symbol-selector {
            text-align: center;
            margin-bottom: 20px;
        }

        .symbol-selector select {
            padding: 10px 20px;
            font-size: 1rem;
            background: #1e293b;
            color: #e2e8f0;
            border: 1px solid #334155;
            border-radius: 8px;
            cursor: pointer;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 20px;
        }

        .card {
            background: #1e293b;
            border-radius: 12px;
            padding: 20px;
            border: 1px solid #334155;
        }

        .card h3 {
            color: #60a5fa;
            margin-bottom: 15px;
            font-size: 1.1rem;
        }

        .metric-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 15px;
        }

        .metric {
            background: #0f172a;
            padding: 15px;
            border-radius: 8px;
            text-align: center;
        }

        .metric-label {
            font-size: 0.8rem;
            color: #94a3b8;
            margin-bottom: 5px;
        }

        .metric-value {
            font-size: 1.4rem;
            font-weight: bold;
        }

        .metric-value.positive {
            color: #4ade80;
        }

        .metric-value.negative {
            color: #f87171;
        }

        .metric-value.neutral {
            color: #60a5fa;
        }

        .chart-container {
            height: 250px;
            position: relative;
        }

        .iceberg-list {
            max-height: 300px;
            overflow-y: auto;
        }

        .iceberg-item {
            background: #0f172a;
            padding: 12px;
            border-radius: 8px;
            margin-bottom: 10px;
            border-left: 3px solid #a855f7;
        }

        .iceberg-item .id {
            font-family: monospace;
            font-size: 0.8rem;
            color: #94a3b8;
            margin-bottom: 8px;
        }

        .iceberg-item .stats {
            display: flex;
            justify-content: space-between;
            font-size: 0.85rem;
        }

        .status {
            display: inline-block;
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 500;
        }

        .status.active {
            background: #065f46;
            color: #6ee7b7;
        }

        .status.warning {
            background: #7c2d12;
            color: #fdba74;
        }

        .refresh-btn {
            background: #3b82f6;
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 0.9rem;
            margin-left: 10px;
        }

        .refresh-btn:hover {
            background: #2563eb;
        }

        .auto-refresh {
            display: inline-flex;
            align-items: center;
            margin-left: 20px;
            color: #94a3b8;
            font-size: 0.9rem;
        }

        .auto-refresh input {
            margin-right: 5px;
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>❄️ Iceberg Order & Slippage Analysis Dashboard</h1>
        <p>Real-time market microstructure monitoring</p>
    </div>

    <div class="symbol-selector">
        <select id="symbolSelect" onchange="loadData()">
            <option value="BTC_USDT">BTC_USDT</option>
            <option value="ETH_USDT">ETH_USDT</option>
            <option value="SOL_USDT">SOL_USDT</option>
        </select>
        <button class="refresh-btn" onclick="loadData()">🔄 Refresh</button>
        <label class="auto-refresh">
            <input type="checkbox" id="autoRefresh" checked> Auto-refresh (2s)
        </label>
    </div>

    <div class="grid">
        <div class="card">
            <h3>📊 Price & Volume</h3>
            <div class="chart-container">
                <canvas id="priceChart"></canvas>
            </div>
        </div>

        <div class="card">
            <h3>📈 Slippage Analysis</h3>
            <div class="chart-container">
                <canvas id="slippageChart"></canvas>
            </div>
        </div>
    </div>

    <div class="grid">
        <div class="card">
            <h3>💹 Market Metrics</h3>
            <div class="metric-grid">
                <div class="metric">
                    <div class="metric-label">Latest Price</div>
                    <div class="metric-value neutral" id="latestPrice">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Mid Price</div>
                    <div class="metric-value neutral" id="midPrice">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Avg Slippage (bps)</div>
                    <div class="metric-value" id="avgSlippage">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Total Slippage (bps)</div>
                    <div class="metric-value" id="totalSlippage">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">OFI</div>
                    <div class="metric-value" id="ofi">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Volatility</div>
                    <div class="metric-value" id="volatility">--</div>
                </div>
            </div>
        </div>

        <div class="card">
            <h3>❄️ Iceberg Orders</h3>
            <div class="metric-grid" style="margin-bottom: 15px;">
                <div class="metric">
                    <div class="metric-label">Iceberg Trades</div>
                    <div class="metric-value neutral" id="icebergTrades">0</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Iceberg Volume</div>
                    <div class="metric-value neutral" id="icebergVolume">0</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Iceberg Ratio</div>
                    <div class="metric-value neutral" id="icebergRatio">0%</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Avg Iceberg Slippage</div>
                    <div class="metric-value" id="icebergSlippage">--</div>
                </div>
            </div>
            <div class="iceberg-list" id="icebergList">
                <p style="color: #64748b; text-align: center; padding: 20px;">No iceberg orders detected</p>
            </div>
        </div>
    </div>

    <div class="grid">
        <div class="card">
            <h3>⚡ Flash Loan Risk</h3>
            <div class="metric-grid">
                <div class="metric">
                    <div class="metric-label">Risk Score</div>
                    <div class="metric-value" id="riskScore">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Status</div>
                    <div class="metric-value" id="riskStatus">--</div>
                </div>
            </div>
        </div>

        <div class="card">
            <h3>📋 Trade Summary</h3>
            <div class="metric-grid">
                <div class="metric">
                    <div class="metric-label">Total Trades</div>
                    <div class="metric-value neutral" id="tradeCount">0</div>
                </div>
                <div class="metric">
                    <div class="metric-label">Total Volume</div>
                    <div class="metric-value neutral" id="totalVolume">0</div>
                </div>
                <div class="metric">
                    <div class="metric-label">24h High</div>
                    <div class="metric-value positive" id="priceHigh">--</div>
                </div>
                <div class="metric">
                    <div class="metric-label">24h Low</div>
                    <div class="metric-value negative" id="priceLow">--</div>
                </div>
            </div>
        </div>
    </div>

    <script>
        let priceChart = null;
        let slippageChart = null;
        let autoRefreshInterval = null;

        function initCharts() {
            const priceCtx = document.getElementById('priceChart').getContext('2d');
            const slippageCtx = document.getElementById('slippageChart').getContext('2d');

            priceChart = new Chart(priceCtx, {
                type: 'line',
                data: {
                    labels: [],
                    datasets: [{
                        label: 'Price',
                        data: [],
                        borderColor: '#60a5fa',
                        backgroundColor: 'rgba(96, 165, 250, 0.1)',
                        fill: true,
                        tension: 0.4,
                        pointRadius: 0,
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                        x: { display: false },
                        y: {
                            grid: { color: '#334155' },
                            ticks: { color: '#94a3b8' }
                        }
                    }
                }
            });

            slippageChart = new Chart(slippageCtx, {
                type: 'bar',
                data: {
                    labels: [],
                    datasets: [{
                        label: 'Slippage (bps)',
                        data: [],
                        backgroundColor: [],
                        borderRadius: 4,
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                        x: { display: false },
                        y: {
                            grid: { color: '#334155' },
                            ticks: { color: '#94a3b8' }
                        }
                    }
                }
            });
        }

        function formatValue(value, decimals = 2) {
            if (value === null || value === undefined) return '--';
            return value.toFixed(decimals);
        }

        function getSlippageClass(value) {
            if (value > 0) return 'positive';
            if (value < 0) return 'negative';
            return 'neutral';
        }

        function getRiskClass(score) {
            if (score >= 0.7) return 'negative';
            if (score >= 0.4) return 'neutral';
            return 'positive';
        }

        async function loadData() {
            const symbol = document.getElementById('symbolSelect').value;
            try {
                const response = await fetch(`/visualize/${symbol}`);
                const data = await response.json();

                if (data.status === 'no_data') {
                    return;
                }

                updatePriceChart(data);
                updateSlippageChart(data);
                updateMetrics(data);
                updateIcebergOrders(data);
                updateRiskStatus(data);
            } catch (error) {
                console.error('Error loading data:', error);
            }
        }

        function updatePriceChart(data) {
            const prices = data.price_data.prices || [];
            const timestamps = data.price_data.timestamps || [];

            priceChart.data.labels = timestamps;
            priceChart.data.datasets[0].data = prices;
            priceChart.update('none');
        }

        function updateSlippageChart(data) {
            const series = data.slippage_data.slippage_series || [];
            const values = series.map(s => s.slippage_bps);
            const labels = series.map(s => s.timestamp);
            const colors = values.map(v => v > 0 ? 'rgba(74, 222, 128, 0.8)' : 'rgba(248, 113, 113, 0.8)');

            slippageChart.data.labels = labels;
            slippageChart.data.datasets[0].data = values;
            slippageChart.data.datasets[0].backgroundColor = colors;
            slippageChart.update('none');
        }

        function updateMetrics(data) {
            document.getElementById('latestPrice').textContent = formatValue(data.price_data.latest, 2);
            document.getElementById('midPrice').textContent = formatValue(data.price_data.mid_price, 2);

            const avgSlippage = data.slippage_data.avg_slippage_bps;
            const avgEl = document.getElementById('avgSlippage');
            avgEl.textContent = formatValue(avgSlippage, 2);
            avgEl.className = 'metric-value ' + getSlippageClass(avgSlippage);

            const totalSlippage = data.slippage_data.total_slippage_bps;
            const totalEl = document.getElementById('totalSlippage');
            totalEl.textContent = formatValue(totalSlippage, 2);
            totalEl.className = 'metric-value ' + getSlippageClass(totalSlippage);

            const ofi = data.market_metrics.ofi;
            const ofiEl = document.getElementById('ofi');
            ofiEl.textContent = formatValue(ofi, 3);
            ofiEl.className = 'metric-value ' + getSlippageClass(ofi);

            document.getElementById('volatility').textContent = formatValue(data.market_metrics.volatility * 100, 2) + '%';
            document.getElementById('tradeCount').textContent = data.market_metrics.trade_count;
            document.getElementById('totalVolume').textContent = formatValue(data.market_metrics.total_volume, 2);
            document.getElementById('priceHigh').textContent = formatValue(data.price_data.high, 2);
            document.getElementById('priceLow').textContent = formatValue(data.price_data.low, 2);
        }

        function updateIcebergOrders(data) {
            const iceberg = data.iceberg_data;
            document.getElementById('icebergTrades').textContent = iceberg.iceberg_trade_count;
            document.getElementById('icebergVolume').textContent = formatValue(iceberg.iceberg_volume, 2);
            document.getElementById('icebergRatio').textContent = formatValue(iceberg.iceberg_ratio * 100, 1) + '%';

            const avgIceSlippage = iceberg.avg_iceberg_slippage_bps;
            const iceEl = document.getElementById('icebergSlippage');
            iceEl.textContent = formatValue(avgIceSlippage, 2);
            iceEl.className = 'metric-value ' + getSlippageClass(avgIceSlippage);

            const list = document.getElementById('icebergList');
            if (iceberg.active_iceberg_orders.length === 0) {
                list.innerHTML = '<p style="color: #64748b; text-align: center; padding: 20px;">No iceberg orders detected</p>';
            } else {
                list.innerHTML = iceberg.active_iceberg_orders.slice(0, 5).map(order => `
                    <div class="iceberg-item">
                        <div class="id">${order.parent_id}</div>
                        <div class="stats">
                            <span>Volume: ${formatValue(order.total_volume, 2)}</span>
                            <span>Trades: ${order.trade_count}</span>
                        </div>
                        <div class="stats" style="margin-top: 5px;">
                            <span>Avg Slippage: <span class="${getSlippageClass(order.avg_slippage_bps)}">${formatValue(order.avg_slippage_bps, 2)} bps</span></span>
                            <span>Duration: ${formatValue(order.duration_seconds, 1)}s</span>
                        </div>
                    </div>
                `).join('');
            }
        }

        function updateRiskStatus(data) {
            const symbol = data.symbol;
            fetch(`/risk/${symbol}`)
                .then(r => r.json())
                .then(risk => {
                    const score = risk.risk_score;
                    const scoreEl = document.getElementById('riskScore');
                    scoreEl.textContent = formatValue(score * 100, 1) + '%';
                    scoreEl.className = 'metric-value ' + getRiskClass(score);

                    const statusEl = document.getElementById('riskStatus');
                    if (risk.is_flash_loan_attack) {
                        statusEl.textContent = '⚠️ ATTACK';
                        statusEl.className = 'metric-value negative';
                    } else if (score >= 0.4) {
                        statusEl.textContent = '⚡ Warning';
                        statusEl.className = 'metric-value neutral';
                    } else {
                        statusEl.textContent = '✓ Safe';
                        statusEl.className = 'metric-value positive';
                    }
                });
        }

        function toggleAutoRefresh() {
            const checkbox = document.getElementById('autoRefresh');
            if (checkbox.checked) {
                autoRefreshInterval = setInterval(loadData, 2000);
            } else {
                clearInterval(autoRefreshInterval);
            }
        }

        document.getElementById('autoRefresh').addEventListener('change', toggleAutoRefresh);

        initCharts();
        loadData();
        toggleAutoRefresh();
    </script>
</body>
</html>
"""


@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard():
    return HTMLResponse(content=DASHBOARD_HTML)
