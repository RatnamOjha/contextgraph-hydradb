#!/usr/bin/env python3
"""Run frozen retrieval-v2 comparisons over a registered local MCP catalog.

Retrieval is in-process for every arm after one catalog snapshot read. No tool
execution or hosted model/API provider calls are made.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.catalog_retrieval import retrieve_catalog_context, _tokens
from backend.catalog_retrieval_v2 import (LocalDenseModel, bm25_scores, close_dependencies,
    active_dependency_edges, has_context7_library_id, rank_candidates)
from contextgraph import ContextGraph


def pct(values: list[float], q: float) -> float | None:
    if not values: return None
    values=sorted(values); x=(len(values)-1)*q; lo=int(x); hi=min(lo+1,len(values)-1)
    return values[lo]+(values[hi]-values[lo])*(x-lo)


def public_tool_definition(row: dict[str, Any]) -> dict[str, Any]:
    """Mirror the stable SDK ToolDefinition serialization for cost estimates."""
    return {key: row.get(key) for key in ('id','name','description','input_schema','output_schema',
        'server','skill','dependencies','provenance','execution_status','catalog')}


def static_rank(task: str, tools: list[dict[str, Any]]) -> list[tuple[str,float]]:
    """Reproduce the shipped static lexicon and relative-score cutoff."""
    query=_tokens(task)
    docs={x['key']:_tokens(f"{x.get('name','')} {x['key']} {x.get('description') or ''}") for x in tools}
    df={term:sum(term in words for words in docs.values()) for term in query}
    weight={term:math.log((len(docs)+1)/(df[term]+1))+1 for term in query}
    ranked=[]
    for row in tools:
        ident=row['key']; name=_tokens(f"{row.get('name','')} {ident}"); desc=_tokens(str(row.get('description') or ''))
        score=2*sum(weight[t] for t in query & name)+.75*sum(weight[t] for t in query & desc)
        if score: ranked.append((ident,score))
    ranked.sort(key=lambda x:(-x[1],x[0]))
    if ranked:
        cutoff=max(1.0,ranked[0][1]*.65)
        ranked=[row for row in ranked if row[1]>=cutoff]
    return ranked


def closure_order(roots: list[str], edges: list[tuple[str,str]], budget: int,
                  known: set[str], excluded: set[str], by_id: dict[str,dict[str,Any]]) -> tuple[list[str],list[str],list[str],list[str]]:
    adjacency: dict[str,list[str]]={}
    for source,target in edges: adjacency.setdefault(source,[]).append(target)
    selected=[]; missing=set(); root_selected=[]; added=[]
    for root in roots:
        if root in known or root in excluded or root not in by_id or root in selected: continue
        if len(selected)>=budget: break
        selected.append(root); root_selected.append(root); queue=[(root,0)]; seen=set()
        while queue:
            current,depth=queue.pop(0)
            if current in seen: continue
            seen.add(current)
            for dep in sorted(set(adjacency.get(current,[]))):
                if dep in known: continue
                if dep in excluded or dep not in by_id:
                    missing.add(dep); continue
                if dep not in selected:
                    if len(selected)>=budget: missing.add(dep); continue
                    selected.append(dep); added.append(dep)
                if depth<8: queue.append((dep,depth+1))
    chosen=set(selected)
    missing.update(dst for src,dst in edges if src in chosen and dst not in chosen and dst not in known)
    return selected,sorted(missing),root_selected,added


def score_row(selected: list[str], expected: set[str], by_id: dict[str,Any], tokenizer: Any,
              root_ids: list[str], missing: list[str], known: set[str], candidate_count: int,
              dependency_contract: list[tuple[str,str]]) -> dict[str,Any]:
    chosen=set(selected); tp=len(chosen & expected); supported=bool(expected)
    precision=tp/len(chosen) if chosen else (1.0 if not supported else 0.0)
    recall=tp/len(expected) if expected else None
    f1=2*precision*recall/(precision+recall) if recall is not None and precision+recall else (0.0 if supported else None)
    serial=json.dumps([public_tool_definition(by_id[x]) for x in selected],sort_keys=True,separators=(",",":"))
    required_missing={dst for src,dst in dependency_contract if src in chosen and dst not in chosen and dst not in known}
    all_missing=sorted(set(missing)|required_missing)
    return {"selected_tool_ids":selected,"root_candidates_generated":candidate_count,
        "root_candidates_selected":len(root_ids),
        "root_candidate_ids":root_ids,"prerequisites_added":len(chosen-set(root_ids)),
        "prerequisite_ids_added":sorted(chosen-set(root_ids)),"total_exposed_tools":len(selected),
        "estimated_context_tokens":len(tokenizer.encode(serial)),"required_tool_recall":recall,
        "precision":precision if supported else None,"f1":f1,"complete_set_coverage":expected<=chosen,
        "irrelevant_tools":len(chosen-expected),"missing_dependencies":all_missing,
        "dependency_correct":not all_missing,"unsupported_task_exposure":len(selected) if not supported else 0}


def choose_token_fit(ordered: list[str], edges: list[tuple[str,str]], budget: int,
        known: set[str], excluded: set[str], by_id: dict[str,dict[str,Any]], tokenizer: Any,
        token_budget: int) -> tuple[list[str],list[str],list[str]]:
    selected=[]; roots=[]
    for ident in ordered:
        if ident in selected or ident in known or ident in excluded: continue
        proposed,missing,_,_=closure_order(roots+[ident],edges,budget,known,excluded,by_id)
        if ident not in proposed:
            continue
        serial=json.dumps([public_tool_definition(by_id[x]) for x in proposed],sort_keys=True,separators=(",",":"))
        if len(tokenizer.encode(serial))<=token_budget:
            roots.append(ident); selected=proposed
    chosen=set(selected)
    missing=sorted({dst for src,dst in edges if src in chosen and dst not in chosen and dst not in known})
    return roots,selected,missing


def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--url',default='http://127.0.0.1:8012'); ap.add_argument('--catalog',default='contextgraph-external-test')
    ap.add_argument('--development',default='evaluation/retrieval-v2-development.json'); ap.add_argument('--holdout',default='evaluation/retrieval-v2-holdout.json')
    ap.add_argument('--output',default='results/retrieval-v2'); ap.add_argument('--repeats',type=int,default=10)
    ap.add_argument('--counts',default='1,2,3,5,8'); ap.add_argument('--token-budgets',default='256,512,1024,2048')
    args=ap.parse_args(); tokenizer=__import__('tiktoken').get_encoding('cl100k_base')
    paths=[ROOT/args.development,ROOT/args.holdout]
    datasets=[]; hashes=[]
    for path in paths:
        raw=path.read_bytes(); hashes.append(hashlib.sha256(raw).hexdigest()); datasets.append(json.loads(raw))
    catalog_read_start=time.perf_counter()
    with ContextGraph(args.url,timeout=90) as cg:
        catalog_tools=[tool for tool in cg.list_tools() if tool.catalog==args.catalog]
    with httpx.Client(timeout=30) as client:
        relation_response=client.get(f"{args.url.rstrip('/')}/api/v1/catalogs/{args.catalog}/relations")
        relation_response.raise_for_status()
        relation_snapshot=relation_response.json()
    catalog_read_ms=(time.perf_counter()-catalog_read_start)*1000
    if not catalog_tools: raise SystemExit(f'No local registered tools in {args.catalog}')
    tools=[]
    for tool in catalog_tools:
        deps=[]
        for dep in tool.dependencies or []:
            deps.append(getattr(dep,'required_tool_id',dep))
        tools.append({'key':tool.id,'catalog':tool.catalog,'name':tool.name,'description':tool.description or '',
            'input_schema':tool.input_schema or {},'output_schema':tool.output_schema,'server':tool.server,
            'skill':tool.skill,'provenance':tool.provenance,'execution_status':tool.execution_status,
            'dependencies':deps,'id':tool.id})
    by_id={x['key']:x for x in tools}
    edges=sorted((str(a),str(b)) for a,b in relation_snapshot['dependencies'])
    conditional_edges=sorted((str(row['source_tool_id']),str(row['required_tool_id']),str(row['condition']))
        for row in relation_snapshot['conditional_dependencies'])
    # Equivalent non-graph rule baseline from the pinned Context7 contract.
    rule_edges=[(f'{args.catalog}.context7.query-docs',f'{args.catalog}.context7.resolve-library-id','context7_library_id_missing')]
    if conditional_edges != sorted(rule_edges):
        raise SystemExit('HydraDB conditional prerequisite snapshot does not match the documented non-graph rule baseline')
    for data in datasets:
        if data['catalog']!=args.catalog: raise SystemExit('Dataset catalog mismatch')
        for case in data['tasks']:
            unknown=(set(case['required_tools'])|set(case.get('prerequisite_ids',[])))-set(by_id)
            if unknown: raise SystemExit(f"{case['id']} references missing tools: {sorted(unknown)}")
    model_start=time.perf_counter(); model=LocalDenseModel(); model_load_ms=model.model_load_ms
    embed_start=time.perf_counter()
    passages=["passage: "+' '.join(str(x) for x in (r['name'],r['key'],r['description'],json.dumps(r['input_schema'],sort_keys=True))) for r in tools]
    vectors=list(model.model.embed(passages)); vector_by_id={r['key']:v for r,v in zip(tools,vectors)}
    catalog_embedding_ms=(time.perf_counter()-embed_start)*1000
    # Query warmup is excluded from all per-task latency samples.
    list(model.model.query_embed('query: local warmup'))
    counts=[int(x) for x in args.counts.split(',')]; token_budgets=[int(x) for x in args.token_budgets.split(',')]
    names=['static','bm25','dense','dense+exact','dense+rules','dense+graph','dense+exact+graph','hybrid','hybrid+graph']
    all_rows=[]; answerability_rows=[]; times={name:[] for name in names}; times_split={split:{name:[] for name in names} for split in ('development','holdout')}; by_budget={str(k):{name:[] for name in names} for k in counts}
    token_rows={str(k):{name:[] for name in names} for k in token_budgets}
    token_times={str(k):{split:{name:[] for name in names} for split in ('development','holdout')} for k in token_budgets}
    for split,data in zip(('development','holdout'),datasets):
        for case in data['tasks']:
            task=case['task']; expected=set(case['required_tools'])|set(case.get('prerequisite_ids',[]))
            dense_vec=list(model.model.query_embed('query: '+task))[0]
            dense={ident:float(dense_vec@vec) for ident,vec in vector_by_id.items()}
            static=static_rank(task,tools)
            bm=bm25_scores(task,tools)
            hybrid=rank_candidates(task,tools,dense,mode='hybrid',candidate_limit=len(tools),use_exact=True)
            dense_order=sorted(dense.items(),key=lambda x:(-x[1],x[0])); bm_order=sorted(bm.items(),key=lambda x:(-x[1],x[0]))
            dense_margin=(dense_order[0][1]-dense_order[1][1]) if len(dense_order)>1 else (dense_order[0][1] if dense_order else 0.0)
            bm_strength=1-math.exp(-max(0.0,bm_order[0][1])/10) if bm_order else 0.0
            agreement=1.0 if dense_order and bm_order and dense_order[0][0]==bm_order[0][0] else 0.0
            answerability_score=.60*(dense_order[0][1] if dense_order else 0.0)+.40*bm_strength+.05*agreement
            answerability_rows.append({'id':case['id'],'split':split,'supported':bool(expected),
                'score':answerability_score,'features':{'dense_top':dense_order[0][1] if dense_order else 0.0,
                    'dense_margin':dense_margin,'bm25_top':bm_order[0][1] if bm_order else 0.0,
                    'dense_bm25_top1_agreement':agreement}})
            order_for={'static':[i for i,s in static], 'bm25':[i for i,s in sorted(bm.items(),key=lambda x:(-x[1],x[0])) if s>0],
                'dense':[i for i,s in sorted(dense.items(),key=lambda x:(-x[1],x[0])) if s>0],
                'dense+exact':[i for i,s,_ in rank_candidates(task,tools,dense,mode='dense',candidate_limit=len(tools),use_exact=True)],
                'dense+rules':[i for i,s in sorted(dense.items(),key=lambda x:(-x[1],x[0])) if s>0],
                'dense+graph':[i for i,s in sorted(dense.items(),key=lambda x:(-x[1],x[0])) if s>0],
                'dense+exact+graph':[i for i,s,_ in rank_candidates(task,tools,dense,mode='dense',candidate_limit=len(tools),use_exact=True)],
                'hybrid':[i for i,_,_ in hybrid], 'hybrid+graph':[i for i,_,_ in hybrid]}
            if has_context7_library_id(task):
                resolver=f'{args.catalog}.context7.resolve-library-id'
                for arm in ('dense+exact','dense+rules','dense+graph','dense+exact+graph','hybrid+graph'):
                    order_for[arm]=[ident for ident in order_for[arm] if ident!=resolver]
            graph_deps,_=active_dependency_edges(edges,task,conditional_edges)
            rule_deps,_=active_dependency_edges(edges,task,rule_edges)
            dependency_contract=graph_deps
            base={}
            for arm in names:
                is_graph=arm.endswith('+graph') or arm.endswith('+rules')
                budget=max(counts)
                ordered=order_for[arm]
                active_deps=(edges if arm=='static' else (rule_deps if arm.endswith('+rules') else graph_deps)) if (is_graph or arm=='static') else []
                selected,missing,initial,additions=closure_order(ordered,active_deps,budget,set(),set(),by_id)
                # Budgeted outputs and cost curves.
                arm_rows={}
                for k in counts:
                    sel,miss,root_sel,added_sel=closure_order(ordered,active_deps,k,set(),set(),by_id)
                    score=score_row(sel,expected,by_id,tokenizer,root_sel,miss,set(),len(ordered),dependency_contract)
                    score['prerequisites_added']=len(added_sel); score['prerequisite_ids_added']=added_sel
                    by_budget[str(k)][arm].append(score); arm_rows[str(k)]=score
                for tb in token_budgets:
                    fit_roots,fit_sel,fit_missing=choose_token_fit(ordered,active_deps,max(counts),set(),set(),by_id,tokenizer,tb)
                    # Time the entire retrieval decision at this serialized
                    # context budget. This mirrors the fixed-count boundary:
                    # rank from the same in-memory catalog snapshot, then
                    # expand prerequisites and fit the serialized budget.
                    for _ in range(args.repeats):
                        token_start=time.perf_counter()
                        if arm=='static':
                            token_order=[i for i,_ in static_rank(task,tools)]
                        elif arm=='bm25':
                            token_order=[i for i,s in sorted(bm25_scores(task,tools).items(),key=lambda x:(-x[1],x[0])) if s>0]
                        elif arm in ('dense','dense+exact','dense+rules','dense+graph','dense+exact+graph'):
                            qv=list(model.model.query_embed('query: '+task))[0]
                            ds={i:float(qv@v) for i,v in vector_by_id.items()}
                            token_order=([i for i,_,_ in rank_candidates(task,tools,ds,mode='dense',candidate_limit=len(tools),use_exact=True)]
                                if arm in ('dense+exact','dense+exact+graph') else [i for i,s in sorted(ds.items(),key=lambda x:(-x[1],x[0])) if s>0])
                            if has_context7_library_id(task) and arm in ('dense+exact','dense+exact+graph','dense+rules','dense+graph'):
                                token_order=[i for i in token_order if i!=f'{args.catalog}.context7.resolve-library-id']
                        else:
                            qv=list(model.model.query_embed('query: '+task))[0]
                            ds={i:float(qv@v) for i,v in vector_by_id.items()}
                            token_order=[i for i,_,_ in rank_candidates(task,tools,ds,mode='hybrid',candidate_limit=len(tools),use_exact=True)]
                            if has_context7_library_id(task) and arm=='hybrid+graph':
                                token_order=[i for i in token_order if i!=f'{args.catalog}.context7.resolve-library-id']
                        token_deps=(edges if arm=='static' else (rule_deps if arm.endswith('+rules') else graph_deps)) if (arm=='static' or arm.endswith(('+rules','+graph'))) else []
                        choose_token_fit(token_order,token_deps,max(counts),set(),set(),by_id,tokenizer,tb)
                        token_times[str(tb)][split][arm].append((time.perf_counter()-token_start)*1000)
                    tr=score_row(fit_sel,expected,by_id,tokenizer,fit_roots,fit_missing,set(),len(ordered),dependency_contract)
                    token_rows[str(tb)][arm].append(tr)
                # Latency samples use identical in-process/catalog-snapshot
                # boundaries, including local query embedding for dense arms.
                for _ in range(args.repeats):
                    st=time.perf_counter()
                    if arm=='static':
                        retrieve_catalog_context(catalog=args.catalog,task=task,tools=tools,dependencies=edges,servers=[],max_tools=budget)
                    elif arm=='bm25':
                        bm25_scores(task,tools); closure_order(order_for[arm],[],budget,set(),set(),by_id)
                    elif arm in ('dense','dense+exact','dense+rules','dense+graph','dense+exact+graph'):
                        qv=list(model.model.query_embed('query: '+task))[0]; ds={i:float(qv@v) for i,v in vector_by_id.items()}
                        rr=([i for i,_,_ in rank_candidates(task,tools,ds,mode='dense',candidate_limit=len(tools),use_exact=True)]
                            if arm in ('dense+exact','dense+exact+graph') else [i for i,s in sorted(ds.items(),key=lambda x:(-x[1],x[0])) if s>0])
                        if has_context7_library_id(task) and arm in ('dense+exact','dense+exact+graph','dense+rules','dense+graph'):
                            rr=[i for i in rr if i!=f'{args.catalog}.context7.resolve-library-id']
                        active_deps=(edges if arm=='static' else (rule_deps if arm.endswith('+rules') else graph_deps)) if (arm=='static' or arm.endswith(('+rules','+graph'))) else []
                        closure_order(rr,active_deps,budget,set(),set(),by_id)
                    else:
                        bms=bm25_scores(task,tools); qv=list(model.model.query_embed('query: '+task))[0]; ds={i:float(qv@v) for i,v in vector_by_id.items()}
                        rr=[i for i,_,_ in rank_candidates(task,tools,ds,mode='hybrid',candidate_limit=len(tools),use_exact=True)]
                        if has_context7_library_id(task) and arm=='hybrid+graph':
                            rr=[i for i in rr if i!=f'{args.catalog}.context7.resolve-library-id']
                        closure_order(rr,graph_deps if arm=='hybrid+graph' else [],budget,set(),set(),by_id)
                    elapsed=(time.perf_counter()-st)*1000
                    times[arm].append(elapsed); times_split[split][arm].append(elapsed)
                base[arm]={"candidate_ranking":order_for[arm],"selected":arm_rows[str(budget)],"by_tool_count":arm_rows}
            all_rows.append({'id':case['id'],'split':split,'family':case['family'],'bucket':case['bucket'],'task':task,
                'required_tool_ids':case['required_tools'],'prerequisite_ids':case.get('prerequisite_ids',[]),
                'expected_tool_ids':sorted(expected),'supported':bool(expected),'strategy_results':base})
    dev_ans=[r for r in answerability_rows if r['split']=='development']
    thresholds=sorted({r['score'] for r in dev_ans}|{0.0})
    def answerability_metrics(rows,threshold):
        supported=[r for r in rows if r['supported']]; unsupported=[r for r in rows if not r['supported']]
        accepted=[r for r in rows if r['score']>=threshold]
        true_supported=sum(r['supported'] and r['score']>=threshold for r in rows)
        true_unsupported=sum((not r['supported']) and r['score']<threshold for r in rows)
        sens=true_supported/max(1,len(supported)); spec=true_unsupported/max(1,len(unsupported))
        return {'false_abstention_rate_supported':1-sens if supported else None,
            'unsupported_false_positive_rate':1-spec if unsupported else None,
            'balanced_accuracy':(sens+spec)/2 if supported and unsupported else None,
            'accepted_task_count':len(accepted),'supported_count':len(supported),'unsupported_count':len(unsupported)}
    if any(not r['supported'] for r in dev_ans) and any(r['supported'] for r in dev_ans):
        selected_threshold=max(thresholds,key=lambda t:(answerability_metrics(dev_ans,t)['balanced_accuracy'],-t))
    else: selected_threshold=0.0
    answerability={'enabled_in_product':False,'signal':'0.60*dense_top + 0.40*(1-exp(-BM25_top/10)) + 0.05*top-1 agreement',
        'threshold_selection':'maximum development balanced accuracy; ties choose the higher threshold',
        'threshold_selected_on_development':selected_threshold,
        'development':answerability_metrics(dev_ans,selected_threshold),
        'holdout':answerability_metrics([r for r in answerability_rows if r['split']=='holdout'],selected_threshold),
        'per_task':answerability_rows,
        'warning':'Experimental only: assistant-authored labels, a small development set, and only two unsupported holdout cases. This policy is not connected to API behavior.'}
    def aggregate(rows):
        supported=[r for r in rows if r['required_tool_recall'] is not None]; unsupported=[r for r in rows if r['required_tool_recall'] is None]
        return {'required_tool_recall':statistics.mean(r['required_tool_recall'] for r in supported) if supported else None,
            'precision':statistics.mean(r['precision'] for r in supported) if supported else None,
            'f1':statistics.mean(r['f1'] for r in supported) if supported else None,
            'complete_set_coverage':statistics.mean(r['complete_set_coverage'] for r in supported) if supported else None,
            'dependency_correctness':statistics.mean(r['dependency_correct'] for r in rows) if rows else None,
            'mean_context_tokens':statistics.mean(r['estimated_context_tokens'] for r in rows) if rows else None,
            'mean_root_candidates_generated':statistics.mean(r['root_candidates_generated'] for r in rows) if rows else None,
            'mean_root_candidates_selected':statistics.mean(r['root_candidates_selected'] for r in rows) if rows else None,
            'mean_prerequisites_added':statistics.mean(r['prerequisites_added'] for r in rows) if rows else None,
            'mean_total_tools_exposed':statistics.mean(r['total_exposed_tools'] for r in rows) if rows else None,
            'mean_irrelevant_tools':statistics.mean(r['irrelevant_tools'] for r in rows) if rows else None,
            'unsupported_any_tool_rate':statistics.mean(r['unsupported_task_exposure']>0 for r in unsupported) if unsupported else None,
            'unsupported_mean_tools':statistics.mean(r['unsupported_task_exposure'] for r in unsupported) if unsupported else None}
    summary={}
    for k,arms in by_budget.items():
        summary[f'fixed_tool_count_{k}']={a:{**aggregate(rows),'p50_ms':pct(times[a],.5),'p95_ms':pct(times[a],.95),
            'by_split':{split:{**aggregate([r for r,raw in zip(rows,all_rows) if raw['split']==split]),
                'p50_ms':pct(times_split[split][a],.5),'p95_ms':pct(times_split[split][a],.95)} for split in ('development','holdout')}} for a,rows in arms.items()}
    token_summary={tb:{arm:{**aggregate(rows),'p50_ms':pct(token_times[tb]['development'][arm]+token_times[tb]['holdout'][arm],.5),
        'p95_ms':pct(token_times[tb]['development'][arm]+token_times[tb]['holdout'][arm],.95),
        'by_split':{split:{**aggregate([r for r,raw in zip(rows,all_rows) if raw['split']==split]),
            'p50_ms':pct(token_times[tb][split][arm],.5),'p95_ms':pct(token_times[tb][split][arm],.95)} for split in ('development','holdout')}} for arm,rows in arms.items()} for tb,arms in token_rows.items()}
    output=ROOT/args.output; output.mkdir(parents=True,exist_ok=True)
    result={'benchmark':'ContextGraph retrieval-v2 frozen local evaluation','run_at_utc':datetime.now(timezone.utc).isoformat(),
        'catalog':args.catalog,'catalog_tool_count':len(tools),'catalog_revision':'filesystem 2.4.1; git 2026.11.27; context7 4.9.1',
        'catalog_read_hydradb_snapshot_ms':catalog_read_ms,'catalog_version':catalog_tools[0].catalog_version if hasattr(catalog_tools[0],'catalog_version') else None,
        'catalog_edges_from_hydradb':[list(x) for x in edges],
        'conditional_edges_from_hydradb':[list(x) for x in conditional_edges],
        'conditional_rules_baseline':[list(x) for x in rule_edges],
        'development_sha256':hashes[0],'holdout_sha256':hashes[1],
        'label_status':'assistant-authored and contract-checked; not independently human-verified or execution-verified',
        'model':'sentence-transformers/all-MiniLM-L6-v2 (FastEmbed local)','cold_model_load_ms':model_load_ms,
        'catalog_embedding_ms':catalog_embedding_ms,'repeats_per_task_per_arm':args.repeats,
        'latency_boundary':'in-process rank + closure with cached catalog vectors and DB-read edge snapshot; does not include one-time HydraDB catalog read or model load; query embedding is timed for dense arms',
        'token_definition':'cl100k_base tokens over compact JSON serialized selected tool definitions',
        'fixed_tool_count_curve':summary,'fixed_token_budget_curve':token_summary,'experimental_answerability':answerability,
        'limitations':['Labels are assistant-authored, contract-checked, and not execution-verified.','Only 32 tools across three MCP catalogs and 28 tasks were evaluated.','The dependency-positive evidence is low-sample and Context7-specific.','The graph arm uses a typed CONDITIONAL_DEPENDS_ON edge read from HydraDB; the rules arm applies the equivalent documented predicate. Closure runs in-process after the one-time graph snapshot read.','No MCP business tools, Groq, or paid embedding providers were called. Tool retrieval metrics are not task-success metrics.']}
    (output/'aggregate.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    (output/'per_task.json').write_text(json.dumps({'development_sha256':hashes[0],'holdout_sha256':hashes[1],'rows':all_rows},indent=2,sort_keys=True)+'\n')
    print(json.dumps({'output':str(output),'tool_count':len(tools),'tasks':len(all_rows),'counts':summary,'tokens':token_summary},indent=2))
    return 0


if __name__=='__main__': raise SystemExit(main())
