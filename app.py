"""
Zelin Keep-Alive Space
======================
Lightweight FastAPI app that pings Zelin's other HF Spaces every 5 minutes
to prevent them from sleeping. Also exposes a /health endpoint so the other
spaces can ping it back, creating a mutual keep-alive ring.

Architecture:
  zelin-keepalive  ──ping──>  agent-nav-3d  (MC bot)
  zelin-keepalive  ──ping──>  zelin-v6x     (DC bot)
  agent-nav-3d     ──ping──>  zelin-keepalive (ping-back)
  zelin-v6x        ──ping──>  zelin-keepalive (ping-back)
"""

import os
import time
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse, HTMLResponse

# ── Configuration ────────────────────────────────────────────────────────────
SPACES = {
    "agent-nav-3d": {
        "url": os.environ.get("PING_AGENT_NAV_URL", "https://tomatitotoho-agent-nav-3d.hf.space/health"),
        "label": "MC Bot (Nav3D Agent)",
    },
    "zelin-v6x": {
        "url": os.environ.get("PING_ZELIN_V6X_URL", "https://tomatitotoho-zelin-v6x.hf.space/health"),
        "label": "DC Bot (Zelin Discord)",
    },
}

PING_INTERVAL = int(os.environ.get("PING_INTERVAL", "300"))  # 5 minutes
PING_TIMEOUT = int(os.environ.get("PING_TIMEOUT", "30"))     # 30 seconds
STAGGER_DELAY = int(os.environ.get("STAGGER_DELAY", "30"))   # 30s between pings
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "3"))        # retry count
RETRY_BASE_DELAY = int(os.environ.get("RETRY_BASE_DELAY", "5"))  # base delay for backoff
MAX_LOG_ENTRIES = int(os.environ.get("MAX_LOG_ENTRIES", "200"))

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("keepalive")

# ── Application ──────────────────────────────────────────────────────────────
app = FastAPI(title="Zelin Keep-Alive", version="1.0.0")

# ── State ────────────────────────────────────────────────────────────────────
class KeepAliveState:
    """Thread-safe state for the keep-alive system."""

    def __init__(self):
        self.start_time = datetime.now(timezone.utc)
        self.ping_history: list[dict] = []  # circular buffer
        self.space_status: dict[str, dict] = {
            name: {
                "last_ping": None,
                "last_status": "unknown",
                "last_latency_ms": None,
                "consecutive_failures": 0,
                "total_pings": 0,
                "total_successes": 0,
                "total_failures": 0,
                "label": info["label"],
            }
            for name, info in SPACES.items()
        }
        self.total_pings_sent = 0
        self.is_running = False

    def record_ping(self, space_name: str, success: bool, latency_ms: Optional[float], error: Optional[str] = None):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "space": space_name,
            "success": success,
            "latency_ms": round(latency_ms, 1) if latency_ms is not None else None,
            "error": error,
        }

        # Add to circular buffer
        self.ping_history.append(entry)
        if len(self.ping_history) > MAX_LOG_ENTRIES:
            self.ping_history = self.ping_history[-MAX_LOG_ENTRIES:]

        # Update space status
        status = self.space_status[space_name]
        status["last_ping"] = entry["timestamp"]
        status["last_status"] = "healthy" if success else "unhealthy"
        status["last_latency_ms"] = entry["latency_ms"]
        status["total_pings"] += 1
        self.total_pings_sent += 1

        if success:
            status["consecutive_failures"] = 0
            status["total_successes"] += 1
        else:
            status["consecutive_failures"] += 1
            status["total_failures"] += 1


state = KeepAliveState()


