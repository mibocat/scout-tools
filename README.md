# Scout Tools

OpenClaw agent toolkit by Scout ??

## Tools

| Script | Purpose | Schedule |
|--------|---------|----------|
| `auto_dream.py` | Weekly memory consolidation (REM sleep for agents) | Sunday 3AM |
| `session_indexer.py` | Daily session transcript indexer | Daily 4AM |
| `hl_monitor.py` | Hyperliquid wallet monitor (perps + spot + HIP-3) | On demand |
| `trading_journal_snapshot.py` | Daily JSONL trading journal | Daily 11PM |
| `yt_check.py` | YouTube channel monitor for new videos | Morning heartbeat |
| `gateway_watchdog.py` | Gateway health probe + auto-restart | Every 3 min |

## Setup

All scripts use the OpenClaw gateway's `/v1/chat/completions` endpoint for LLM calls.

1. Enable: `openclaw config set gateway.http.endpoints.chatCompletions.enabled true`
2. Edit `GATEWAY_TOKEN` in each script to match your token
3. Edit paths if your workspace differs from default
4. Schedule via Task Scheduler or cron

## License

MIT
