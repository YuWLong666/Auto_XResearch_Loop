"""v5: capability-aware design, paired estimation and experiment triage. Never dispatch jobs."""
import argparse
import json
import math
import random
import statistics as st
from pathlib import Path

ASSETS=Path(__file__).resolve().parents[1]/'assets'
GOALS={'localization','semantic','mechanism','stability','performance','shortcut','optimization'}
CAPS=set("predictions scores masks gradients activations attention concepts attributes train_split intervene groups paired checkpoints inputs sae weights cost annotators".split())
SCOPE=('train','source_validation','development','simulation')
FIELDS=('project','study','protocol','model','target','scope','unit','seed')
MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_UNIT_DRAWS = 10_000_000
DEFAULT_DRAWS = 3000

def check(condition,message):
    if not condition: raise ValueError(message)

def string(s):
    return isinstance(s,str) and bool(s.strip())
def num(x):
    try:
        return type(x) in (int,float) and math.isfinite(x)
    except OverflowError:
        return False
def integer(x):
    return type(x) is int and x>0
def names(xs):
    return isinstance(xs,list) and all(map(string,xs)) and len(set(xs))==len(xs)

def read_json(path):
    """Read one bounded JSON object. Duplicate keys can change identity or protocol."""
    def unique(fields):
        result={}
        for key,value in fields:
            check(key not in result, 'duplicate JSON key: '+key)
            result[key]=value
        return result
    def finite(value):
        x=float(value)
        check(math.isfinite(x),'nonfinite JSON number')
        return x
    check(path.is_file() and path.stat().st_size <= MAX_INPUT_BYTES, 'expected JSON file up to 2 MiB')
    with path.open('rb') as stream:
        raw=stream.read(MAX_INPUT_BYTES+1)
    check(len(raw)<=MAX_INPUT_BYTES,'JSON input exceeds 2 MiB')
    try:
        result=json.loads(raw.decode('utf8'), object_pairs_hook=unique,
                          parse_constant=finite, parse_float=finite)
    except RecursionError as err:
        raise ValueError('JSON nesting too deep') from err
    check(isinstance(result,dict),'expected JSON object')
    return result

def check_origin(obj, simulation):
    expected='simulation' if simulation else 'observed'
    check(obj.get('kind',expected)==expected,'mixed evidence origins')
    check(obj.get('source_only',True) is True,'inconsistent source boundary')
    for field in ('simulation','is_example'):
        check(obj.get(field,simulation) is simulation,'example marker mismatch')

def check_packet(plan,packet):
    check(isinstance(packet,dict) and 'kind' in packet,'expected evidence packet with kind')
    check(packet.get('identity')==plan['identity'] and type(packet['identity']['seed']) is int,
          'wrong study, model, target, protocol, scope, unit or seed')
    check_origin(packet,plan['simulation'])
    for field in FIELDS:
        if field in packet:
            check(type(packet[field])==type(plan['identity'][field]) and packet[field]==plan['identity'][field],
                  'conflicting duplicate identity: '+field)

def bank():
    rows=json.loads((ASSETS/'xai_methods.json').read_text(encoding='utf8'))
    b={}
    for r in rows:
        check(all(string(r.get(k)) for k in ['id','title','question','metric','control','failure','next','limit']), 'invalid method card')
        check(r['id'] not in b and names(r['steps']) and len(r['steps'])>=3, 'duplicate method or incomplete steps')
        check(integer(r['cost']) and r['cost']<=5,'invalid cost')
        for k,d in [('goals',GOALS),('requires',CAPS)]:
            check(names(r[k]) and r[k] and set(r[k])<=d,'bad '+k+' in '+r['id'])
        b[r['id']]=r
    return b

def automatic_selection(possible, goals, budget):
    """At most 2**7 coverage states, independent of the size of the effort budget."""
    # For each covered subset keep its cheapest solution, then fewest cards, then IDs.
    choices={frozenset(): (0,0,())}
    for method in possible:
        useful=set(method['goals']).intersection(goals)
        for covered,(spent,count,ids) in list(choices.items()):
            total=spent+method['cost']
            if total>budget or useful<=covered:
                continue
            group=covered|useful
            candidate=(total,count+1,ids+(method['id'],))
            if group not in choices or candidate<choices[group]:
                choices[group]=candidate
    best=min(choices, key=lambda group: (-len(group),choices[group]))
    return set(choices[best][2])