# ── Ping Logic ───────────────────────────────────────────────────────────────
async def ping_space(client: httpx.AsyncClient, space_name: str, url: str) -> tuple[bool, Optional[float], Optional[str]]:
    """Ping a single space with exponential backoff retries."""
    for attempt in range(MAX_RETRIES):
        try:
            start = time.monotonic()
            response = await client.get(url, timeout=PING_TIMEOUT)
            latency = (time.monotonic() - start) * 1000  # ms

            if response.status_code == 200:
                return True, latency, None
            else:
                error_msg = f"HTTP {response.status_code}"
                logger.warning(f"[Ping] {space_name} attempt {attempt+1}/{MAX_RETRIES}: {error_msg}")

        except httpx.TimeoutException:
            error_msg = "Timeout"
            logger.warning(f"[Ping] {space_name} attempt {attempt+1}/{MAX_RETRIES}: {error_msg}")

        except httpx.ConnectError:
            error_msg = "Connection refused (space may be sleeping/building)"
            logger.warning(f"[Ping] {space_name} attempt {attempt+1}/{MAX_RETRIES}: {error_msg}")

        except Exception as e:
            error_msg = str(e)[:100]
            logger.warning(f"[Ping] {space_name} attempt {attempt+1}/{MAX_RETRIES}: {error_msg}")

        # Exponential backoff: 5s, 10s, 20s...
        if attempt < MAX_RETRIES - 1:
            delay = RETRY_BASE_DELAY * (2 ** attempt)
            logger.info(f"[Ping] {space_name} retrying in {delay}s...")
            await asyncio.sleep(delay)

    return False, None, error_msg if 'error_msg' in dir() else "Max retries exceeded"


async def ping_all_spaces():
    """Ping all spaces with staggered timing."""
    state.is_running = True

    async with httpx.AsyncClient(follow_redirects=True) as client:
        for i, (space_name, space_info) in enumerate(SPACES.items()):
            # Stagger: don't ping all at once
            if i > 0:
                logger.info(f"[Ping] Waiting {STAGGER_DELAY}s before pinging {space_name}...")
                await asyncio.sleep(STAGGER_DELAY)

            url = space_info["url"]
            logger.info(f"[Ping] Pinging {space_name} ({url})...")

            success, latency, error = await ping_space(client, space_name, url)
            state.record_ping(space_name, success, latency, error)

            if success:
                logger.info(f"[Ping] ✅ {space_name}: healthy ({latency:.0f}ms)")
            else:
                logger.warning(f"[Ping] ❌ {space_name}: unhealthy ({error})")

    state.is_running = False


async def keepalive_loop():
    """Main keep-alive loop that runs every PING_INTERVAL seconds."""
    logger.info(f"[KeepAlive] Starting loop — interval: {PING_INTERVAL}s, spaces: {list(SPACES.keys())}")

    # Initial delay to let the app start
    await asyncio.sleep(10)

    while True:
        try:
            await ping_all_spaces()
        except Exception as e:
            logger.error(f"[KeepAlive] Error in ping loop: {e}")

        # Wait for next interval
        logger.info(f"[KeepAlive] Next ping in {PING_INTERVAL}s")
        await asyncio.sleep(PING_INTERVAL)


