#!/usr/bin/env python3
"""Reconstruct candidate ranks/scores for the frozen H01/H02/H05/H07/H09/H11/H14/H15 traces."""
from __future__ import annotations
import json, math, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from contextgraph import ContextGraph
from backend.catalog_retrieval import _tokens
from backend.catalog_retrieval_v2 import LocalDenseModel,bm25_scores
from scripts.retrieval_quality_benchmark import tool_text,ranked,rank_fusion,MODEL

def static_scores(task, tools):
    q=_tokens(task); docs={x['key']:_tokens(f"{x['name']} {x['key']} {x.get('description') or ''}") for x in tools}
    df={t:sum(t in d for d in docs.values()) for t in q}; idf={t:math.log((len(docs)+1)/(df[t]+1))+1 for t in q}
    scores={}
    for x in tools:
        name=_tokens(f"{x['name']} {x['key']}"); desc=_tokens(x.get('description') or '')
        s=2*sum(idf[t] for t in q&name)+.75*sum(idf[t] for t in q&desc)
        if s>0:scores[x['key']]=s
    return scores

def main():
    raw=json.loads((ROOT/'results/retrieval-readiness/per_task.json').read_text())
    wanted={'H01','H02','H05','H07','H09','H11','H14','H15'}
    with ContextGraph('http://127.0.0.1:8012',timeout=90) as cg:
        tools=[]
        for t in cg.list_tools():
            if t.catalog!='contextgraph-external-test':continue
            d=t.model_dump(mode='json'); d['key']=t.id; d['schema']=t.input_schema; tools.append(d)
    model=LocalDenseModel(); vectors=list(model.model.embed(['passage: '+" ".join((t['name'],t['key'],t.get('description',''),json.dumps(t.get('input_schema') or {},sort_keys=True))) for t in tools])); byvec={t['key']:v for t,v in zip(tools,vectors)}
    out=[]
    for row in raw['rows']:
        if row['id'] not in wanted:continue
        task=row['task']; expected=row['expected_tool_ids']; static=static_scores(task,tools)
        bm=bm25_scores(task,tools); qv=list(model.model.query_embed('query: '+task))[0]; dense={ident:float(qv@vec) for ident,vec in byvec.items()}
        bm_order=ranked(bm,5); dense_order=ranked(dense,5); fusion=rank_fusion(bm_order,dense_order,5)
        cutoff=max(1.0,max(static.values(),default=0)*.65)
        static_order=sorted(static.items(),key=lambda x:(-x[1],x[0]))
        static_eligible=[(i,s) for i,s in static_order if s>=cutoff]
        rrf={i:(1/(60+bm_order.index(i)+1) if i in bm_order else 0)+(1/(60+dense_order.index(i)+1) if i in dense_order else 0) for i in set(bm_order+dense_order)}
        methods={'static':(static,static_order,8,cutoff),'bm25':(bm,sorted(bm.items(),key=lambda x:(-x[1],x[0])),5,0),
            'dense':(dense,sorted(dense.items(),key=lambda x:(-x[1],x[0])),5,0),'hybrid_rrf':(rrf,sorted(rrf.items(),key=lambda x:(-x[1],x[0])),5,0)}
        per={}
        for name,(scores,order,budget,threshold) in methods.items():
            rank_by={ident:pos for pos,(ident,_) in enumerate(order,1)}
            eligible_rank={ident:pos for pos,(ident,_) in enumerate(static_eligible,1)} if name=='static' else rank_by
            missed=[]
            for ident in expected:
                if name=='static' and scores.get(ident,0)==0:cause='candidate generation: static lexical score is zero'
                elif name=='static' and scores.get(ident,0)<threshold:cause='score truncation: below 0.65 relative threshold'
                elif name=='static' and eligible_rank.get(ident,999999)>budget:cause='final tool budget/rank truncation after static score threshold'
                elif name=='static':cause='within static candidate budget; any trace miss indicates dependency or trace-configuration behavior'
                elif scores.get(ident,0)<=0:cause='candidate generation: relevance score is zero'
                elif rank_by.get(ident,999999)>budget:cause='final tool budget/rank truncation'
                else:cause='within candidate budget; any trace miss indicates dependency or trace-configuration behavior'
                if name=='static' and scores.get(ident,0)>=threshold and eligible_rank.get(ident,999999)<=budget:continue
                elif name!='static' and scores.get(ident,0)>0 and ident in rank_by and rank_by[ident]<=budget: continue
                missed.append({'tool_id':ident,'score':scores.get(ident,0.0),'rank_before_cutoff':rank_by.get(ident),
                    'rank_after_static_threshold':eligible_rank.get(ident),'cause':cause})
            per[name]={'cutoff':threshold if name=='static' else budget,'expected':[
                {'tool_id':ident,'score':scores.get(ident, next((s for i,s in order if i==ident),0.0)),
                 'rank':rank_by.get(ident),'rank_after_static_threshold':eligible_rank.get(ident),
                 'positive_candidate':scores.get(ident,0.0)>0,
                 'within_budget':((scores.get(ident,0.0)>=threshold and eligible_rank.get(ident,999999)<=budget)
                    if name=='static' else (scores.get(ident,0.0)>0 and rank_by.get(ident,999999)<=budget))} for ident in expected],
                'top_candidates':[{'tool_id':i,'rank':rank,'score':s} for rank,(i,s) in enumerate(order[:8],1)],
                'miss_causes':missed}
        descriptions={t['key']:t.get('description','') for t in tools}
        labels=[]
        for ident in expected:
            desc=descriptions.get(ident,''); terms=set(_tokens(task)); overlap=sorted(terms&_tokens(desc))
            if len(overlap)<=1: labels.append({'tool_id':ident,'possible_description_quality_issue':'low task-vocabulary overlap','description':desc,'shared_task_terms':overlap})
        trace_misses={arm:sorted(set(expected)-set(v['selected_tool_ids'])) for arm,v in row['strategies'].items()}
        out.append({'id':row['id'],'task':task,'expected_tool_ids':expected,'historical_trace_misses':trace_misses,'existing_trace_selections':{
            arm:v['selected_tool_ids'] for arm,v in row['strategies'].items()},'candidate_reconstruction':per,
            'label_or_description_review_flags':{'possible_label_ambiguity':'Labels are assistant-authored, not independently human-verified; exact tool-label exclusivity has not been externally adjudicated.',
                'description_flags':labels}})
    target=ROOT/'results/retrieval-v2/diagnosis.json';target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps({'source':'Historical diagnostic-only traces; not used for v2 tuning','diagnosed_ids':sorted(wanted),'model':MODEL,'rows':out},indent=2,sort_keys=True)+'\n')
    print(target)
    for row in out:
        print(row['id'],row['expected_tool_ids'])
        for method,data in row['candidate_reconstruction'].items():
            print(' ',method,[(x['tool_id'].rsplit('.',1)[-1],x['rank'],round(x['score'],4),x['within_budget']) for x in data['expected']])

if __name__=='__main__':main()
