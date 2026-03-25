"""
Session Transcript Indexer for OpenClaw

Scans all .jsonl session files, extracts key facts/decisions/actions from
user and assistant messages, and builds a searchable index file.

Only processes sessions modified since the last run.
Uses the gateway /v1/chat/completions for summarization.

Usage:
  python session_indexer.py           # incremental run
  python session_indexer.py --full    # reprocess all sessions
  python session_indexer.py --dry-run # show what would be processed
"""

import os, sys, json, glob, hashlib
from datetime import datetime
from pathlib import Path

SESSIONS_DIR = Path.home() / '.openclaw' / 'agents' / 'main' / 'sessions'
WORKSPACE = Path(r'C:\Users\badbe\.openclaw\workspace')
INDEX_FILE = WORKSPACE / 'memory' / 'session-index.md'
STATE_FILE = WORKSPACE / 'memory' / 'session-indexer-state.json'
GATEWAY_URL = 'http://127.0.0.1:18789/v1/chat/completions'
GATEWAY_TOKEN = 'e0d3ee3e9253922027d8d39b57010652bfc5134d1f7e19af'

# Skip sessions smaller than this (likely just heartbeat acks)
MIN_SESSION_BYTES = 5000
# Max chars of conversation to send for summarization
MAX_EXTRACT_CHARS = 12000
# Max sessions to process per run (budget control)
MAX_SESSIONS_PER_RUN = 10


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {'processedSessions': {}, 'lastRun': None}


def save_state(state):
    state['lastRun'] = datetime.now().isoformat()
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)


