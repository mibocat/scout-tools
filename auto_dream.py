"""
Auto Dream - Memory Consolidation for OpenClaw
Mimics REM sleep: reviews all daily memory logs, prunes stale/contradictory
entries, replaces relative dates, and produces a clean consolidated MEMORY.md.

Triggers: run via cron (weekly), or manually with --force flag.
Lock file prevents concurrent runs.
Read-only on project files; write access only to memory files.

Usage:
  python auto_dream.py           # normal run (respects cooldown)
  python auto_dream.py --force   # force run regardless of cooldown
  python auto_dream.py --dry-run # show what would change without writing
"""

import os, sys, json, time, glob
from datetime import datetime, timedelta
from pathlib import Path

WORKSPACE = Path(r'C:\Users\badbe\.openclaw\workspace')
MEMORY_DIR = WORKSPACE / 'memory'
MEMORY_FILE = WORKSPACE / 'MEMORY.md'
SOUL_FILE = WORKSPACE / 'SOUL.md'
LOCK_FILE = WORKSPACE / 'memory' / '.auto_dream.lock'
STATE_FILE = WORKSPACE / 'memory' / 'auto_dream_state.json'
LOG_FILE = WORKSPACE / 'memory' / 'auto_dream_log.md'

COOLDOWN_DAYS = 7  # minimum days between runs

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {'lastRun': None, 'runCount': 0}

def save_state(state):
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)

def acquire_lock():
    if LOCK_FILE.exists():
        age = time.time() - LOCK_FILE.stat().st_mtime
        if age < 3600:  # lock younger than 1 hour = another run in progress
            return False
        LOCK_FILE.unlink()  # stale lock, remove
    LOCK_FILE.write_text(str(os.getpid()))
    return True

def release_lock():
    if LOCK_FILE.exists():
        LOCK_FILE.unlink()

def collect_daily_logs():
    """Collect all daily memory logs sorted by date."""
    logs = {}
    pattern = str(MEMORY_DIR / '????-??-??.md')
    for path in sorted(glob.glob(pattern)):
        date_str = Path(path).stem
        try:
            datetime.strptime(date_str, '%Y-%m-%d')
            content = Path(path).read_text(encoding='utf-8', errors='replace')
            if content.strip():
                logs[date_str] = content
        except ValueError:
            pass
    return logs

def collect_memory():
    """Read current MEMORY.md."""
    if MEMORY_FILE.exists():
        return MEMORY_FILE.read_text(encoding='utf-8', errors='replace')
    return ''

def build_prompt(daily_logs, current_memory):
    """Build the consolidation prompt."""
    today = datetime.now().strftime('%Y-%m-%d')
    recent_cutoff = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    recent_logs = {k: v for k, v in daily_logs.items() if k >= recent_cutoff}
    older_logs = {k: v for k, v in daily_logs.items() if k < recent_cutoff}

    logs_text = ''
    for date, content in sorted(recent_logs.items()):
        logs_text += f'\n\n### {date}\n{content[:2000]}'

    older_summary = ''
    if older_logs:
        older_summary = f'\n(Plus {len(older_logs)} older daily logs from {min(older_logs.keys())} to {recent_cutoff} not shown)'

    return f"""You are performing a memory consolidation pass (Auto Dream) for an AI assistant named Scout.
Today is {today}.

CURRENT MEMORY.md:
{current_memory[:8000]}

RECENT DAILY LOGS (last 30 days):
{logs_text}
{older_summary}

Your task: Produce a clean, consolidated MEMORY.md that:
1. Preserves all IMPORTANT long-term facts (course info, project status, key lessons, technical setup, preferences, account info)
2. REMOVES: duplicate entries, outdated status (e.g. old unit submissions when newer ones exist), vague relative dates ("today", "recently") - replace with actual YYYY-MM-DD dates if known, remove if unknown
3. RESOLVES contradictions: keep the MOST RECENT rule/preference. Example: if memory contains both "use em dashes" and "never use em dashes", keep only the newer "never" rule
4. ADDS anything significant from recent daily logs not yet in MEMORY.md (new projects, new skills, new preferences, important events)
5. KEEPS the same general structure/sections as current MEMORY.md
6. Does NOT fabricate or add information not present in the source material

Output ONLY the raw markdown for the new MEMORY.md. No preamble, no explanation. Start with the first heading."""

