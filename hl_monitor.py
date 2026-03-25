"""
Hyperliquid Unified Wallet Monitor
Tracks: Hyperliquid perps + spot + ALL HIP-3 DEX instances
Address: 0xE06Fe39AA22368791A520B8683c98F171D1E463c

Usage:
  python hl_monitor.py           -> full report
  python hl_monitor.py --json    -> JSON output for automation
  python hl_monitor.py --dexes   -> rediscover live HIP-3 DEXes and update cache
"""
import urllib.request, json, sys, os
from datetime import datetime

ADDRESS = '0xE06Fe39AA22368791A520B8683c98F171D1E463c'
DEX_CACHE_FILE = os.path.join(os.path.dirname(__file__), '..', 'memory', 'hl-dex-cache.json')

def hl_info(payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        'https://api.hyperliquid.xyz/info',
        data=data,
        headers={'Content-Type': 'application/json'}
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())

def discover_hip3_dexes():
    """Scan known candidate dex names to find live HIP-3 instances."""
    candidates = [
        'xyz', 'nado', 'nady', 'inrt', 'rage', 'sym', 'arc', 'pred',
        'poly', 'kol', 'gem', 'neo', 'mfv', 'pear', 'vest', 'vela',
        'kwnt', 'dft', 'jup', 'zet', 'perp', 'rwa', 'fi', 'fx',
        'ox', 'bx', 'gtc', 'hyp', 'hlx', 'cap', 'alt',
    ]
    live = {}
    for dex in candidates:
        try:
            r = hl_info({'type': 'metaAndAssetCtxs', 'dex': dex})
            universe = r[0].get('universe', []) if isinstance(r, list) else []
            if universe:
                live[dex] = [m.get('name') for m in universe]
        except Exception:
            pass
    # Cache result
    cache = {'updated': datetime.now().isoformat(), 'dexes': live}
    os.makedirs(os.path.dirname(DEX_CACHE_FILE), exist_ok=True)
    with open(DEX_CACHE_FILE, 'w') as f:
        json.dump(cache, f, indent=2)
    return live

def load_dex_cache():
    try:
        with open(DEX_CACHE_FILE) as f:
            return json.load(f).get('dexes', {})
    except Exception:
        return {}

def get_all_positions():
    result = {
        'timestamp': datetime.now().isoformat(),
        'address': ADDRESS,
        'perp': {},
        'spot': {},
        'hip3': {}
    }

    # 1. Hyperliquid perps (main DEX)
    state = hl_info({'type': 'clearinghouseState', 'user': ADDRESS})
    margin = state.get('marginSummary', {})
    result['perp']['margin'] = {
        'accountValue': float(margin.get('accountValue', 0)),
        'totalMarginUsed': float(margin.get('totalMarginUsed', 0)),
        'totalNtlPos': float(margin.get('totalNtlPos', 0)),
    }
    result['perp']['positions'] = []
    for p in state.get('assetPositions', []):
        pos = p.get('position', {})
        result['perp']['positions'].append({
            'coin': pos.get('coin'),
            'side': 'LONG' if float(pos.get('szi', 0)) > 0 else 'SHORT',
            'size': float(pos.get('szi', 0)),
            'entryPx': float(pos.get('entryPx', 0)) if pos.get('entryPx') else 0,
            'uPnL': float(pos.get('unrealizedPnl', 0)),
            'leverage': pos.get('leverage', {}),
        })

    # 2. Spot / HIP-1 balances
    spot_state = hl_info({'type': 'spotClearinghouseState', 'user': ADDRESS})
    mids = hl_info({'type': 'allMids'})
    result['spot']['balances'] = []
    for b in spot_state.get('balances', []):
        total = float(b.get('total', 0))
        if total == 0:
            continue
        idx = b.get('token')
        entry = float(b.get('entryNtl', 0))
        price = mids.get(f"@{idx}")
        val = total * float(price) if price else None
        result['spot']['balances'].append({
            'coin': b.get('coin'),
            'tokenIdx': idx,
            'total': total,
            'hold': float(b.get('hold', 0)),
            'entryNtl': entry,
            'currentPrice': float(price) if price else None,
            'currentValue': val,
        })

    # 3. All HIP-3 DEXes
    dexes = load_dex_cache() or discover_hip3_dexes()
    for dex in dexes:
        try:
            state = hl_info({'type': 'clearinghouseState', 'user': ADDRESS, 'dex': dex})
            margin = state.get('marginSummary', {})
            positions = state.get('assetPositions', [])
            acct_val = float(margin.get('accountValue', 0))

            dex_mids = {}
            try:
                dex_mids = hl_info({'type': 'allMids', 'dex': dex})
            except Exception:
                pass

            result['hip3'][dex] = {
                'accountValue': acct_val,
                'totalMarginUsed': float(margin.get('totalMarginUsed', 0)),
                'totalNtlPos': float(margin.get('totalNtlPos', 0)),
                'positions': []
            }
            for p in positions:
                pos = p.get('position', {})
                coin = pos.get('coin')
                cur_px = dex_mids.get(coin)
                result['hip3'][dex]['positions'].append({
                    'coin': coin,
                    'side': 'LONG' if float(pos.get('szi', 0)) > 0 else 'SHORT',
                    'size': float(pos.get('szi', 0)),
                    'entryPx': float(pos.get('entryPx', 0)) if pos.get('entryPx') else 0,
                    'uPnL': float(pos.get('unrealizedPnl', 0)),
                    'currentPx': float(cur_px) if cur_px else None,
                    'leverage': pos.get('leverage', {}),
                })
        except Exception as e:
            result['hip3'][dex] = {'error': str(e)}

    return result