def get_session_files():
    """Get all active (non-deleted) session files."""
    files = []
    for path in SESSIONS_DIR.glob('*.jsonl'):
        if '.deleted.' in path.name:
            continue
        if path.stat().st_size < MIN_SESSION_BYTES:
            continue
        files.append(path)
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def extract_conversation(session_path):
    """Extract user and assistant text messages from a session file."""
    messages = []
    session_id = session_path.stem
    session_date = None

    with open(session_path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            msg_type = obj.get('type', '')

            # Get session timestamp
            if msg_type == 'session' and not session_date:
                ts = obj.get('timestamp', '')
                if ts:
                    session_date = ts[:10]  # YYYY-MM-DD

            if msg_type != 'message':
                continue

            msg = obj.get('message', {})
            if not isinstance(msg, dict):
                continue

            role = msg.get('role', '')
            if role not in ('user', 'assistant'):
                continue

            content = msg.get('content', '')
            text_parts = []

            if isinstance(content, str):
                text_parts.append(content)
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get('type') == 'text':
                        text = part.get('text', '')
                        if text and len(text) > 10:
                            text_parts.append(text)

            for text in text_parts:
                # Skip system/heartbeat noise
                if text.strip() in ('HEARTBEAT_OK', 'NO_REPLY', ''):
                    continue
                if text.startswith('Read HEARTBEAT.md'):
                    continue
                # Skip very short messages
                if len(text) < 20:
                    continue

                messages.append({
                    'role': role,
                    'text': text[:2000]  # cap individual messages
                })

    return session_id, session_date, messages


def build_conversation_text(messages):
    """Build a readable conversation extract for summarization."""
    lines = []
    total = 0
    for msg in messages:
        prefix = 'USER' if msg['role'] == 'user' else 'SCOUT'
        text = msg['text'][:800]
        line = f"{prefix}: {text}"
        if total + len(line) > MAX_EXTRACT_CHARS:
            break
        lines.append(line)
        total += len(line)
    return '\n\n'.join(lines)


def summarize_session(session_id, session_date, conversation_text):
    """Call the gateway to summarize a session transcript."""
    import urllib.request

    prompt = f"""Summarize this conversation between a user (Boss/Andrew) and an AI assistant (Scout).
Session date: {session_date or 'unknown'}
Session ID: {session_id}

Extract ONLY:
1. Key decisions made
2. New facts learned (preferences, account info, technical discoveries)
3. Action items or TODOs created
4. Problems solved and how
5. Important context that future sessions should know

Be extremely concise. Use bullet points. Skip tool output details and routine actions.
If the session is just a heartbeat check or trivial, respond with "SKIP - routine session".

CONVERSATION:
{conversation_text}"""

    payload = json.dumps({
        'model': 'anthropic/claude-sonnet-4-6',
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': 1000
    }).encode()

    req = urllib.request.Request(
        GATEWAY_URL,
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {GATEWAY_TOKEN}'
        }
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        result = json.loads(resp.read())

    return result['choices'][0]['message']['content'].strip()


def file_hash(path):
    """Quick hash of file size + mtime for change detection."""
    stat = path.stat()
    return f"{stat.st_size}_{int(stat.st_mtime)}"


def main():
    args = sys.argv[1:]
    full_reprocess = '--full' in args
    dry_run = '--dry-run' in args

    state = load_state()
    processed = state.get('processedSessions', {})

    session_files = get_session_files()
    print(f"Found {len(session_files)} session files (>{MIN_SESSION_BYTES} bytes)")

    # Determine which need processing
    to_process = []
    for path in session_files:
        sid = path.stem
        current_hash = file_hash(path)
        if not full_reprocess and processed.get(sid) == current_hash:
            continue
        to_process.append(path)

    print(f"Sessions to process: {len(to_process)} (max {MAX_SESSIONS_PER_RUN} per run)")

    if dry_run:
        for p in to_process[:MAX_SESSIONS_PER_RUN]:
            print(f"  Would process: {p.name} ({p.stat().st_size:,} bytes)")
        return

    # Process sessions
    new_entries = []
    processed_count = 0

    for path in to_process[:MAX_SESSIONS_PER_RUN]:
        sid = path.stem
        print(f"  Processing {sid}...", end=' ', flush=True)

        try:
            session_id, session_date, messages = extract_conversation(path)

            if len(messages) < 3:
                print("skipped (too few messages)")
                processed[sid] = file_hash(path)
                continue

            conversation_text = build_conversation_text(messages)

            if len(conversation_text) < 100:
                print("skipped (trivial)")
                processed[sid] = file_hash(path)
                continue

            summary = summarize_session(session_id, session_date, conversation_text)

            if summary.startswith('SKIP'):
                print("routine, skipped")
                processed[sid] = file_hash(path)
                continue

            new_entries.append({
                'session_id': session_id,
                'date': session_date,
                'summary': summary,
                'msg_count': len(messages),
                'size': path.stat().st_size
            })

            processed[sid] = file_hash(path)
            processed_count += 1
            print(f"done ({len(summary)} chars)")

        except Exception as e:
            print(f"error: {e}")
            continue

    # Update index file
    if new_entries:
        print(f"\nAppending {len(new_entries)} new entries to {INDEX_FILE.name}")

        # Read existing index
        existing = ''
        if INDEX_FILE.exists():
            existing = INDEX_FILE.read_text(encoding='utf-8')

        if not existing:
            existing = '# Session Index\n\nAuto-generated by session_indexer.py. Searchable via memory_search.\n'

        # Append new entries
        new_text = ''
        for entry in sorted(new_entries, key=lambda e: e['date'] or ''):
            new_text += f"\n## {entry['date'] or 'unknown'} | {entry['session_id'][:8]}\n"
            new_text += f"{entry['summary']}\n"

        INDEX_FILE.write_text(existing + new_text, encoding='utf-8')

    # Save state
    state['processedSessions'] = processed
    save_state(state)

    print(f"\nDone. Processed {processed_count} sessions. "
          f"Total indexed: {len(processed)}. "
          f"Remaining: {len(to_process) - min(len(to_process), MAX_SESSIONS_PER_RUN)}")


if __name__ == '__main__':
    main()
