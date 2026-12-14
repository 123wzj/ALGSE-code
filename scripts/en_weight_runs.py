"""
multiplicity-weighted versus unweighted Louvain over the same
five independent runs as en_seed_sweep.py (random state 42, 1, 2, 3, 4).

Community detection and metrics are identical to en_seed_sweep.py
(NetworkX louvain_communities per snapshot graph, single membership,
candidate-set reduction, precision, mean attack density over the
attack-containing communities); the only change is that each run is done
both with weight='weight' (event multiplicity) and with weight=None.
The weighted runs therefore reproduce seed_sweep.json.

Env: RUNDIR, RUNS (default "42,1,2,3,4"), WORKERS (default 10)
Output: weight_runs.json in RUNDIR
"""
import os, sys, json, time
from collections import defaultdict
from multiprocessing import Pool

ROOT = os.environ.get('ALGSE_ROOT', os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))
CODE = os.path.join(ROOT, 'ALGSE')
RUN = os.environ.get('RUNDIR', os.path.join(ROOT, 'results', 'cadets_e3'))
RUNS = [int(x) for x in os.environ.get('RUNS', '42,1,2,3,4').split(',')]
WORKERS = int(os.environ.get('WORKERS', '10'))
sys.path.insert(0, CODE)
os.chdir(RUN)
from generator_community_to_graph import load_graph
from networkx.algorithms.community import louvain_communities
import networkx

allGraph = load_graph('medium/graph2.pkl')
gt = set()
with open('parse_data/groundtruth_nodeId.txt') as f:
    for line in f:
        p = line.split()
        if p:
            gt.add(p[0])


def one(task):
    weight, rs = task
    t = time.time()
    membership = {}
    total = 0
    for gid in sorted(allGraph):
        G = allGraph[gid]
        if G is None or G.number_of_nodes() == 0:
            continue
        for cidx, ns in enumerate(louvain_communities(G, weight=weight, seed=rs)):
            lab = '%d.%d' % (gid, cidx)
            total += 1
            for n in ns:
                membership[str(n)] = lab
    comm_nodes = defaultdict(set)
    for n, c in membership.items():
        comm_nodes[c].add(n)
    gt_in = [n for n in gt if n in membership]
    attack = defaultdict(set)
    for n in gt_in:
        attack[membership[n]].add(n)
    involved = sum(len(comm_nodes[c]) for c in attack)
    dens = [len(a) / len(comm_nodes[c]) for c, a in attack.items()]
    return (str(weight), rs, {
        'communities': total,
        'attack_containing_communities': len(attack),
        'attack_nodes_in_graph': len(gt_in),
        'involved_nodes': involved,
        'candidate_reduction_pct': round((1 - involved / len(membership)) * 100, 3),
        'precision_pct': round(100.0 * len(gt_in) / involved, 3) if involved else 0.0,
        'mean_attack_density_pct': round(100.0 * sum(dens) / len(dens), 3) if dens else 0.0,
        'sec': round(time.time() - t, 1)})


if __name__ == '__main__':
    tasks = [(w, rs) for w in ('weight', None) for rs in RUNS]
    out = {'networkx': networkx.__version__, 'runs': RUNS, 'weighted': {}, 'unweighted': {}}
    with Pool(min(WORKERS, len(tasks))) as pool:
        for w, rs, res in pool.imap_unordered(one, tasks):
            key = 'weighted' if w == 'weight' else 'unweighted'
            out[key][str(rs)] = res
            print('RUN_DONE', key, rs, json.dumps(res), flush=True)
    for key in ('weighted', 'unweighted'):
        rng = {}
        for k in ('communities', 'attack_containing_communities', 'candidate_reduction_pct',
                  'precision_pct', 'mean_attack_density_pct'):
            v = [out[key][r][k] for r in out[key]]
            rng[k] = {'min': min(v), 'max': max(v)}
        out[key + '_range'] = rng
    with open('weight_runs.json', 'w') as f:
        json.dump(out, f, indent=2)
    print('WEIGHT_RUNS_DONE', json.dumps({k: out[k] for k in ('weighted_range', 'unweighted_range')}), flush=True)
