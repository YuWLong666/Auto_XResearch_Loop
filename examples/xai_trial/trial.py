"""Frozen two-score black box, entirely synthetic, standard library CPU."""
import argparse
import hashlib
import json
import math
import random
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parent
N = 256
B = 32

def sigmoid(logit):
    return 1 / (1 + math.exp(-logit))

def generator(seed, p):
    rng = random.Random(seed)
    for _ in range(N):
        x = rng.choice([-1, 1])
        q = x if rng.random() < p else -x
        z = rng.uniform(-1, 1)
        y = int(rng.random() < sigmoid(2 * x + z + 1.5 * x * z))
        yield x, q, z, y

def score(x, q, z):
    return sigmoid(.35 * x + 2 * q + z + 1.5 * x * z)

def summary(vals):
    avg = mean(vals)
    delta = 2.03951 * stdev(vals) / math.sqrt(len(vals))
    return dict(estimate=round(avg, 7), lower=round(avg-delta, 7), upper=round(avg+delta, 7))

def estimate(p, first_seed, adaptive=False):
    observations = []
    counts = dict(tied=0, improved=0, worsened=0)
    for rep in range(B):
        calibration = list(generator(first_seed+2*rep, p))
        marginal = mean(q==1 for _,q,_,_ in calibration)
        conditional = {v: mean(q==1 for x,q,_,_ in calibration if x==v) for v in (-1,1)}
        vals = []
        for x,q,z,y in generator(first_seed+2*rep+1,p):
            neg = score(x,-1,z)
            pos = score(x,1,z)
            factual = pos if q==1 else neg
            robust = .5*(neg+pos)
            lp = (pos-y)**2
            ln = (neg-y)**2
            base_loss = (factual-y)**2
            def impact(prob):
                return prob*lp+(1-prob)*ln-base_loss
            oracle = impact(p if x==1 else 1-p)
            mfi = impact(marginal)
            cfi = impact(conditional[x])
            shift = (int((robust>=.5)==y) - int((factual>=.5)==y))
            counts[{0:'tied',1:'improved',-1:'worsened'}[shift]] += 1
            vals.append(dict(marginal=mfi,conditional=cfi,oracle=oracle,
                    proxy_neutralized_accuracy_delta=shift,
                    proxy_neutralized_brier_gain=base_loss-(robust-y)**2,
                    base_accuracy=int((factual>=.5)==y)))
        means = {k:mean(row[k] for row in vals) for k in vals[0]}
        means['marginal_error']=abs(means['marginal']-means['oracle'])
        means['conditional_error']=abs(means['conditional']-means['oracle'])
        means['oracle_error_reduction']=means['marginal_error']-means['conditional_error']
        if adaptive:
            calibration_agreement = mean(x==q for x,q,_,_ in calibration)
            selected = 'conditional_error' if abs(calibration_agreement-.5)>.25 else 'marginal_error'
            means['adaptive_error_reduction'] = means['marginal_error'] - means[selected]
        observations.append(means)
    return dict(agreement=p,replicates=B,heldout_units=N*B,
                conditional_vs_marginal= {k:summary([row[k] for row in observations]) for k in observations[0]},
                transition_counts=counts)

def save(folder, name, data):
    (folder / name).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('round',choices=['r1','r2'])
    p.add_argument('--output-dir', required=True, type=Path,
                   help='Directory for the two synthetic result summaries')
    args=p.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.round=='r1':
        ans=estimate(.94,322000)
        save(args.output_dir, 'r1.json', ans)
        print(json.dumps(ans))
    else:
        plan=json.loads((ROOT/'r2_plan.json').read_text())
        first_result = args.output_dir / 'r1.json'
        if not first_result.exists() or hashlib.sha256(first_result.read_bytes()).hexdigest() != plan['r1_sha256']:
            p.error('Run r1 first in this output directory; its result must match the frozen follow-up plan.')
        results = {name:estimate(spec['agreement'],spec['seed'],adaptive=True) for name,spec in plan['environments'].items()}
        save(args.output_dir, 'r2.json', results)
        metrics = ('adaptive_error_reduction', 'oracle_error_reduction',
                   'proxy_neutralized_accuracy_delta', 'proxy_neutralized_brier_gain')
        for environment, result in results.items():
            estimates = result['conditional_vs_marginal']
            print(environment, json.dumps({name: estimates[name] for name in metrics}))
