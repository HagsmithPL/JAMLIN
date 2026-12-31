"""Advisory source/chain inspection. Does not change music, read audio or rate artistry."""
import argparse, collections, json, pathlib
def note(q):
    return dict(zip(('at','length','pitch','velocity'),q)) if isinstance(q,list) else q
def source(r):
    # Distinguish slices, never count amplitude/pan/velocity metadata as new recordings.
    return (r.get('path',r.get('source')),r.get('start',0),r.get('end'))
def active(r,v):
    i=r.get('xf_in');o=r.get('xf_out')
    return r.get('velocity',[1,127])[0]<=v<=r.get('velocity',[1,127])[1] and (not i or (v>=i[0] if i[0]==i[1] else v>i[0])) and (not o or (v<=o[1] if o[0]==o[1] else v<o[1]))
def inspect(score):
    nodes=score.get('graph',{}).get('nodes',[])
    # Resolve downstream main-signal lineage; an IR side input isn't an audible instrument.
    lineage={t['id']:{t['id']} for t in score.get('tracks',[])}
    amps={};cabs={}
    for n in nodes:
        op=n['op'];p=n['id'];parents=[]
        if 'source' in n:parents=[n['source']]
        elif op in ('mix','network'):parents=[i['source'] if isinstance(i,dict) else i for i in n.get('inputs',[])]
        lineage[p]={p}|set().union(*(lineage.get(q,{q}) for q in parents))
        if op in ('amp_model','nam'):amps[p]=lineage[p]-{p}
        if (op=='effect' and n.get('effect')=='convolve' and n.get('side')) or (op=='studio' and n.get('processor')=='impulse_morph' and n.get('side') and n.get('side2')):cabs[p]=lineage[p]-{p}
    output=lineage.get(score.get('graph',{}).get('output'),set())
    parts=[]
    for n in nodes:
        if n['op'] not in ('performance','sampler','soundfont'):continue
        if 'regions' not in n:
            parts.append({'id':n['id'],'status':'internal_or_external_bank_mapping_unknown','hint':'Inspect the local zones and dynamics if realistic playing matters.'});continue
        regs=[r for r in n['regions'] if r.get('trigger','attack')=='attack']
        used=collections.defaultdict(set);counts=collections.Counter()
        for q in map(note,n.get('notes',[])):
            k=(q['pitch'],q.get('articulation','default'));used[k].add(q['velocity']);counts[k]+=1
        if not used:continue
        def assets(rows,v):return frozenset(source(r) for r in rows if active(r,v))
        switches=played_switches=alternates=0;gaps=0;span=0
        for (p,art),vels in used.items():
            rows=[r for r in regs if r.get('articulation','default')==art and r.get('key',[0,127])[0]<=p<=r.get('key',[0,127])[1]]
            boundaries={1,127}
            for r in rows:
                for a,b in [r.get('velocity',[1,127]),r.get('xf_in',[1,127]),r.get('xf_out',[1,127])]:
                    boundaries.update(v for v in (a-1,a,a+1,b-1,b,b+1) if 1<=v<=127)
            available={assets(rows,v) for v in boundaries}-{frozenset()}
            played={assets(rows,v) for v in vels}
            switches+=len(available)>1
            played_switches+=len(played-{frozenset()})>1
            gaps+=sum(not x for x in played)
            alternates+=any(r.get('rr',[None,1,1])[2]>1 and len(s)>1 for r in rows for s in played)
            if rows:span=max(span,max(abs(p-r.get('root',60)) for r in rows if any(active(r,v) for v in vels)) if any(any(active(r,v) for v in vels) for r in rows) else 0)
        amp_ids=[a for a,src in amps.items() if n['id'] in src and a in output]
        cab_ids={a:[c for c,src in cabs.items() if a in src and c in output] for a in amp_ids}
        hints=[]
        if not switches:hints.append('one_recording_set_per_pitch_articulation_across_velocity')
        elif not played_switches:hints.append('recorded_velocity_layers_available_but_no_same_pitch_switch_in_this_take')
        if not alternates and any(v>=4 for v in counts.values()):hints.append('repeated_notes_without_explicit_round_robin')
        arts=sorted({art for p,art in used})
        if len(arts)==1:hints.append('one_played_articulation')
        if span>3:hints.append('some_used_zones_shift_over_three_semitones')
        if gaps:hints.append('unmatched_played_pitch_velocity_articulation')
        if any(not c for c in cab_ids.values()):hints.append('amp_path_without_downstream_convolution_candidate')
        parts.append(dict(id=n['id'],pitch_articulation_pairs=len(used),played_articulations=arts,velocity_layer_pairs=switches,played_velocity_switch_pairs=played_switches,round_robin_pairs=alternates,unmatched_velocity_cases=gaps,max_declared_shift_st=span,amp_to_convolution_candidates=cab_ids,hints=hints))
    return {'schema':'ai-instrument.soundcheck/0.9','scope':'Declared source selections and graph topology only. No audible rating; intentional single layers, DI, and other FX are valid. Convolution candidates may be room IRs rather than cabinets. Distinct asset paths do not prove distinct recordings.','parts':parts}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('score');a=p.parse_args();print(json.dumps(inspect(json.loads(pathlib.Path(a.score).read_text())),separators=(',',':')))
