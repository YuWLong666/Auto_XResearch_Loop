"""Triangulate paired group changes, with no metric blending or automatic adoption."""
from xai_lab import check,check_packet,paired,DrawBudget,num,string,names,design

def reconcile(spec,packet):
    plan=design(spec)
    check_packet(plan,packet)
    check(set(packet)-{'simulation','is_example','source_only'}=={'identity','kind','conditions','primary','proxy','contrasts','harm_limit'},'conflict schema')
    check(names(packet['conditions']) and packet['conditions'],'missing conditions')
    check(string(packet['primary']) and string(packet['proxy']) and packet['primary'].strip()!=packet['proxy'].strip(),'distinct metrics required')
    limit=packet['harm_limit']
    check(num(limit) and limit>=0,'harm_limit in primary units')
    check('paired_effect' in {x['id'] for x in plan['selected']},'paired comparison not available')
    check(isinstance(packet['contrasts'],list) and packet['contrasts'],'no comparisons')
    data={}; units=None
    budget=DrawBudget()
    for r in packet['contrasts']:
        check(isinstance(r,dict) and set(r)=={'change','condition','ref','primary','proxy'},'unexpected contrast metadata')
        name=r['change'];k=r['condition']
        check(string(name) and k in packet['conditions'] and string(r['ref']),'condition or provenance')
        arms=data.setdefault(name,{})
        check(k not in arms,'duplicate intervention condition')
        item=arms[k]={'ref':r['ref']}
        for key in ('primary','proxy'):
            if r[key] is None:
                item[key]=None
                continue
            z=paired(r[key],spec['seed'],budget=budget)
            keys={q['unit'] for q in r[key]}
            if units is None:units=keys
            check(keys==units,'different units or missing pairs')
            z['worst']=min(q['candidate']-q['control'] for q in r[key])
            item[key]=z
    report={}
    for name,arms in data.items():
        missing=[k for k in packet['conditions'] if k not in arms or not arms[k]['primary']]
        missing_proxy=[k for k in packet['conditions'] if k not in arms or not arms[k]['proxy']]
        observed=[a['primary'] for a in arms.values() if a['primary']]
        # Compare signs directly. A product of two small effects can underflow to -0.0.
        reverse=[]
        for k,a in arms.items():
            if a['primary'] and a['proxy']:
                primary,proxy=a['primary']['effect'],a['proxy']['effect']
                if primary<0<proxy or proxy<0<primary:
                    reverse.append(k)
        flags=[]
        if missing:flags.append('missing_primary')
        if missing_proxy:flags.append('missing_proxy')
        if reverse:flags.append('proxy_reversal')
        if observed and min(a['effect'] for a in observed)<0<max(a['effect'] for a in observed):flags.append('condition_reversal')
        if any(a['worst']< -limit for a in observed):flags.append('group_harm')
        if any(a['ci'] is None or a['ci'][0]<=0 for a in observed):flags.append('benefit_unconfirmed')
        if any(a['remove_best'] is not None and a['remove_best']<=0<a['effect'] for a in observed):flags.append('concentration')
        report[name]=dict(flags=flags,missing=missing,missing_proxy=missing_proxy,opposed=reverse,by_condition=arms,
            action='diagnose' if flags else 'independent_replication')
    return dict(identity=plan['identity'],simulation=plan['simulation'],results=report,
                primary=packet['primary'],proxy=packet['proxy'],adopted=False,execution_started=False)

