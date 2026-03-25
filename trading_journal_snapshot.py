"""
Trading Journal Daily Snapshot
Appends one JSONL line per day to memory/trading-journal-daily.jsonl
Pulls live data from Hyperliquid (perps + spot + all HIP-3 DEXes).

Usage:
  python trading_journal_snapshot.py                    # append today's snapshot
  python trading_journal_snapshot.py --notes "some note" # append with custom notes
  python trading_journal_snapshot.py --dry-run           # print without saving
"""
import json, sys, os, urllib.request
from datetime import datetime
from pathlib import Path

ADDRESS = '0xE06Fe39AA22368791A520B8683c98F171D1E463c'
JOURNAL_FILE = Path(r'C:\Users\badbe\.openclaw\workspace\memory\trading-journal-daily.jsonl')
DEX_CACHE = Path(r'C:\Users\badbe\.openclaw\workspace\memory\hl-dex-cache.json')

def hl_info(payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        'https://api.hyperliquid.xyz/info',
        data=data,
        headers={'Content-Type': 'application/json'}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())

def load_dex_cache():
    try:
        with open(DEX_CACHE) as f:
            return list(json.load(f).get('dexes', {}).keys())
    except Exception:
        return ['xyz']

def get_positions(dex=None):
    params = {'type': 'clearinghouseState', 'user': ADDRESS}
    if dex:
        params['dex'] = dex
    state = hl_info(params)
    margin = state.get('marginSummary', {})
    
    mids_params = {'type': 'allMids'}
    if dex:
        mids_params['dex'] = dex
    try:
        mids = hl_info(mids_params)
    except Exception:
        mids = {}
    
    positions = []
    for p in state.get('assetPositions', []):
        pos = p.get('position', {})
        coin = pos.get('coin', '')
        size = float(pos.get('szi', 0))
        entry = float(pos.get('entryPx', 0)) if pos.get('entryPx') else 0
        pnl = float(pos.get('unrealizedPnl', 0))
        lev = pos.get('leverage', {})
        lev_str = f"{lev.get('value','?')}x" if isinstance(lev, dict) else str(lev)
        cur = mids.get(coin)
        
        positions.append({
            'asset': coin,
            'side': 'LONG' if size > 0 else 'SHORT',
            'size': abs(size),
            'entry': entry,
            'current': float(cur) if cur else None,
            'uPnL': round(pnl, 2),
            'leverage': lev_str,
            'dex': dex or 'hl'
        })
    
    return positions, float(margin.get('accountValue', 0))

def get_spot_value():
    state = hl_info({'type': 'spotClearinghouseState', 'user': ADDRESS})
    usdc = 0
    for b in state.get('balances', []):
        if b.get('coin') == 'USDC':
            usdc = float(b.get('total', 0))
    return usdc

def get_macro_prices():
    mids = hl_info({'type': 'allMids'})
    try:
        xyz_mids = hl_info({'type': 'allMids', 'dex': 'xyz'})
    except Exception:
        xyz_mids = {}
    
    return {
        'btc': float(mids.get('BTC', 0)),
        'eth': float(mids.get('ETH', 0)),
        'sol': float(mids.get('SOL', 0)),
        'gold': float(xyz_mids.get('xyz:GOLD', 0)) if xyz_mids.get('xyz:GOLD') else None,
        'brent': float(xyz_mids.get('xyz:BRENTOIL', 0)) if xyz_mids.get('xyz:BRENTOIL') else None,
        'sp500': float(xyz_mids.get('xyz:SP500', 0)) if xyz_mids.get('xyz:SP500') else None,
        'silver': float(xyz_mids.get('xyz:SILVER', 0)) if xyz_mids.get('xyz:SILVER') else None,
    }

def check_already_logged(date_str):
    if not JOURNAL_FILE.exists():
        return False
    with open(JOURNAL_FILE) as f:
        for line in f:
            try:
                entry = json.loads(line.strip())
                if entry.get('date') == date_str:
                    return True
            except Exception:
                pass
    return False

def main():
    args = sys.argv[1:]
    dry_run = '--dry-run' in args
    notes = ''
    if '--notes' in args:
        idx = args.index('--notes')
        if idx + 1 < len(args):
            notes = args[idx + 1]
    
    today = datetime.now().strftime('%Y-%m-%d')
    
    if not dry_run and check_already_logged(today):
        print(f"Already logged {today}. Skipping. Use --dry-run to preview.")
        return
    
    print(f"Pulling data for {today}...")
    
    # Get all positions
    all_positions = []
    
    # Main HL perps
    perp_positions, perp_value = get_positions()
    all_positions.extend(perp_positions)
    
    # Spot
    spot_value = get_spot_value()
    
    # HIP-3 DEXes
    dex_values = {}
    for dex in load_dex_cache():
        try:
            dex_positions, dex_value = get_positions(dex)
            all_positions.extend(dex_positions)
            dex_values[dex] = dex_value
        except Exception as e:
            print(f"  Warning: {dex} failed: {e}")
    
    # Macro prices
    macro = get_macro_prices()
    
    # Total uPnL
    total_pnl = sum(p['uPnL'] for p in all_positions)
    
    # Detect trades (compare with yesterday)
    trades = []  # Will be populated by comparing with previous day's positions
    
    if JOURNAL_FILE.exists():
        with open(JOURNAL_FILE) as f:
            lines = f.readlines()
            if lines:
                try:
                    prev = json.loads(lines[-1].strip())
                    prev_assets = {(p['asset'], p['dex']): p for p in prev.get('positions', [])}
                    curr_assets = {(p['asset'], p['dex']): p for p in all_positions}
                    
                    # New positions (opened today)
                    for key, pos in curr_assets.items():
                        if key not in prev_assets:
                            trades.append({
                                'action': 'OPEN',
                                'asset': pos['asset'],
                                'side': pos['side'],
                                'entry': pos['entry'],
                                'size': pos['size'],
                                'dex': pos['dex']
                            })
                    
                    # Closed positions
                    for key, pos in prev_assets.items():
                        if key not in curr_assets:
                            trades.append({
                                'action': 'CLOSE',
                                'asset': pos['asset'],
                                'side': pos['side'],
                                'entry': pos['entry'],
                                'size': pos['size'],
                                'dex': pos['dex']
                            })
                except Exception:
                    pass
    
    entry = {
        'date': today,
        'portfolioValue': {
            'hlPerps': round(perp_value, 2),
            'hlSpot': round(spot_value, 2),
            **{dex: round(v, 2) for dex, v in dex_values.items()}
        },
        'positions': all_positions,
        'totalUPnL': round(total_pnl, 2),
        'trades': trades,
        'macro': macro,
        'notes': notes
    }
    
    line = json.dumps(entry, separators=(',', ':'))
    
    if dry_run:
        print(json.dumps(entry, indent=2))
    else:
        with open(JOURNAL_FILE, 'a') as f:
            f.write(line + '\n')
        print(f"Logged {today}: {len(all_positions)} positions, uPnL=${total_pnl:,.2f}, {len(trades)} trades detected")

if __name__ == '__main__':
    main()
