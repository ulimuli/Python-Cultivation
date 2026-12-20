"""Sequential paired regional-market diagnostic for partial resident Gu meals.

This retains all economic updates for each market and checks complete ledgers.
It does not include world caravans/missions and cannot certify a world speedup.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine',default=str(ROOT))
    parser.add_argument('--markets',type=int,default=100)
    parser.add_argument('--days',type=int,default=21)
    parser.add_argument('--repeat',type=int,default=3)
    parser.add_argument('--output',default='performance_results/native_gu_feed_paired_100.json')
    args=parser.parse_args()
    if args.markets<1 or args.days<19 or args.repeat<1:
        parser.error('Use positive markets/repeats and at least 19 days.')
    engine=Path(args.engine).resolve()
    sys.path.insert(0,str(engine))
    import economy
    from benchmark_redesign import fingerprint,write_json
    from test_feeding_quotes import ledger
    from test_native_market_flow import world
    native=economy._native
    if native is None or not hasattr(native,'resident_gu_feed'):
        raise RuntimeError('Build the optional native simulation module first.')
    kernel=native.resident_gu_feed
    report=dict(component='Complete regional market updates with partial Gu meals',
        note='This excludes caravans, world missions and UI; it is not the whole-world 30x gate.',
        options=vars(args),fingerprint=fingerprint(engine),runs=[])
    output=Path(args.output)
    for trial in range(1,args.repeat+1):
        order=(False,True) if trial%2 else (True,False)
        for enabled in order:
            began=time.perf_counter()
            markets=[world(1_000_000+i*7871) for i in range(args.markets)]
            preparation=(time.perf_counter()-began)*1000
            samples=[]
            calls=0
            def observed(*values):
                nonlocal calls
                calls+=1
                return kernel(*values)
            # Counting one direct ingress call is identical in both enabled
            # trials; the reference avoids the added callable entirely.
            with patch.object(native,'resident_gu_feed',observed if enabled else None):
                for day in range(1,args.days+1):
                    began=time.perf_counter()
                    for market in markets:
                        market.advance(day*economy.DAY)
                    samples.append((time.perf_counter()-began)*1000)
            digest=hashlib.sha256()
            for market in markets:
                digest.update(json.dumps(ledger(market),sort_keys=True,
                    separators=(',',':'),allow_nan=False).encode())
            row=dict(trial=trial,enabled=enabled,prepare_ms=preparation,
                market_days_ms=samples,partial_native_calls=calls,
                shortage_mean_ms=statistics.mean(samples[14:19]),
                shortage_median_ms=statistics.median(samples[14:19]),
                first_shortage_day_ms=samples[14],
                warmed_shortage_mean_ms=statistics.mean(samples[15:19]),
                canonical_sha256=digest.hexdigest())
            report['runs'].append(row)
            write_json(output,report)
            print(json.dumps({key:row[key] for key in ('trial','enabled','shortage_mean_ms',
                'shortage_median_ms','partial_native_calls','canonical_sha256')}),flush=True)
            del markets
            gc.collect()
    enabled=[row for row in report['runs'] if row['enabled']]
    reference=[row for row in report['runs'] if not row['enabled']]
    report['canonical_match']=len({row['canonical_sha256'] for row in report['runs']})==1
    report['shortage_reference_median_ms']=statistics.median(row['shortage_mean_ms'] for row in reference)
    report['shortage_native_median_ms']=statistics.median(row['shortage_mean_ms'] for row in enabled)
    report['shortage_speedup']=report['shortage_reference_median_ms']/report['shortage_native_median_ms']
    report['warmed_shortage_reference_ms']=statistics.median(row['warmed_shortage_mean_ms'] for row in reference)
    report['warmed_shortage_native_ms']=statistics.median(row['warmed_shortage_mean_ms'] for row in enabled)
    report['warmed_shortage_speedup']=report['warmed_shortage_reference_ms']/report['warmed_shortage_native_ms']
    report['fingerprint_after']=fingerprint(engine)
    report['source_stable']=report['fingerprint']==report['fingerprint_after']
    report['completed']=True
    write_json(output,report)
    print(json.dumps({key:report[key] for key in ('canonical_match','source_stable','shortage_speedup')}),flush=True)
    if not report['canonical_match']:
        raise SystemExit('Native Gu feeding changed the regional market ledgers.')


if __name__=='__main__':
    main()