# ── Routes ───────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    """Health check endpoint — used by other spaces to ping back."""
    uptime = (datetime.now(timezone.utc) - state.start_time).total_seconds()
    all_healthy = all(
        s["last_status"] != "unhealthy" or s["consecutive_failures"] < 3
        for s in state.space_status.values()
    )

    return {
        "status": "alive" if all_healthy else "degraded",
        "uptime_seconds": round(uptime),
        "total_pings": state.total_pings_sent,
        "spaces_monitored": len(SPACES),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/status")
async def api_status():
    """Detailed status of all monitored spaces."""
    uptime = (datetime.now(timezone.utc) - state.start_time).total_seconds()
    return {
        "keepalive": {
            "status": "running",
            "uptime_seconds": round(uptime),
            "ping_interval": PING_INTERVAL,
            "total_pings": state.total_pings_sent,
            "is_currently_pinging": state.is_running,
            "started_at": state.start_time.isoformat(),
        },
        "spaces": state.space_status,
    }


@app.get("/api/logs")
async def api_logs():
    """Recent ping log entries."""
    limit = 100
    return {
        "total": len(state.ping_history),
        "entries": state.ping_history[-limit:],
    }


@app.get("/api/ping/{space_name}")
async def manual_ping(space_name: str):
    """Manually trigger a ping for a specific space."""
    if space_name not in SPACES:
        return JSONResponse(
            status_code=404,
            content={"error": f"Unknown space: {space_name}", "available": list(SPACES.keys())}
        )

    url = SPACES[space_name]["url"]
    async with httpx.AsyncClient(follow_redirects=True) as client:
        success, latency, error = await ping_space(client, space_name, url)

    state.record_ping(space_name, success, latency, error)

    return {
        "space": space_name,
        "success": success,
        "latency_ms": latency,
        "error": error,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """Simple monitoring dashboard."""
    return HTML_TEMPLATE


# ── Dashboard HTML ───────────────────────────────────────────────────────────
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Zelin Keep-Alive Monitor</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    background: #0d1117;
    color: #c9d1d9;
    min-height: 100vh;
}
.header {
    background: linear-gradient(135deg, #161b22 0%, #0d1117 100%);
    padding: 20px 30px;
    border-bottom: 1px solid #30363d;
    display: flex;
    align-items: center;
    justify-content: space-between;
}
.header h1 { font-size: 1.4rem; font-weight: 700; }
.header h1 span { color: #58a6ff; }
.header .badge {
    padding: 5px 14px;
    border-radius: 20px;
    font-size: 0.8rem;
    font-weight: 600;
}
.badge-ok { background: #23863620; color: #3fb950; border: 1px solid #23863640; }
.badge-warn { background: #d2992220; color: #d29922; border: 1px solid #d2992240; }
.badge-err { background: #f8514920; color: #f85149; border: 1px solid #f8514940; }
.container { max-width: 1100px; margin: 0 auto; padding: 24px; }
.cards { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 20px; }
@media (max-width: 700px) { .cards { grid-template-columns: 1fr; } }
.card {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 12px;
    padding: 20px;
}
.card h2 {
    font-size: 0.8rem;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 12px;
}
.card.full { grid-column: 1 / -1; }
.status-icon { font-size: 1.5rem; margin-right: 8px; }
.space-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 0;
    border-bottom: 1px solid #21262d;
}
.space-row:last-child { border-bottom: none; }
.space-info { display: flex; align-items: center; gap: 10px; }
.space-name { font-weight: 600; font-size: 1rem; }
.space-label { font-size: 0.8rem; color: #8b949e; }
.space-stats { text-align: right; font-size: 0.85rem; }
.stat-pill {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.75rem;
    font-weight: 600;
    margin-left: 6px;
}
.pill-green { background: #23863630; color: #3fb950; }
.pill-red { background: #f8514930; color: #f85149; }
.pill-yellow { background: #d2992230; color: #d29922; }
.log-container {
    max-height: 400px;
    overflow-y: auto;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 0.8rem;
}
.log-entry {
    padding: 6px 10px;
    border-bottom: 1px solid #21262d;
    display: flex;
    gap: 10px;
}
.log-time { color: #8b949e; white-space: nowrap; }
.log-ok { color: #3fb950; }
.log-fail { color: #f85149; }
.log-latency { color: #58a6ff; }
.refresh-btn {
    background: #238636;
    color: white;
    border: none;
    padding: 8px 20px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 0.85rem;
    font-weight: 600;
    transition: background 0.2s;
}
.refresh-btn:hover { background: #2ea043; }
.summary-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }
@media (max-width: 700px) { .summary-stats { grid-template-columns: repeat(2, 1fr); } }
.summary-stat {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 14px;
    text-align: center;
}
.summary-stat .label { font-size: 0.7rem; color: #8b949e; text-transform: uppercase; letter-spacing: 0.5px; }
.summary-stat .value { font-size: 1.6rem; font-weight: 700; color: #58a6ff; margin-top: 4px; }
</style>
</head>
<body>
<div class="header">
    <h1><span>Zelin</span> Keep-Alive Monitor</h1>
    <div id="overallBadge" class="badge badge-ok">ALL HEALTHY</div>
</div>
<div class="container">
    <div class="summary-stats">
        <div class="summary-stat">
            <div class="label">Uptime</div>
            <div class="value" id="uptimeValue">--</div>
        </div>
        <div class="summary-stat">
            <div class="label">Total Pings</div>
            <div class="value" id="totalPings">0</div>
        </div>
        <div class="summary-stat">
            <div class="label">Success Rate</div>
            <div class="value" id="successRate">--</div>
        </div>
        <div class="summary-stat">
            <div class="label">Interval</div>
            <div class="value" id="intervalValue">5m</div>
        </div>
    </div>
    <div class="cards">
        <div class="card full">
            <h2>Monitored Spaces</h2>
            <div id="spaceList"></div>
        </div>
        <div class="card full">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
                <h2 style="margin-bottom:0">Ping Log</h2>
                <button class="refresh-btn" onclick="loadData()">Refresh</button>
            </div>
            <div class="log-container" id="logContainer">
                <div style="color:#8b949e;padding:20px;text-align:center">Loading...</div>
            </div>
        </div>
    </div>
</div>
<script>
function fmtDuration(s) {
    if (s < 60) return s + 's';
    if (s < 3600) return Math.floor(s/60) + 'm ' + (s%60) + 's';
    const h = Math.floor(s/3600);
    const m = Math.floor((s%3600)/60);
    return h + 'h ' + m + 'm';
}
async function loadData() {
    try {
        const [statusRes, logsRes] = await Promise.all([
            fetch('/api/status'),
            fetch('/api/logs'),
        ]);
        const status = await statusRes.json();
        const logs = await logsRes.json();

        // Summary
        const uptime = status.keepalive.uptime_seconds;
        document.getElementById('uptimeValue').textContent = fmtDuration(uptime);
        document.getElementById('totalPings').textContent = status.keepalive.total_pings;
        document.getElementById('intervalValue').textContent = Math.round(status.keepalive.ping_interval/60) + 'm';

        // Success rate
        let totalOk = 0, totalAll = 0;
        for (const s of Object.values(status.spaces)) {
            totalOk += s.total_successes;
            totalAll += s.total_pings;
        }
        document.getElementById('successRate').textContent = totalAll ? Math.round(totalOk/totalAll*100) + '%' : '--';

        // Overall badge
        const allHealthy = Object.values(status.spaces).every(s => s.last_status !== 'unhealthy' || s.consecutive_failures < 3);
        const badge = document.getElementById('overallBadge');
        badge.textContent = allHealthy ? 'ALL HEALTHY' : 'DEGRADED';
        badge.className = 'badge ' + (allHealthy ? 'badge-ok' : 'badge-warn');

        // Space list
        const spaceList = document.getElementById('spaceList');
        spaceList.innerHTML = Object.entries(status.spaces).map(([name, s]) => {
            const icon = s.last_status === 'healthy' ? '🟢' : s.consecutive_failures >= 3 ? '🔴' : '🟡';
            const statusPill = s.last_status === 'healthy'
                ? '<span class="stat-pill pill-green">Healthy</span>'
                : s.consecutive_failures >= 3
                    ? '<span class="stat-pill pill-red">Down</span>'
                    : '<span class="stat-pill pill-yellow">Degraded</span>';
            const latency = s.last_latency_ms != null ? s.last_latency_ms.toFixed(0) + 'ms' : '--';
            const lastPing = s.last_ping ? new Date(s.last_ping).toLocaleTimeString() : 'Never';
            return `<div class="space-row">
                <div class="space-info">
                    <span class="status-icon">${icon}</span>
                    <div>
                        <div class="space-name">${name}</div>
                        <div class="space-label">${s.label}</div>
                    </div>
                </div>
                <div class="space-stats">
                    ${statusPill}
                    <span class="stat-pill pill-green">${latency}</span>
                    <div style="color:#8b949e;font-size:0.75rem;margin-top:4px">Last: ${lastPing} | ${s.total_successes}/${s.total_pings} ok</div>
                </div>
            </div>`;
        }).join('');

        // Logs
        const logContainer = document.getElementById('logContainer');
        if (logs.entries.length === 0) {
            logContainer.innerHTML = '<div style="color:#8b949e;padding:20px;text-align:center">No pings yet...</div>';
        } else {
            logContainer.innerHTML = logs.entries.reverse().map(e => {
                const icon = e.success ? '✅' : '❌';
                const cls = e.success ? 'log-ok' : 'log-fail';
                const lat = e.latency_ms != null ? `<span class="log-latency">${e.latency_ms}ms</span>` : '';
                const err = e.error ? ` <span style="color:#f85149">(${e.error})</span>` : '';
                const time = new Date(e.timestamp).toLocaleTimeString();
                return `<div class="log-entry">
                    <span class="log-time">${time}</span>
                    <span class="${cls}">${icon} ${e.space}</span>
                    ${lat}${err}
                </div>`;
            }).join('');
        }
    } catch (e) {
        console.error('Failed to load data:', e);
    }
}
loadData();
setInterval(loadData, 15000);
</script>
</body>
</html>"""


# ── Startup Event ────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup_event():
    """Start the keep-alive loop in the background."""
    logger.info("[KeepAlive] Zelin Keep-Alive Space starting up...")
    logger.info(f"[KeepAlive] Monitoring: {list(SPACES.keys())}")
    logger.info(f"[KeepAlive] Ping interval: {PING_INTERVAL}s")
    asyncio.create_task(keepalive_loop())
