"""
Block volume of the stored community adjacency under
(a) Algorithm 1 exactly as printed in the paper (algorithm1_perm below) and
(b) the SlashBurn routine of the released code (`slashburn` in ALGSE/utils.py,
k = max(1, int(0.001 * n)), greedy hub selection), next to the descending-degree
ordering and the original order used by storage_fast2.py.

Same inputs and community iteration as storage_fast2.py (node_community.json and
medium/graph2.pkl in RUNDIR); same block encoding (4x4 blocks, symmetric).
Env: RUNDIR, WORKERS (default 32). Output: reorder_full.json in RUNDIR.
"""
import os, sys, time, json
from collections import defaultdict
from multiprocessing import Pool

ROOT = os.environ.get('ALGSE_ROOT', os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))
CODE = os.path.join(ROOT, 'ALGSE')
RUN = os.environ.get('RUNDIR', os.path.join(ROOT, 'results', 'cadets_e3'))
WORKERS = int(os.environ.get('WORKERS', '32'))
sys.path.insert(0, CODE)
BS = 4


def block_stats(edges, perm):
    blocks = defaultdict(set)
    for u, v in edges:
        r = perm[u]; c = perm[v]
        blocks[(r // BS, c // BS)].add((r % BS, c % BS))
        blocks[(c // BS, r // BS)].add((c % BS, r % BS))
    chars = 0
    for (R, C) in blocks:
        chars += BS * BS + len(str(R)) + len(str(C))
    return len(blocks), chars


def degree_perm(n, edges):
    deg = [0] * n
    for u, v in edges:
        deg[u] += 1; deg[v] += 1
    order = sorted(range(n), key=lambda i: -deg[i])
    perm = [0] * n
    for newi, oldi in enumerate(order):
        perm[oldi] = newi
    return perm


def algorithm1_perm(n, edges):
    """Algorithm 1 exactly as printed in the paper: per round, take the k
    highest-degree nodes of the current graph (degree inside the current graph,
    ties by node index), append them to pi, remove them, append every connected
    component other than the largest to pi in decreasing order of size (ties by
    smallest node index; nodes inside a component in index order), and continue
    on the largest component. k = max(1, floor(0.001 * n)), fixed per community."""
    k = max(1, int(0.001 * n))
    adj = [set() for _ in range(n)]
    for u, v in edges:
        if u != v:
            adj[u].add(v); adj[v].add(u)
    pi = []
    cur = set(range(n))
    while len(cur) >= k and cur:
        deg = {x: sum(1 for y in adj[x] if y in cur) for x in cur}
        H = sorted(cur, key=lambda x: (-deg[x], x))[:k]
        pi.extend(H)
        rest = cur.difference(H)
        seen = set(); comps = []
        for s in sorted(rest):
            if s in seen:
                continue
            comp = [s]; seen.add(s); stack = [s]
            while stack:
                x = stack.pop()
                for y in adj[x]:
                    if y in rest and y not in seen:
                        seen.add(y); comp.append(y); stack.append(y)
            comps.append(sorted(comp))
        if not comps:
            cur = set(); break
        comps.sort(key=lambda c: (-len(c), c[0]))
        for c in comps[1:]:
            pi.extend(c)
        cur = set(comps[0])
    pi.extend(sorted(cur))
    perm = [0] * n
    for newi, oldi in enumerate(pi):
        perm[oldi] = newi
    return perm


def work(item):
    from scipy.sparse import coo_matrix
    from utils import slashburn
    label, n, edges = item
    t = time.time()
    ident = list(range(n))
    b_o, c_o = block_stats(edges, ident)
    b_d, c_d = block_stats(edges, degree_perm(n, edges))
    if edges:
        rows = [u for u, v in edges] + [v for u, v in edges]
        cols = [v for u, v in edges] + [u for u, v in edges]
        A = coo_matrix(([1] * len(rows), (rows, cols)), shape=(n, n))
        perm, _ = slashburn(A)
    else:
        perm = ident
    assert sorted(perm) == ident
    b_s, c_s = block_stats(edges, perm)
    p1 = algorithm1_perm(n, edges)
    assert sorted(p1) == ident
    b_a, c_a = block_stats(edges, p1)
    return label, n, len(edges), b_o, b_d, b_s, c_o, c_d, c_s, round(time.time() - t, 3), b_a, c_a


def main():
    os.chdir(RUN)
    from generator_community_to_graph import load_graph
    t0 = time.time()
    membership = json.load(open('node_community.json'))
    comm_nodes = defaultdict(list)
    for nd, c in membership.items():
        comm_nodes[c].append(nd)
    allGraph = load_graph('medium/graph2.pkl')
    items = []
    for label, nodes in comm_nodes.items():
        gid = int(label.split('.')[0])
        G = allGraph.get(gid)
        if G is None:
            continue
        nodes = [x for x in nodes if G.has_node(x)]
        if not nodes:
            continue
        idx = {x: i for i, x in enumerate(nodes)}
        sub = G.subgraph(nodes)
        edges = [(idx[u], idx[v]) for u, v in sub.edges()]
        items.append((label, len(nodes), edges))
    del allGraph
    print('PREP_DONE communities=%d sec=%.1f' % (len(items), time.time() - t0), flush=True)
    items.sort(key=lambda it: -len(it[2]))  # largest first for load balance
    tot = defaultdict(int)
    slowest = []
    done = 0
    with Pool(WORKERS) as pool:
        for r in pool.imap_unordered(work, items, chunksize=4):
            label, n, m, b_o, b_d, b_s, c_o, c_d, c_s, sec, b_a, c_a = r
            tot['blocks_algorithm1'] += b_a
            tot['tcg_bytes_algorithm1'] += c_a + len(label) + 2
            tot['blocks_no_reorder'] += b_o
            tot['blocks_degree'] += b_d
            tot['blocks_slashburn'] += b_s
            # stored line = label + ' ' + block string + '\n', as in storage_fast2.py
            line_extra = len(label) + 2
            tot['tcg_bytes_no_reorder'] += c_o + line_extra
            tot['tcg_bytes_degree'] += c_d + line_extra
            tot['tcg_bytes_slashburn'] += c_s + line_extra
            if b_s < b_d: tot['comms_slashburn_fewer'] += 1
            elif b_s > b_d: tot['comms_slashburn_more'] += 1
            else: tot['comms_equal'] += 1
            slowest.append((sec, label, n, m))
            done += 1
            if done % 2000 == 0:
                print('progress %d/%d sec=%.1f' % (done, len(items), time.time() - t0), flush=True)
    slowest.sort(reverse=True)
    res = dict(tot)
    res['communities'] = done
    bo = res['blocks_no_reorder']
    res['reduction_degree_pct'] = round((1 - res['blocks_degree'] / bo) * 100, 3)
    res['reduction_slashburn_pct'] = round((1 - res['blocks_slashburn'] / bo) * 100, 3)
    res['reduction_algorithm1_pct'] = round((1 - res['blocks_algorithm1'] / bo) * 100, 3)
    res['algorithm1_vs_degree_pct'] = round((res['blocks_algorithm1'] / res['blocks_degree'] - 1) * 100, 3)
    res['slashburn_vs_degree_pct'] = round((res['blocks_slashburn'] / res['blocks_degree'] - 1) * 100, 3)
    res['slowest_communities'] = slowest[:5]
    res['sum_community_sec'] = round(sum(s[0] for s in slowest), 1)
    res['wall_sec'] = round(time.time() - t0, 1)
    with open('reorder_full.json', 'w') as f:
        json.dump(res, f, indent=2)
    print('REORDER_DONE', json.dumps(res), flush=True)


if __name__ == '__main__':
    main()
