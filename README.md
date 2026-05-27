---
title: Zelin Keep-Alive
emoji: 🔄
colorFrom: green
colorTo: blue
sdk: docker
pinned: true
---

# Zelin Keep-Alive

Lightweight keep-alive service that pings Zelin's other HuggingFace Spaces every 5 minutes to prevent them from sleeping.

## What it does

- Pings `TomatitoToho/agent-nav-3d` (MC Bot) every 5 minutes
- Pings `TomatitoToho/zelin-v6x` (Discord Bot) every 5 minutes
- Has its own `/health` endpoint for the other spaces to ping back
- Creates a mutual keep-alive ring: this space pings them, they ping back

## Architecture

```
zelin-keepalive ──ping──> agent-nav-3d  (MC bot)
zelin-keepalive ──ping──> zelin-v6x     (DC bot)
agent-nav-3d    ──ping──> zelin-keepalive (ping-back)
zelin-v6x       ──ping──> zelin-keepalive (ping-back)
```

## Endpoints

| Endpoint | Description |
|----------|-------------|
| `/health` | Health check (used by other spaces to ping back) |
| `/api/status` | Detailed status of all monitored spaces |
| `/api/logs` | Recent ping log entries |
| `/api/ping/{space_name}` | Manually trigger a ping for a specific space |
| `/` | Web dashboard with live status |

## Features

- **Staggered pings**: Spaces are pinged 30 seconds apart to avoid simultaneous load
- **Exponential backoff**: Failed pings are retried with increasing delays (5s, 10s, 20s)
- **Detailed logging**: All ping results are logged with timestamps and latencies
- **Rebuild tolerance**: Handles cases where spaces are rebuilding (connection refused)
- **Minimal footprint**: Uses Python 3.11-slim + FastAPI, ~100MB image