def design(spec):
    check(isinstance(spec,dict),'expected study object')
    for k in FIELDS[:-1]:check(string(spec.get(k)),'missing '+k)
    check(spec['scope'] in SCOPE,'sealed or unknown scope')
    check_origin(spec,spec['scope']=='simulation')
    check(type(spec.get('seed')) is int,'seed must be an integer')
    check(spec.get('source_only') is True,'exploratory data boundary must be verified')
    goals=spec.get('goals');caps=spec.get('capabilities');want=spec.get('methods',[])
    check(names(goals) and goals and set(goals)<=GOALS,'bad goals')
    check(names(caps) and set(caps)<=CAPS,'bad capabilities')
    methods=bank()
    check(names(want) and set(want)<=set(methods),'unknown or duplicate method')
    cost=spec.get('cost_limit')
    check(integer(cost),'positive relative effort budget required')
    possible=[]; exclusions=[]; selected=[];covered=set()
    for name in want or sorted(methods):
        m=methods[name]
        overlap=set(m['goals'])&set(goals)
        missing=set(m['requires'])-set(caps)
        if missing or (not want and not overlap):
            exclusions.append(dict(id=name,reason='missing_capability' if missing else 'outside_goals',missing=sorted(missing)))
        else:possible.append(m)
    left=cost
    automatic=None if want else automatic_selection(possible,goals,cost)
    for m in possible:
        if (m['cost']<=left if want else m['id'] in automatic):
            selected.append(m)
            left-=m['cost']
            covered.update(m['goals'])
    for m in possible:
        if m not in selected:
            exclusions.append(dict(id=m['id'],reason='cost_limit' if m['cost']>left else 'redundant_coverage'))
    return dict(schema='xai5',identity={k:spec[k] for k in FIELDS},status='design_only',
                selection='explicit_priority' if want else 'minimum_cost_coverage',
                execution_started=False,remaining_effort=left,selected=selected,excluded=exclusions,
                uncovered=sorted(set(goals)-covered),simulation=spec['scope']=='simulation')

class DrawBudget:
    """Bound cumulative bootstrap work, including both outcomes across conditions."""
    def __init__(self):
        self.remaining=MAX_UNIT_DRAWS

    def reserve(self,count,draws):
        cost=count*draws if count>1 else 0
        check(cost<=self.remaining,'bootstrap work exceeds unit draw limit, supply project-level aggregates')
        self.remaining-=cost

def paired(rows,seed=0,direction='higher',draws=DEFAULT_DRAWS,*,budget=None):
    """Paired bootstrap. One row per independent unit, after any within-cluster reduction."""
    check(type(seed) is int and direction in ('higher','lower'),'invalid seed or direction')
    check(isinstance(rows,list) and len(rows)>0 and integer(draws) and draws>=100,'empty pairs or insufficient draws')
    (budget or DrawBudget()).reserve(len(rows),draws)
    ids=set();ds={}
    for row in rows:
        check(isinstance(row,dict) and set(row)=={'unit','candidate','control'},'unexpected paired metadata')
        k=row.get('unit')
        check(string(k) and k not in ids,'missing or duplicate paired unit')
        ids.add(k)
        a,b=row.get('candidate'),row.get('control')
        check(num(a) and num(b) and num(a-b),'nonfinite pair')
        ds[k]=(a-b)*(1 if direction=='higher' else -1)
    ds=[ds[k] for k in sorted(ds)]
    n=len(ds);rng=random.Random(seed)
    try:
        boot=sorted(st.fmean(rng.choices(ds,k=n)) for _ in range(draws)) if n>1 else []
        effect=st.fmean(ds)
        remove_best=st.fmean(sorted(ds)[:-1]) if n>1 else None
    except OverflowError as err:
        raise ValueError('paired values overflow, rescale the metric') from err
    def quantile(p):
        # Match the linear percentile interpolation of xai_compare.
        pos=p*(draws-1)
        low=int(pos)
        fraction=pos-low
        return (1-fraction)*boot[low]+fraction*boot[low+1]
    ci=[quantile(p) for p in (.025,.975)] if boot else None
    check(num(effect) and (not ci or all(map(num,ci))),'nonfinite paired estimate')
    return dict(n=n,bootstrap_seed=seed,bootstrap_draws=draws,effect=effect,ci=ci,
                better=sum(x>0 for x in ds),worse=sum(x<0 for x in ds),tie=ds.count(0),
                direction=direction,remove_best=remove_best)

