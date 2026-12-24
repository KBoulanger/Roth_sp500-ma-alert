"""Offline checks for monitor/gap_fill.py: fills only verified, empty, past rows."""
import sys,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).parent/'monitor'))
import gap_fill as g

A,B,C=map(pd.Timestamp,('2026-12-21','2026-12-22','2026-12-23'))
def yahoo(adj=(731.48,734.44),raw=(731.48,734.44),div=(0.,0.)):
    return pd.DataFrame({'Adj Close':adj,'Close':raw,'Dividends':div},index=[A,C])
BARS={('SPY',A):(731.48,731.48),('SPY',B):(728.70,728.70)}

class GapFill(unittest.TestCase):
    def test_finds_interior_gap_only(self):
        self.assertEqual(g.find_gaps(yahoo(),[A,B]),[B])
        self.assertEqual(g.find_gaps(yahoo().iloc[:1],[A,B]),[])  # newest row late: not ours to fill
    def test_blank_row_is_a_gap(self):
        f=yahoo();f.loc[B]=float('nan');self.assertEqual(g.find_gaps(f.sort_index(),[A,B]),[B])
    def test_good_bar(self):
        self.assertEqual(g.verified_bar('SPY',B,yahoo(),BARS,728.68),(728.70,728.70))
    def test_rejects(self):
        for bars,intraday in (({**BARS,('SPY',A):(730.,730.)},728.68),   # sources disagree
                              ({**BARS,('SPY',B):(728.70,726.)},728.68), # dividend or typo
                              ({**BARS,('SPY',B):(782.70,782.70)},728.68), # digits swapped
                              ({('SPY',A):(731.48,731.48)},728.68),       # bar absent
                              (BARS,float('nan'))):
            with self.assertRaises(g.Reject):g.verified_bar('SPY',B,yahoo(),bars,intraday)
    def test_dividend_next_day_uses_earlier_factor(self):
        f=yahoo(adj=(730.,734.44),div=(0.,1.48))
        self.assertAlmostEqual(g.adjustment(f,B),730/731.48)
    def test_unexplained_factor_change_rejected(self):
        with self.assertRaises(g.Reject):g.adjustment(yahoo(adj=(730.,734.44)),B)
    def test_fill_never_overwrites(self):
        f=yahoo();out=g.fill(f,['SPY'],{('SPY',B):(728.7,728.7),('SPY',A):(1.,1.)})
        self.assertEqual(out.loc[A,'Close'],731.48);self.assertEqual(out.loc[B,'Adj Close'],728.7)
        self.assertEqual(list(out.index),[A,B,C])
    def test_fill_multiticker_adjusted(self):
        f=pd.DataFrame([[1.,2.],[3.,4.]],index=[A,C],columns=pd.MultiIndex.from_product([['Close'],['MU','STX']]))
        out=g.fill(f,['MU','STX'],{('MU',B):(9.,8.),('STX',B):(7.,6.)})
        self.assertEqual(out.loc[B].tolist(),[8.,6.])

if __name__=='__main__':unittest.main()