def consolidate(daily_logs, current_memory, dry_run=False):
    """Consolidate memory via the OpenClaw gateway's OpenAI-compatible HTTP API."""
    import urllib.request

    prompt = build_prompt(daily_logs, current_memory)

    if dry_run:
        print(f"[DRY RUN] Would consolidate {len(daily_logs)} daily logs + {len(current_memory)} chars of MEMORY.md")
        return None

    GATEWAY_TOKEN = 'e0d3ee3e9253922027d8d39b57010652bfc5134d1f7e19af'

    payload = json.dumps({
        'model': 'anthropic/claude-sonnet-4-6',
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': 8000
    }).encode()

    req = urllib.request.Request(
        'http://127.0.0.1:18789/v1/chat/completions',
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {GATEWAY_TOKEN}'
        }
    )

    print("  Calling gateway /v1/chat/completions...")
    with urllib.request.urlopen(req, timeout=180) as resp:
        result = json.loads(resp.read())

    content = result['choices'][0]['message']['content'].strip()
    print(f"  Response: {len(content)} chars")

    if len(content) < 500:
        raise RuntimeError(f"Output too short ({len(content)} chars) - aborting")

    return content

def write_log(entry):
    """Append to auto dream log."""
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(f"\n## {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n{entry}\n")

def main():
    args = sys.argv[1:]
    force = '--force' in args
    dry_run = '--dry-run' in args

    # Check cooldown
    state = load_state()
    if not force and state.get('lastRun'):
        last = datetime.fromisoformat(state['lastRun'])
        days_since = (datetime.now() - last).days
        if days_since < COOLDOWN_DAYS:
            print(f"Auto Dream: last run {days_since}d ago (cooldown={COOLDOWN_DAYS}d). Skipping. Use --force to override.")
            sys.exit(0)

    # Acquire lock
    if not acquire_lock():
        print("Auto Dream: another instance is running. Exiting.")
        sys.exit(0)

    try:
        print(f"Auto Dream starting at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}...")

        daily_logs = collect_daily_logs()
        current_memory = collect_memory()
        print(f"  Collected {len(daily_logs)} daily logs, {len(current_memory)} chars of MEMORY.md")

        new_memory = consolidate(daily_logs, current_memory, dry_run=dry_run)

        if new_memory and not dry_run:
            # Backup current MEMORY.md
            backup_path = MEMORY_DIR / f'MEMORY_backup_{datetime.now().strftime("%Y%m%d_%H%M%S")}.md'
            if MEMORY_FILE.exists():
                backup_path.write_text(current_memory, encoding='utf-8')
                print(f"  Backed up to {backup_path.name}")

            # Write new MEMORY.md
            MEMORY_FILE.write_text(new_memory, encoding='utf-8')
            print(f"  MEMORY.md updated ({len(new_memory)} chars)")

            # Log the run
            write_log(f"Consolidated {len(daily_logs)} daily logs. "
                     f"Memory: {len(current_memory)} -> {len(new_memory)} chars.")

            # Update state
            state['lastRun'] = datetime.now().isoformat()
            state['runCount'] = state.get('runCount', 0) + 1
            save_state(state)

            print(f"Auto Dream complete.")
        elif dry_run:
            print("Dry run complete. No files written.")
        else:
            print("Consolidation returned empty result. MEMORY.md unchanged.")

    except Exception as e:
        print(f"Auto Dream error: {e}")
        write_log(f"ERROR: {e}")
        raise
    finally:
        release_lock()

if __name__ == '__main__':
    main()