def print_report(data):
    print(f"\n{'='*60}")
    print(f"HYPERLIQUID WALLET REPORT")
    print(f"{data['timestamp'][:19]}")
    print(f"Address: {data['address']}")
    print(f"{'='*60}")

    # Perps
    p = data['perp']
    m = p['margin']
    print(f"\n[HYPERLIQUID PERPS]")
    print(f"  Acct Value: ${m['accountValue']:,.2f}  |  Margin: ${m['totalMarginUsed']:,.2f}  |  Ntl: ${m['totalNtlPos']:,.2f}")
    for pos in p['positions']:
        lev = pos['leverage']
        lev_str = f"{lev.get('value','?')}x {lev.get('type','')}" if isinstance(lev, dict) else str(lev)
        print(f"  {pos['coin']:<15} {pos['side']:<6} size={pos['size']:<12} entry=${pos['entryPx']:<12,.4f} uPnL=${pos['uPnL']:>9,.2f}  {lev_str}")

    # Spot
    print(f"\n[SPOT / HIP-1 BALANCES]")
    sig_balances = [b for b in data['spot']['balances'] if b['coin'] != 'USDC' and (b['currentValue'] or 0) > 1]
    usdc = next((b for b in data['spot']['balances'] if b['coin'] == 'USDC'), None)
    if usdc:
        print(f"  USDC: ${usdc['total']:,.2f} (${usdc['hold']:,.2f} on hold)")
    for b in sig_balances:
        val_str = f"~${b['currentValue']:,.2f}" if b['currentValue'] else f"entry=${b['entryNtl']:,.2f}"
        print(f"  {b['coin']:<10} {b['total']:<20.6f} {val_str}")

    # HIP-3
    print(f"\n[HIP-3 DEX POSITIONS]")
    for dex, dex_data in data['hip3'].items():
        if 'error' in dex_data:
            continue
        positions = dex_data.get('positions', [])
        print(f"\n  DEX: {dex.upper()} | Acct: ${dex_data['accountValue']:,.2f} | Ntl: ${dex_data['totalNtlPos']:,.2f}")
        if not positions:
            print(f"    (no open positions)")
        for pos in positions:
            cur_str = f"cur=${pos['currentPx']:,.3f}" if pos['currentPx'] else ""
            lev = pos['leverage']
            lev_str = f"{lev.get('value','?')}x {lev.get('type','')}" if isinstance(lev, dict) else str(lev)
            print(f"    {pos['coin']:<18} {pos['side']:<6} size={pos['size']:<10} entry=${pos['entryPx']:<10,.3f} {cur_str:<18} uPnL=${pos['uPnL']:>9,.2f}  {lev_str}")

    # Total PnL summary
    total_pnl = sum(p['uPnL'] for p in data['perp']['positions'])
    for dex_data in data['hip3'].values():
        if 'positions' in dex_data:
            total_pnl += sum(p['uPnL'] for p in dex_data['positions'])
    print(f"\n{'='*60}")
    print(f"TOTAL UNREALIZED PnL: ${total_pnl:,.2f}")
    print(f"{'='*60}\n")

if __name__ == '__main__':
    args = sys.argv[1:]

    if '--dexes' in args:
        print("Rediscovering HIP-3 DEX instances...")
        dexes = discover_hip3_dexes()
        print(f"Found: {list(dexes.keys())}")
        sys.exit(0)

    data = get_all_positions()

    if '--json' in args:
        print(json.dumps(data, indent=2))
    else:
        print_report(data)