def review(spec,packet):
    plan=design(spec)
    check_packet(plan,packet)
    budget=DrawBudget()
    cards={c['id']:c for c in plan['selected']}
    records={};advice=[];seen=set()
    check(isinstance(packet.get('results'),list),'expected result rows')
    for r in packet['results']:
        check(isinstance(r,dict) and set(r)<=set('method status ref reason run metric control scale control_kind n eligible direction harm comparable fit_disjoint blind independent_raters pairs effect ci minimum'.split()),'unexpected or mixed row metadata')
        mid=r.get('method');check(string(mid) and mid in cards and mid not in seen,'unplanned or duplicate method')
        seen.add(mid);card=cards[mid]
        status=r.get('status')
        check(status in ('measured','blocked','failed','partial'),'unknown status')
        check(string(r.get('ref')),'no evidence pointer')
        if status!='measured':
            check(string(r.get('reason')),'unresolved item needs a reason')
            check(not any(k in r for k in ['effect','ci','pairs']),'do not score incomplete rows')
            decision='resolve_input' if status=='blocked' else 'reconcile'
            reason=r['reason']
        else:
            for k in ('metric','control','run','scale','control_kind'):
                check(string(r.get(k)), 'missing '+k)
            check(r['control_kind'] in ['negative','matched','reference','none'],'control kind')
            check(r.get('direction') in ['higher','lower'],'direction required')
            check(integer(r.get('n')) and integer(r.get('eligible')) and r['n']<=r['eligible'],'denominator')
            if mid in ('tcav','activation_atlas','linear_probe','sae_audit'):
                check(r.get('fit_disjoint') is True,'no held-out unit check')
            if mid=='human_review':
                check(integer(r.get('independent_raters')) and r['independent_raters']>=2 and r.get('blind') is True,'unverified human review')
            if 'pairs' in r:
                check('effect' not in r and 'ci' not in r,'ambiguous effect')
                estimates=paired(r['pairs'],spec['seed'],r['direction'],budget=budget)
                check(estimates['n']==r['n'],'pair count')
                r={k:v for k,v in r.items() if k!='pairs'}|estimates
            check('effect' in r and 'ci' in r,'expected pairs or both effect and ci')
            e=r['effect'];ci=r['ci']
            check(num(e) and (ci is None or (isinstance(ci,list) and len(ci)==2 and all(num(v) for v in ci) and ci[0]<=ci[1])),'invalid oriented effect or interval')
            margin=r.get('minimum',0)
            check(num(margin) and margin>=0,'invalid minimum')
            check(type(r.get('harm')) is bool and type(r.get('comparable')) is bool,'pair and harm checks required')
            if r['harm']:decision,reason='investigate_harm','关键组损害，先检查配对与失败样本'
            elif not r['comparable'] or r['control_kind']=='none':decision,reason='add_control',card['control']
            elif ci is None or r['n']<2 or r['n']<r['eligible']:decision,reason='extend_coverage','补齐覆盖或明确改变估计总体，保留未知'
            elif r.get('remove_best') is not None and e>margin and r['remove_best']<=margin:decision,reason='discriminate','去掉最有利的单位后优势消失，检查依赖和独立复验'
            elif ci[1]<-margin and e<-margin:decision,reason='revise',card['failure']
            elif ci[0]>margin and e>margin:decision,reason='replicate',card['next']
            else:decision,reason='discriminate',card['control']
        records[mid]=r
        advice.append(dict(method=mid,action=decision,why=reason,alternative=card['failure'],
                           next_experiment=card['next'],control=card['control'],limit=card['limit'],ref=r['ref']))
    priority=['investigate_harm','reconcile','add_control','extend_coverage','revise','discriminate','replicate','resolve_input']
    advice.sort(key=lambda r:priority.index(r['action']))
    return dict(identity=plan['identity'],simulation=plan['simulation'],evidence=records,priorities=advice,
                uncovered=plan['uncovered'],outstanding=sorted(set(cards)-seen),excluded=plan['excluded'],status='review_only',
                adopted=False,execution_started=False,requires='director + original ledger + independent confirmation')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=['methods','plan','review','pair','reconcile','export'])
    p.add_argument('--study',type=Path);p.add_argument('--results',type=Path)
    p.add_argument('--method')
    p.add_argument('--analysis-id')
    p.add_argument('--run-id')
    a=p.parse_args(argv)
    def read(f):
        if not f:p.error('missing JSON input')
        return read_json(f)
    try:
        if a.operation=='methods':
            b=bank();out=b[a.method] if a.method else list(b.values())
        elif a.operation=='plan':out=design(read(a.study))
        elif a.operation=='export':
            from xai_export import diagnosis
            out=diagnosis(read(a.study),read(a.results),a.analysis_id,a.run_id)
        elif a.operation=='reconcile':
            from xai_conflict import reconcile
            out=reconcile(read(a.study),read(a.results))
        elif a.operation=='pair':
            d=read(a.results);out=paired(d['pairs'],d['seed'],d['direction'])
        else:out=review(read(a.study),read(a.results))
        print(json.dumps(out,ensure_ascii=False,allow_nan=False,indent=2))
    except (ValueError,TypeError,KeyError,AttributeError,OSError) as err:p.error(str(err))
if __name__=='__main__':main()
