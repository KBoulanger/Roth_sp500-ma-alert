import contextlib
from copy import deepcopy
from datetime import date
from html import unescape
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import exchange_calendars as xc
import pandas as pd
import household_policy as hp
import joint_runtime as rt
import send_spy_ma_telegram as bot
import short_report as sr

ROOT=Path(__file__).parent
CAL=xc.get_calendar('XNYS')

def values(top=50, tq=40, up=10, on='2027-02-01'):
    return {'as_of':on,'accounts':{'1324':{'Top-7':top*1000,'TQQQ':tq*1000,'UPRO':0},
        '1514':{'Top-7':0,'TQQQ':0,'UPRO':up*1000},
        '7217':{'Top-7':30000,'TQQQ':45000,'UPRO':0},
        '6134':{'Top-7':10000,'TQQQ':15000,'UPRO':0}}}

def future_bundle(on='2026-11-30', fired=False):
    b=rt.load_data_bundle(ROOT/'tests/fixtures/entry.json.gz')
    for f in list(b['prices'].values())+[b['basket'],b['nasdaq']]:
        for session in CAL.sessions_in_range(str(f.index[-1].date()+pd.Timedelta(days=1)),on):
            f.loc[pd.Timestamp(session.date())]=f.iloc[-1]
    if fired:
        import numpy as np
        f=b['basket'];base=pd.Timestamp(b['basket_config']['baseline_date']);ix=f.index[f.index>=base]
        n=len(ix);path=np.r_[np.linspace(1,1.8,n//2),np.linspace(1.8,1.05,n-n//2)]
        for h in b['basket_config']['holdings']:f.loc[ix,h['ticker']]=h['baseline_close']*path
    b['clock']=on+'T18:30:00-05:00'
    return b

def run_bundle(b, facts=None, state=None):
    with patch.object(bot,'send_telegram') as send,patch.object(bot,'save_state') as save,contextlib.redirect_stdout(io.StringIO()):
        out=bot.main(pd.Timestamp(b['clock']).to_pydatetime(),dry_run=True,persist=False,
                     data_bundle=b,facts_override=facts or b['facts'],state_override=state or {})
    send.assert_not_called();save.assert_not_called()
    return out

# The 30 Nov 2026 plan for the MU loss lots, before the actual 28 Dec sale was recorded in the seed.
MU_PLAN=[dict(symbol='MU',start='2026-12-28',end='2026-12-31',taxable=True,account_last4='1324')]

class HouseholdTests(unittest.TestCase):
    def test_seed_after_the_28_dec_2026_rotation(self):
        f=rt.load_facts()
        self.assertEqual(f['top7_reset_completed'],'2026-12-28')
        self.assertTrue(hp.check_day('2027-01-04',CAL,f['top7_reset_completed']))
        for d in ['2026-12-28','2026-12-31','2027-01-27']:
            self.assertEqual(hp.purchase_blocks('MU',d,f)[0]['safe_date'],'2027-01-28')
        self.assertFalse(hp.purchase_blocks('MU','2027-01-28',f))
        text=' '.join(hp.policy_watch(f,'2026-12-31'))
        self.assertIn('No MU buys in Roths/HSA until 2027-01-28 (HSA holds DRAM as MU stand-in).',text)
        self.assertNotIn('confirm actual sale dates',text)
        # Every basket stock except MU can be bought in a Roth now.
        self.assertEqual(rt.top7_buy_warnings('Roth',['SNDK','DELL','PANW'],'2026-12-31',f),[])
        self.assertIn('2027-01-28',' '.join(rt.top7_buy_warnings('Roth',['MU'],'2026-12-31',f)))
        self.assertIn('2027-01-28',' '.join(rt.top7_buy_warnings('Roth',['LRCX'],'2026-12-31',f)))
        u=f['sleeves']['UPRO'];self.assertEqual((u['brokerage']['holding'],u['roth']['holding']),('UPRO','USFR'))
        self.assertAlmostEqual(u['brokerage']['tax_cost_per_share'],125.4561)
        # A DELL/PANW loss lot cannot be sold within 30 days of the Roths' 28 Dec buys.
        self.assertIn('2027-01-28',hp.sale_guard(dict(symbol='DELL',date='2027-01-04',taxable=True,gain=-1),f))

    def test_split_absorption_and_safe_date(self):
        f=rt.load_facts()
        self.assertTrue(rt.top7_buy_warnings('HSA',['SNDK'],'2026-11-30',f,taxable=False))
        self.assertEqual(rt.top7_buy_warnings('HSA',['SNDK'],'2026-12-01',f,taxable=False),[])
        self.assertEqual(f['taxable_loss_sales'][-1]['quantity'],17.041)

    def test_insufficient_replacement_still_blocks(self):
        f=rt.load_facts();f['taxable_replacement_buys'][0]['quantity']=136.32
        self.assertIn("don't buy SNDK",' '.join(rt.top7_buy_warnings('Roth',['SNDK'],'2026-12-01',f)))
        f['taxable_replacement_buys'][0]['quantity']=136.328
        self.assertEqual(rt.top7_buy_warnings('Roth',['SNDK'],'2026-12-01',f),[])

    def test_no_reuse_of_replacement_shares(self):
        f=rt.load_facts();loss=deepcopy(f['taxable_loss_sales'][-1]);loss['date']='2026-11-19';loss['quantity']=1
        f['taxable_loss_sales'].append(loss)
        out=hp.unabsorbed_losses(f,'2026-12-01')
        self.assertEqual([x['date'] for x in out if x['symbol']=='SNDK'],['2026-11-19'])

    def test_non_taxable_or_late_replacement_does_not_absorb(self):
        f=rt.load_facts()
        for field,value in [('taxable',False),('date','2026-12-20')]:
            bad=deepcopy(f);bad['taxable_replacement_buys'][0][field]=value
            self.assertTrue(any(x['symbol']=='SNDK' for x in hp.unabsorbed_losses(bad,'2026-12-21')))

    def test_planned_boundaries_and_end_range(self):
        f=rt.load_facts();f['planned_loss_sales']=deepcopy(MU_PLAN)
        self.assertFalse(hp.purchase_blocks('MU','2026-11-27',f))
        for d in ['2026-11-28','2026-12-01','2027-01-30']:
            self.assertEqual(hp.purchase_blocks('MU',d,f)[0]['safe_date'],'2027-01-31')
        self.assertFalse(hp.purchase_blocks('MU','2027-01-31',f))
        self.assertIn('DRAM',' '.join(rt.top7_buy_warnings('HSA',['MU'],'2026-12-01',f)))
        self.assertEqual(rt.top7_buy_warnings('Brokerage',['MU'],'2026-12-01',f,taxable=True),[])

    def test_rule1_rule3_boundaries_and_gain_counterexample(self):
        f={'retirement_purchases':[{'symbol':'MU','date':'2026-12-01','account_last4':'7217'}]}
        sale={'symbol':'MU','date':'2026-12-31','taxable':True,'gain':-1}
        self.assertIn('2027-01-01',hp.sale_guard(sale,f,'3'))
        self.assertIn('Rule 1',hp.sale_guard(sale,f,'1'))
        self.assertIsNone(hp.sale_guard(dict(sale,date='2027-01-01'),f))
        self.assertIsNone(hp.sale_guard(dict(sale,gain=1),f))
        self.assertIsNone(hp.sale_guard(dict(sale,gain=None),f))
        f['retirement_purchases'][0]['household']=False
        self.assertIsNone(hp.sale_guard(sale,f))

    def test_first_trading_day_and_january_reset(self):
        self.assertTrue(hp.check_day('2026-12-01',CAL))
        self.assertFalse(hp.check_day('2026-12-02',CAL))
        self.assertTrue(hp.check_day('2027-02-01',CAL))
        self.assertFalse(hp.check_day('2027-01-04',CAL))
        self.assertTrue(hp.check_day('2027-01-04',CAL,'2026-12-24'))
        self.assertFalse(hp.check_day('2027-01-04',CAL,'2027-01-05'))
        self.assertTrue(hp.check_day('2027-01-05',CAL,'2027-01-05'))

    def test_december_preview_no_rebalance_trade(self):
        f={'household_values':values(70,20,10,'2026-12-01')}
        text='\n'.join(hp.rebalance_lines(f,'2026-12-01',CAL))
        self.assertIn('go-live 22–24 Dec — no rebalance trades before then',text)
        self.assertIn('Top-7 70.0%/50%',text)
        self.assertNotIn('REBALANCE:',text)
        self.assertNotIn('move ~$',text)

    def test_hsa_offset_and_no_false_breach(self):
        f={'household_values':values()}
        text='\n'.join(hp.rebalance_lines(f,'2027-02-01',CAL,{'HSA':{'Top-7':20000}}))
        self.assertIn('Rebalance check: all within bands',text)
        self.assertNotIn('HSA value not provided',text)
        self.assertIn('$220,000',text)

    def test_band_edges_are_inclusive(self):
        for v in [(60,32,8),(40,48,12)]:
            text='\n'.join(hp.rebalance_lines({'household_values':values(*v)},'2027-02-01',CAL))
            self.assertNotIn('REBALANCE: Taxable',text)

    def test_breach_to_full_target_and_two_recipients(self):
        text='\n'.join(hp.rebalance_lines({'household_values':values(70,25,5)},'2027-02-01',CAL))
        self.assertIn('Top-7 70.0% (band 40%–60%)',text)
        self.assertIn('move ~$15,000 from Top-7 to TQQQ',text)
        self.assertIn('move ~$5,000 from Top-7 to UPRO',text)
        self.assertIn('Rules 1 and 3',text)

    def test_rule1_blocks_rebalance_sale(self):
        f={'household_values':values(70,25,5),'retirement_purchases':[dict(symbol='MU',date='2027-01-15')],
           'rebalance_sales':[dict(symbol='MU',date='2027-02-01',taxable=True,gain=-1)]}
        text='\n'.join(hp.rebalance_lines(f,'2027-02-01',CAL))
        self.assertIn('blocked: Rule 1: MU loss lot — wait to day 31 (2027-02-15)',text)
        self.assertNotIn('move ~$',text)

    def test_missing_and_stale_values_never_invent_amounts(self):
        for f in [{},{'household_values':values(on='2027-01-29')}]:
            text='\n'.join(hp.rebalance_lines(f,'2027-02-01',CAL))
            self.assertIn('HSA value not provided — Roth group check uses Robinhood Roths only',text)
            self.assertNotIn('move ~$',text)
            self.assertNotIn('all within bands',text)
        self.assertEqual(hp.rebalance_lines({},'2027-02-02',CAL),[])

    def test_invalid_values_and_hsa_leverage_rejected(self):
        for bad in [float('nan'),-1]:
            f=values();f['accounts']['1324']['Top-7']=bad
            with self.assertRaises(ValueError):hp.rebalance_lines({'household_values':f},'2027-02-01',CAL)
        with self.assertRaises(ValueError):hp.rebalance_lines({'household_values':values()},'2027-02-01',CAL,{'HSA':{'Top-7':100,'TQQQ':1}})

    def test_outside_accounts_excluded_and_merged_account_supported(self):
        f=values();f['accounts']['8298']={'Top-7':10000000}
        f['accounts']['9577']={'Top-7':1000,'TQQQ':0,'UPRO':0}
        text='\n'.join(hp.rebalance_lines({'household_values':f},'2027-02-01',CAL))
        self.assertIn('$201,000',text)

    def test_ratchet_exception_and_2027_reenabled(self):
        self.assertTrue(hp.ratchet_applies('2026-11-27',2026))
        self.assertFalse(hp.ratchet_applies('2026-11-30',2026))
        self.assertTrue(hp.ratchet_applies('2026-12-22',2027))
        self.assertTrue(hp.ratchet_applies('2027-01-04',2027))
        b=future_bundle(fired=True)
        out=run_bundle(b,state={'top7_roth':{'state':'defensive','position':'SP500','ratchet_fired':True}})
        self.assertEqual(out['state']['top7_roth']['signal_position'],'TOP-7 STOCKS')
        self.assertFalse(out['state']['top7_roth']['ratchet_locked'])
        self.assertIsNone(out['state']['top7_roth']['ratchet_fired'])
        self.assertNotIn('buy TOP-7 STOCKS',out['short_text'])
        self.assertNotIn('FIRED',out['text'])

    def test_2027_basket_config_allowed_only_from_rotation_window(self):
        cfg=json.loads((ROOT/'top7_basket.json').read_text());cfg['year']=2027
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'basket.json';p.write_text(json.dumps(cfg))
            self.assertIsNone(bot.load_basket_config(p,pd.Timestamp('2026-12-21'))[0])
            self.assertIsNotNone(bot.load_basket_config(p,pd.Timestamp('2026-12-22'))[0])

    def test_watch_and_holdings_names_in_shared_bot(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves'];f['planned_loss_sales']=deepcopy(MU_PLAN)
        out=run_bundle(b,f)
        self.assertIn('No MU buys in Roths/HSA until 2027-01-31',unescape(out['short_text']))
        self.assertIn('No TQQQ/QLD buys',out['short_text'])
        self.assertNotIn('buy QLD',out['short_text'])
        self.assertIn('else → VTI',unescape(out['text']))
        self.assertIn('else → VOO',unescape(out['text']))

    def test_moc_guard_blocks_blanket_top7_loss_sale(self):
        f={'retirement_purchases':[dict(symbol='MU',date='2026-12-01')],
           'top7_sale_lots':[dict(symbol='MU',taxable=True,gain=-1)]}
        order=dict(account='Brokerage',sell='TOP-7 STOCKS',buy='VTI',sleeve='Top-7')
        text='\n'.join(rt.render_moc_orders([order],f,'2026-12-15','15:50'))
        self.assertIn('wait to day 31 (2027-01-01)',text)
        self.assertNotIn('sell TOP-7 STOCKS',text)

    def test_absorption_evidence_survives_cache_and_merge(self):
        f=rt.load_facts();cached=rt.cached_observed_facts(f)
        self.assertEqual(cached['taxable_loss_sales'][-1]['quantity'],17.041)
        self.assertEqual(rt.top7_buy_warnings('Roth',['SNDK'],'2026-12-01',rt.merge_observed_facts(f,cached)),[])

    def test_no_new_roth_upro_allocation(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        out=run_bundle(b,f)
        self.assertTrue(out['joint']['UPRO']['model_accounts']['R']['dormant_sleeve'])
        self.assertNotIn('Roth (UPRO plan): sell USFR, buy SSO',out['short_text'])
        self.assertEqual(out['joint']['UPRO']['model_accounts']['B']['holding'],'UPRO')

    def test_exempt_ratchet_does_not_require_basket_prices(self):
        b=future_bundle();b['basket']=b['basket'].iloc[:0]
        out=run_bundle(b)
        self.assertEqual(out['state']['top7_roth']['signal_position'],'TOP-7 STOCKS')
        self.assertIn('big-year watch not checked',out['short_text'])

    def test_sch_wash_hold_is_not_mislabeled_as_nasdaq_data(self):
        text=sr.build_short_report({'date':'2026-12-01','top7':[{'label':'Top-7 (Brok)',
             'guarded':True,'guard_reason':'Rule 3: MU loss lot'}], 'household_watch':['Rule 3: wait to day 31 (2027-01-01)']})
        self.assertNotIn('final Nasdaq',text)
        self.assertIn('Rule 3',text)

    def test_repeated_cli_loss_retains_absorption_evidence(self):
        f=rt.load_facts(extra_losses=['SNDK@2026-11-18@-10964.67@Kyle_brokerage'])
        self.assertEqual(len([x for x in f['taxable_loss_sales'] if x['symbol']=='SNDK']),1)
        self.assertEqual(rt.top7_buy_warnings('HSA',['SNDK'],'2026-12-01',f),[])

    def test_december_preview_reaches_shared_bot(self):
        b=future_bundle('2026-12-01');f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        f['household_values']=values(70,25,5,'2026-12-01')
        text=unescape(run_bundle(b,f)['short_text'])
        self.assertIn('go-live 22–24 Dec — no rebalance trades before then',text)
        self.assertIn('Top-7 70.0%/50%',text)
        self.assertNotIn('REBALANCE:',text)

    def test_review_monitor_requires_offline_fixture(self):
        import subprocess,sys
        p=subprocess.run([sys.executable,str(ROOT/'monitor/monitor.py'),'--repo',str(ROOT),
            '--review-manifest',str(ROOT/'monitor/review_manifest.json')],capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertIn('offline only',p.stderr)

    def test_session_values_not_cached_as_future_balances(self):
        f=rt.load_facts();f['household_values']=values();f['rebalance_sales']=[dict(symbol='MU',gain=-1)]
        out=rt.cached_observed_facts(f)
        self.assertNotIn('household_values',out)
        self.assertNotIn('rebalance_sales',out)
        text='\n'.join(hp.rebalance_lines({'household_values':values()},'2027-02-01',CAL,{'Kyle HSA':{'Top-7':20000}}))
        self.assertNotIn('HSA value not provided',text)

    def test_actual_later_loss_extends_planned_block(self):
        f=rt.load_facts();f['taxable_loss_sales'].append(dict(symbol='MU',date='2027-01-10',gain=-1,taxable=True))
        text=' '.join(rt.top7_buy_warnings('Roth',['MU'],'2027-01-15',f))
        self.assertIn('before 2027-02-10',text)
        self.assertIn('2027-02-10',' '.join(hp.policy_watch(f,'2027-01-15')))

    def test_exception_does_not_reset_later_circuit_breaker_hold(self):
        b=future_bundle();state={'top7_roth':{'state':'defensive','position':'IEF','ratchet_fired':None,'ratchet_locked':False}}
        out=run_bundle(b,state=state)
        self.assertEqual(out['state']['top7_roth']['actual_position'],'IEF')
        self.assertEqual(out['state']['top7_roth']['pending_order']['sell'],'IEF')

    def test_rule3_exit_guard_reaches_both_order_outputs(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        f['top7_sale_lots']=[dict(symbol='MU',taxable=True,gain=-1)]
        f['retirement_purchases'].append(dict(symbol='MU',date='2026-11-20'))
        original=bot.walk_dasym_state
        def defensive(*a,**k):
            out=original(*a,**k);out.update(state='defensive',last_transition_date=pd.Timestamp('2026-11-30'),last_transition_reason='vol path');return out
        with patch.object(bot,'walk_dasym_state',side_effect=defensive):
            out=run_bundle(b,f,state={'top7_brok':{'state':'invested','position':'TOP-7 STOCKS'}})
        self.assertIn('wait to day 31 (2026-12-21)',out['short_text'])
        self.assertFalse(any(o['account']=='Brokerage' and o['sleeve']=='Top-7' for o in out['moc_orders']))
        self.assertNotIn('Top-7 (Brok): sell TOP-7 STOCKS',out['short_text'])
        self.assertIn('WASH-SALE HOLD',out['text'])

    def test_unrepinned_candidate_cannot_run_live(self):
        import subprocess,sys
        p=subprocess.run([sys.executable,str(ROOT/'monitor/monitor.py')],capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertIn('requires Claude merge/re-pin',p.stderr)

    def test_export_maps_voo_tqqq_and_defensive_sleeves(self):
        export={'fetched_at':'2026-12-02T01:10:00Z','plan_values_complete':True,
            'accounts':[{'account_last4':'1514'},{'account_last4':'7217'}],
            'positions':[dict(account_last4='1514',symbol='VOO',market_value=5000),
                         dict(account_last4='1514',symbol='TQQQ',market_value=40000),
                         dict(account_last4='7217',symbol='VOO',market_value=30000),
                         dict(account_last4='7217',symbol='USFR',sleeve='TQQQ',market_value=20000)],
            'plan_cash_values':{a:{s:0 for s in hp.SLEEVES} for a in ('1514','7217')}}
        out=hp.values_from_export(export,[])
        self.assertEqual(out['as_of'],'2026-12-01')
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'export.json';p.write_text(json.dumps(export))
            self.assertEqual(rt.load_facts(export_file=p)['household_values'],out)
        self.assertEqual(out['accounts']['1514'],{'Top-7':0,'TQQQ':40000,'UPRO':5000})
        self.assertEqual(out['accounts']['7217'],{'Top-7':30000,'TQQQ':20000,'UPRO':0})
        export['positions'][-1].pop('sleeve')
        with self.assertRaisesRegex(ValueError,'explicit sleeve'):hp.values_from_export(export,[])

    def test_incomplete_export_and_unknown_market_values_stay_unknown(self):
        self.assertIsNone(hp.values_from_export({'positions':[]},[]))
        export={'fetched_at':'2026-12-01','plan_values_complete':True,'accounts':[{'account_last4':'1514'}],
                'positions':[dict(account_last4='1514',symbol='VOO',quantity=1,average_buy_price=500)]}
        with self.assertRaisesRegex(ValueError,'market_value'):hp.values_from_export(export,[])

    def test_rebalance_move_precedes_watch_and_has_review_heading(self):
        text=sr.build_short_report({'date':'2027-02-01','extra_notes':['REBALANCE: Taxable move ~$20,000'],
                                   'household_watch':['a later warning']})
        self.assertIn('REBALANCE REVIEW.',text)
        self.assertLess(text.index('REBALANCE: Taxable'),text.index('WATCH:'))
        self.assertNotIn('NO TRADES',text)

    def test_taxable_guard_does_not_block_roth_group_transfer(self):
        v=values(70,25,5);v['accounts']['7217']={'Top-7':60000,'TQQQ':15000,'UPRO':0}
        f={'household_values':v,'retirement_purchases':[dict(symbol='MU',date='2027-01-15')],
           'rebalance_sales':[dict(symbol='MU',date='2027-02-01',taxable=True,gain=-1)]}
        text='\n'.join(hp.rebalance_lines(f,'2027-02-01',CAL))
        roth=next(x for x in text.splitlines() if x.startswith('REBALANCE: Roth group'))
        self.assertIn('move ~$',roth);self.assertNotIn('blocked:',roth)

    def test_unused_sale_lots_do_not_guard_invested_top7(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        f['top7_sale_lots']=[dict(symbol='MU',taxable=True,gain=-1)]
        f['retirement_purchases'].append(dict(symbol='MU',date='2026-11-20'))
        out=run_bundle(b,f,state={'top7_brok':{'state':'invested','position':'TOP-7 STOCKS'}})
        self.assertNotIn('data_guarded',out['state']['top7_brok'])
        self.assertNotIn('wait to day 31',out['short_text'])

    def test_katelyn_owner_hold_exception_survives_off_signal(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        for column in ('Close','RawClose'):b['prices']['QQQ'].loc[b['prices']['QQQ'].index[-6:],column]*=.5
        out=run_bundle(b,f)
        self.assertEqual(out['joint']['TQQQ']['observed']['brokerage']['holding'],'TQQQ')
        self.assertIn('B',out['joint']['TQQQ']['holding_exceptions'])
        self.assertIn('keeps 215.69 TQQQ',out['short_text'])
        self.assertNotIn('Brokerage (TQQQ plan): sell TQQQ',out['short_text'])
        self.assertNotIn('Brokerage (TQQQ plan): record shows',out['short_text'])
        self.assertIn('deliberate owner exception',out['text'])

    def test_newer_confirmed_sale_is_not_replaced_by_old_exception_holding(self):
        b=future_bundle();f=rt.load_facts();f['sleeves']=b['facts']['sleeves']
        f['sleeves']['TQQQ']['as_of']='2026-11-30'
        out=run_bundle(b,f)
        self.assertNotIn('B',out['joint']['TQQQ'].get('holding_exceptions',{}))
        self.assertEqual(out['joint']['TQQQ']['observed']['brokerage']['holding'],'USFR')
        self.assertNotIn('keeps 215.69 TQQQ',out['short_text'])

    def test_hold_exception_does_not_change_historical_trades(self):
        from test_short_report import result
        model=result(b='USFR',obs_b='TQQQ',events=['B'])
        trades,_=sr._lev_trades('TQQQ',model,set())
        self.assertTrue(any('sell TQQQ' in line for line in trades))
        model['holding_exceptions']={'B':{'symbol':'TQQQ'}}
        trades,checks=sr._lev_trades('TQQQ',model,set())
        self.assertEqual((trades,checks),([],[]))

    def test_legacy_pending_index_names_migrate_without_fund_swap(self):
        b=future_bundle();state={'top7_brok':{'state':'defensive','position':'TOP-7 STOCKS',
            'pending_order':{'sell':'TOP-7 STOCKS','buy':'SP500','signal_date':'2026-11-27'}}}
        out=run_bundle(b,state=state)
        self.assertEqual(out['state']['top7_brok']['actual_position'],'VTI')
        self.assertNotIn('sell SP500',out['short_text'])
        self.assertEqual(state['top7_brok']['pending_order']['buy'],'SP500')  # caller data not mutated

    def test_old_empty_substitute_state_keeps_owner_dram_choice(self):
        b=future_bundle();f=rt.load_facts()
        with patch.object(bot,'load_facts',return_value=f),patch.object(bot,'send_telegram'),patch.object(bot,'save_state'),contextlib.redirect_stdout(io.StringIO()):
            out=bot.main(pd.Timestamp(b['clock']).to_pydatetime(),dry_run=True,persist=False,
                data_bundle=b,state_override={'substitutes':{}})
        self.assertEqual(out['facts']['substitutes']['MU'],'DRAM')

    def test_short_order_precedes_watch(self):
        text=sr.build_short_report({'date':'2026-12-01','top7':[{'label':'Top-7 (Roth)','pending':{'sell':'VOO','buy':'TOP-7 STOCKS'}}],
             'household_watch':['No MU buys in Roths/HSA until 2027-01-31']})
        self.assertLess(text.index('sell VOO'),text.index('WATCH:'))

if __name__=='__main__':unittest.main()
