"""Owner-specified household policy. Pure calculations; never trades or fetches data."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
import json
import math
from pathlib import Path

START = date(2026, 11, 30)
SLEEVES = ('Top-7', 'TQQQ', 'UPRO')
GROUPS = {'Taxable': (('1324', '9577', '1514'), (.5, .4, .1)),
          'Roth group': (('7217', '6134', 'HSA'), (.5, .5, 0))}

def day(value):
    return date.fromisoformat(str(value)[:10])

def active(on):
    return day(on) >= START

def ratchet_applies(on, basket_year):
    # Preserve historical replay before the owner decision. A confirmed 2027
    # basket can begin in late December; the date alone never implies rotation.
    return not (active(on) and int(basket_year) == 2026)

def holding_name(value, retirement):
    return ('VOO' if retirement else 'VTI') if value == 'SP500' else value

def _quantity_at(record, on, splits):
    q = Decimal(str(record['quantity']))
    if not q.is_finite() or q <= 0:
        raise ValueError('Share quantity must be positive and finite')
    for split in sorted(splits, key=lambda s: s['date']):
        if split['symbol'].upper() == record['symbol'].upper() and day(record['date']) < day(split['date']) <= on:
            ratio = Decimal(str(split['ratio']))
            if not ratio.is_finite() or ratio <= 0:
                raise ValueError('Split ratio must be positive and finite')
            q *= ratio
    return q

def unabsorbed_losses(facts, on):
    """Consume each confirmed taxable replacement share once, earliest first.

    Only quantity-bearing loss facts participate; unknown/partial losses remain
    blocked. Tax reporting facts are supplied by the owner, never inferred from
    prices. The loss history itself is retained unchanged.
    """
    on = day(on)
    losses = deepcopy(facts.get('taxable_loss_sales', []))
    buys = sorted([deepcopy(b) for b in facts.get('taxable_replacement_buys', [])
                   if b.get('taxable') is True and day(b['date']) < on], key=lambda b: b['date'])
    splits = facts.get('stock_splits', [])
    remaining = [_quantity_at(b, on, splits) for b in buys]
    out = []
    for loss in sorted(losses, key=lambda x: (x['date'], str(x.get('account_last4', '')))):
        if loss.get('quantity') is None or loss.get('taxable') is not True:
            out.append(loss); continue
        need = _quantity_at(loss, on, splits)
        for i, buy in enumerate(buys):
            if buy['symbol'].upper() == loss['symbol'].upper() and abs((day(buy['date']) - day(loss['date'])).days) <= 30:
                used = min(need, remaining[i]); need -= used; remaining[i] -= used
        if need > Decimal('0.00000001'):
            out.append(loss)
    return out

def purchase_blocks(symbol, on, facts):
    """Inclusive planned-sale [-30,+30] plus explicit owner purchase blocks."""
    on = day(on); out = []
    for sale in facts.get('planned_loss_sales', []):
        if sale.get('taxable') is not True or sale['symbol'].upper() != symbol.upper():
            continue
        first = day(sale.get('start', sale.get('date')))
        last = day(sale.get('end', sale.get('date', sale.get('start'))))
        if last < first:
            raise ValueError('Planned loss-sale range is reversed')
        if first - timedelta(days=30) <= on <= last + timedelta(days=30):
            out.append(dict(sale, safe_date=(last + timedelta(days=31)).isoformat(), planned=True))
    for block in facts.get('retirement_purchase_blocks', []):
        if symbol.upper() in block['symbols'] and day(block['start']) <= on <= day(block['end']):
            out.append(dict(block, safe_date=(day(block['end']) + timedelta(days=1)).isoformat()))
    return out

def sale_guard(sale, facts, rule='3'):
    """Return a wait instruction for an explicitly identified proposed loss lot."""
    gain = sale.get('gain', sale.get('expected_gain'))
    if sale.get('taxable') is not True or gain is None or float(gain) >= 0:
        return None
    on = day(sale['date'])
    buys = [p for p in facts.get('retirement_purchases', [])
            if p.get('household', True) and p.get('account_last4') not in facts.get('separate_retirement_accounts', [])
            and p['symbol'].upper() == sale['symbol'].upper() and 0 <= (on - day(p['date'])).days <= 30]
    if not buys:
        return None
    safe = max(day(p['date']) for p in buys) + timedelta(days=31)
    return f"Rule {rule}: {sale['symbol']} loss lot — wait to day 31 ({safe.isoformat()})."

def policy_watch(facts, on):
    out = []
    symbols = sorted({s['symbol'].upper() for s in facts.get('planned_loss_sales', [])})
    for symbol in symbols:
        blocks = purchase_blocks(symbol, on, facts)
        if blocks:
            recent=[day(x['date'])+timedelta(days=31) for x in unabsorbed_losses(facts,on)
                    if x['symbol'].upper()==symbol and x.get('taxable') is True and 0 <= (day(on)-day(x['date'])).days <= 30]
            safe = max([x['safe_date'] for x in blocks]+[str(d) for d in recent])
            suffix = ' (HSA holds DRAM as MU stand-in)' if symbol == 'MU' else ''
            tail = '' if all(x.get('confirmed') for x in blocks if x.get('planned')) else '; confirm actual sale dates'
            out.append(f"No {symbol} buys in Roths/HSA until {safe}{suffix}{tail}.")
    for block in facts.get('retirement_purchase_blocks', []):
        if day(block['start']) <= day(on) <= day(block['end']):
            out.append(f"No {'/'.join(block['symbols'])} buys in Roths/HSA until {(day(block['end']) + timedelta(days=1)).isoformat()}.")
    for sale in facts.get('top7_rebalance_plan', []):
        if sale.get('side') == 'sell':
            guard = sale_guard(sale, facts, '1' if sale.get('reason') == 'rebalance' else '3')
            if guard: out.append(guard)
    return out

def read_values(path):
    raw = json.loads(Path(path).read_text())
    if not isinstance(raw, dict): raise ValueError('Values input must be an object')
    return raw

def _values(accounts):
    out = {}
    for account, values in accounts.items():
        if account not in {a for ids, _ in GROUPS.values() for a in ids}:
            continue  # outside-plan assets/accounts must never enter totals
        if not isinstance(values, dict) or set(values) != set(SLEEVES):
            raise ValueError('Each included account needs Top-7, TQQQ and UPRO USD values (explicit zero allowed)')
        row = {k: float(v) for k, v in values.items()}
        if any(not math.isfinite(v) or v < 0 for v in row.values()):
            raise ValueError('Sleeve values must be finite, nonnegative USD')
        if account == 'HSA' and (row['TQQQ'] or row['UPRO']):
            raise ValueError('HSA must be entirely Top-7')
        out[account] = row
    return out

def check_day(on, calendar, reset_completed=None):
    on = day(on)
    sessions = calendar.sessions_in_range(str(on.replace(day=1)), str(on))
    if len(sessions) == 0 or day(sessions[-1].date()) != on:
        return False
    if on.month == 1:
        if not reset_completed or day(reset_completed) > on or day(reset_completed) < date(on.year-1,12,22):
            return False
        # Check on the first session of January AFTER the supplied reset date.
        eligible = [s for s in sessions if s.date() >= day(reset_completed)]
        return bool(eligible) and eligible[0].date() == on
    return sessions[0].date() == on

def rebalance_lines(facts, on, calendar, schwab=None):
    if not active(on) or not check_day(on, calendar, facts.get('top7_reset_completed')):
        return []
    raw = facts.get('household_values') or {}
    accounts = _values(raw.get('accounts', {}))
    out = []
    if raw.get('as_of') != str(day(on)):
        out.append('Household values missing/stale — provide same-session sleeve USD values; no rebalance amounts.')
        accounts = {}
    hsa_keys=[k for k in (schwab or {}) if k in ('HSA','Kyle HSA','Kyle HSA (Schwab)')]
    if len(hsa_keys)>1: raise ValueError('Provide the HSA once, under one account name')
    if hsa_keys:
        hsa=dict(schwab[hsa_keys[0]]); hsa.setdefault('TQQQ',0); hsa.setdefault('UPRO',0)
        accounts.update(_values({'HSA': hsa}))
    if 'HSA' not in accounts:
        out.append('HSA value not provided — Roth group check uses Robinhood Roths only')
    preview = day(on) < date(2026, 12, 22)
    if preview: out.append('go-live 22–24 Dec — no rebalance trades before then')
    checked = 0; breached = False; household = {s: 0. for s in SLEEVES}
    for label, (ids, targets) in GROUPS.items():
        required = ('1324', '1514') if label == 'Taxable' else ('7217', '6134')
        if not all(a in accounts for a in required):
            out.append(f'{label}: complete sleeve values not provided; check unavailable.'); continue
        totals = {s: sum(accounts.get(a, {}).get(s, 0.) for a in ids) for s in SLEEVES}
        for s in SLEEVES: household[s] += totals[s]
        total = sum(totals.values())
        if total <= 0:
            out.append(f'{label}: no funded plan value; check unavailable.'); continue
        checked += 1
        weights = [totals[s] / total for s in SLEEVES]
        bad = [i for i, (w, t) in enumerate(zip(weights, targets)) if w < t*.8-1e-10 or w > t*1.2+1e-10]
        if preview:
            out.append(f"{label} holdings/targets: " + ' / '.join(f'{s} {w:.1%}/{t:.0%}' for s,w,t in zip(SLEEVES,weights,targets) if t or w))
        if not bad: continue
        breached = True
        if preview: continue
        delta = {s: totals[s] - t*total for s,t in zip(SLEEVES,targets)}
        # All deltas, not just breached sleeves, return the entire group to target.
        donors = [[s,v] for s,v in delta.items() if v > .005]
        receivers = [[s,-v] for s,v in delta.items() if v < -.005]
        moves = []
        for donor in donors:
            for receiver in receivers:
                amount = min(donor[1], receiver[1])
                if amount > .005:
                    moves.append(f'move ~${amount:,.0f} from {donor[0]} to {receiver[0]}')
                    donor[1] -= amount; receiver[1] -= amount
        bands = '; '.join(f'{SLEEVES[i]} {weights[i]:.1%} (band {targets[i]*.8:.0%}–{targets[i]*1.2:.0%})' for i in bad)
        guarded = [sale_guard(s, facts, '1') for s in facts.get('rebalance_sales', [])
                   if label=='Taxable' and day(s['date']) == day(on)]
        guarded = [g for g in guarded if g]
        action = 'blocked: ' + ' '.join(guarded) if guarded else '; '.join(moves)
        out.append(f'REBALANCE: {label} {bands} → {action}; new money first; brokerage sells long-term or loss lots only; Rules 1 and 3. Confirm eligible lots before selling.')
    if checked:
        total = sum(household.values())
        out.append('Household supplied plan total: ' + f'${total:,.0f}; ' + ' / '.join(f'{s} {household[s]/total:.1%}' for s in SLEEVES))
    if checked == 2 and not breached and not preview:
        out.append('Rebalance check: all within bands')
    out.append('Manual: Violet ESA and each of the 7 cousins — check 50/50 separately (40–60 bands).')
    return out


def values_from_export(export, top7_symbols, substitutes=()):
    """Value a declared-complete read-only export; never use average buy prices.

    Optional extension: plan_values_complete=true, position.market_value, explicit
    position.sleeve for shared defensive funds, and per-account plan_cash_values.
    Ordinary spouse exports lack these fields and remain unknown, not zero.
    """
    if export.get('plan_values_complete') is not True:
        return None
    permitted={a for ids,_ in GROUPS.values() for a in ids}
    accounts={str(a['account_last4']):{s:0. for s in SLEEVES}
              for a in export.get('accounts',[]) if str(a['account_last4']) in permitted}
    top7={str(s).upper() for s in top7_symbols}|{str(s).upper() for s in substitutes}|{'SOXX'}
    for p in export.get('positions',[]):
        account=str(p['account_last4']);symbol=p['symbol'].upper()
        if account not in accounts or symbol in {'TSLA','SPCX','MTUM'}:
            continue
        if p.get('quantity') is not None and float(p['quantity'])==0:
            continue
        retirement=account in ('7217','6134','HSA')
        if symbol in ('USFR','IEF'):
            sleeve=p.get('sleeve')
            if sleeve not in SLEEVES:
                raise ValueError(f'{symbol} requires explicit sleeve attribution')
        elif symbol in ('TQQQ','QLD'):sleeve='TQQQ'
        elif symbol in ('UPRO','SSO') or (symbol=='VOO' and account=='1514'):sleeve='UPRO'
        elif symbol in top7 or (symbol=='VOO' and retirement) or (symbol=='VTI' and not retirement):sleeve='Top-7'
        else:raise ValueError(f'{symbol} has no configured plan sleeve')
        if p.get('market_value') is None:
            raise ValueError('Position market_value is required; average purchase price is not market value')
        value=float(p['market_value'])
        if not math.isfinite(value) or value<0:raise ValueError('Invalid position market value')
        accounts[account][sleeve]+=value
    cash=export.get('plan_cash_values')
    if not isinstance(cash,dict) or not all(a in cash for a in accounts):
        raise ValueError('Explicit cash attribution is required for every included account (zero allowed)')
    for a,values in accounts.items():
        row=cash[a]
        if set(row)!=set(SLEEVES):raise ValueError('Cash attribution needs all sleeves')
        for s in SLEEVES:
            v=float(row[s])
            if not math.isfinite(v) or v<0:raise ValueError('Invalid cash value')
            values[s]+=v
    stamp=str(export['fetched_at'])
    if 'T' in stamp:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        parsed=datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if parsed.tzinfo is None:raise ValueError('Export fetched_at needs a timezone')
        asof=parsed.astimezone(ZoneInfo('America/New_York')).date()
    else:
        asof=day(stamp)  # already-normalized ET date from load_facts
    return {'as_of':asof.isoformat(),'accounts':_values(accounts)}
