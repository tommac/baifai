"""Translation and mutation tests for the two pinned guest VM images.

The guest inspector, the mapping from typed SSA to the projection, and
the shared primitive/callee semantics are trusted. No proof cache or
serialized claim is used. Run via make loader-reuse with full Git history.
"""
from copy import deepcopy
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import tempfile

from guarantees import digest, require
from self_proof_lean import VERSION

ROOT = Path(__file__).resolve().parents[1]
VM = ROOT / 'toolchain/vm_host.bfc'
THEORY = Path(__file__).with_suffix('.lean')
RELEASE = '40df4c391ed27baa7a20e80c75a889668169eeb2'
GUEST = 'e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb'
BEFORE = ('fcac1c54b523c6a5be91dbe98711fb010c15e543c758f2102a3b159e89feaa34',
          '8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828')
AFTER = ('9dce42852cb974b7cbe2cb4bb84baea99814a910ec5d5673853f9ecc84eb63c1',
         '559d516914a8c39fa11a0e15c979cf3ac81f953b98b28fdd04a6c9e22fcb43e4')
RUN = 'run_module_tests_internal'
PUBLIC = ('run_bf_opts_json', 'run_bf_selected_json')
INTERNAL = ('replay_guest_tests', 'bootstrap_verify_full', 'serve_dispatch')
INDEX = 'build_type_index_loop'
CHECK = 'check_module_static'
TRAVERSE = 'check_module_nodes_loop'


def wire(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'))


def expand(doc):
    """Type-pool numbers are local to one compilation. Compare structural types."""
    def type_of(x):
        return doc['type_pool'][x] if type(x) is int else x
    fs = {}
    for f in doc['declarations']:
        name = f['bind']
        require(f['k'] in ('fn', 'test') and not f['eff'] and name not in fs, name)
        fs[name] = f
        f['in'] = list(map(type_of, f['in']))
        f['out'] = type_of(f['out'])
        for r in ('body', 'pre', 'post', 'dec'):
            if r not in f:
                continue
            for b in f[r]['b']:
                b['p'] = list(map(type_of, b['p']))
                for i in b['i']:
                    for j in {'list_new': [2], 'list_of': [2], 'map_new': [2, 3], 'inj': [3]}.get(i[1], []):
                        i[j] = type_of(i[j])
    return fs


def observations(fs):
    """Confinement check. A value containing Module may be copied, carried in
    tuple slot zero, passed to another checked position or projected. Never
    allow a direct read of the old types, a comparison, or a control use.
    Check back edges against their declared parameters, including loop fuel.
    """
    module = fs[TRAVERSE]['in'][0]

    def depth(t):
        if t == module:
            return 0
        if isinstance(t, dict) and 'tuple' in t and t['tuple']:
            d = depth(t['tuple'][0])
            if d is not None:
                return d + 1
        return None

    seen, reads, todo = set(), [], [TRAVERSE]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        f = fs[name]
        require(set(f) == {'bind', 'in', 'out', 'eff', 'k', 'body'}, name)
        blocks = f['body']['b']
        tags = {'$'+str(i): depth(t) for i, t in enumerate(f['in'])}

        def mark(x):
            if isinstance(x, str) and x.startswith(('$', '%', '^')):
                return tags[x]
            return None

        for pc, b in enumerate(blocks):
            for j, t in enumerate(b['p']):
                tags['^'+str(j)] = depth(t)
            require(mark(b.get('dec')) is None, name)
            for reg, op, *args in b['i']:
                result = None
                used = [None] if op in ('const_str', 'const_bytes') else [mark(x) for x in args]
                if op == 'call':
                    callee = fs[args[0][1:]]
                    require(used[1:] == list(map(depth, callee['in'])), (name, op, reg))
                    if any(d is not None for d in used):
                        todo.append(callee['bind'])
                        result = depth(callee['out'])
                elif op == 'copy':
                    result, = used
                elif op == 'tup':
                    require(all(d is None for d in used[1:]), (name, reg))
                    if used[0] is not None:
                        result = used[0] + 1
                elif op == 'proj' and used[1] is not None:
                    if used[1] == 0:
                        require(args[0] in (3, 6), ('unmodeled module observation', name, pc, reg))
                        reads.append((name, args[0]))
                    elif args[0] == 0:
                        result = used[1] - 1
                else:
                    require(all(d is None for d in used), (name, pc, reg, op))
                tags['%'+str(reg)] = result
            t = b['t']
            if t[0] == 'ret':
                require(mark(t[1]) == depth(f['out']), name)
                continue
            require(t[0] in ('jmp', 'br', 'match'), t)
            if t[0] != 'jmp':
                require(mark(t[1]) is None, name)
            for dst, *args in (t[2] if t[0] == 'match' else t[2:] if t[0] == 'br' else t[1:]):
                incoming = ([None] if t[0] == 'match' else []) + list(map(mark, args))
                require(incoming == list(map(depth, blocks[dst]['p'])), (name, dst))
    require(sorted(reads) == [(TRAVERSE, 3), ('check_one_node', 6), ('chk_inst_op', 3)], reads)
    return len(seen)


def control(action, label):
    try:
        action()
    except AssertionError:
        return
    raise AssertionError('undetected change: ' + label)


class Terms:
    """Compare every path through the changed acyclic code as an expression DAG.
    Keep unknown decisions, return values and ordered checks/VM invocations.
    Only use the fixed-point theorem when the *actual* full comparison holds.
    """
    def __init__(self):
        self.nodes = []
        self.ids = {}

    def term(self, *key):
        if key not in self.ids:
            self.ids[key] = len(self.nodes)
            self.nodes.append(key)
        return self.ids[key]

    def paths(self, fs, name, inputs, stable, trace=(), *, loop=False):
        t, nodes = self.term, self.nodes
        fn = fs[name]
        blocks = fn['body']['b']
        require(len(inputs) == len(fn['in']), name)
        contracts = {'pre', 'dec'} if name == 'verify_module_hashes_loop' else set()
        require(fn.keys() & {'pre', 'post', 'dec'} == contracts, name)
        env = {'$'+str(i): x for i, x in enumerate(inputs)}
        zero, empty, empty_map = t('lit','0'), t('list_of', t('lit','"str"')), t('map_new', t('lit','"bytes"'), t('lit','"bool"'))
        if name == RUN:
            # Pick the successful decode on this path, including the legacy
            # dispatcher, whose input is a workspace value, not argument 0.
            loads = [v for v in trace if nodes[v][0] == '@decode_bf_module']
            decoded = t('payload', 1, loads[-1]) if loads else t('no-decode')
            initial = t('@'+CHECK, decoded)
            checked = t('proj', 0, initial)

        def seed(m):
            return t('@init_type_pool', t('proj', 2, m))

        def block(pc, params, env, trace, visited):
            if pc in visited:
                require(loop and pc == 1, ('unexpected back edge', name, pc))
                yield trace, t('next', *params)
                return
            if loop and pc == 1:
                # Check one arbitrary iteration, not just the initial index.
                trace += (t('entry', *params),)
                params = [t('phi', i) for i in range(len(params))]
            b = blocks[pc]
            require(len(params) == len(b['p']), (name, pc))
            env = dict(env)
            def arg(x):
                if isinstance(x, str) and re.fullmatch(r'[$^%][0-9]+', x):
                    return params[int(x[1:])] if x[0] == '^' else env[x]
                return t('lit', wire(x))

            def rest(pos, trace):
                for j in range(pos, len(b['i'])):
                    dst, op, *raw = b['i'][j]
                    key = '%'+str(dst)
                    if op == 'copy':
                        v = arg(raw[0])
                    elif op == 'proj':
                        ix, obj = raw[0], arg(raw[1])
                        source = nodes[obj]
                        if source[0] == 'tup':
                            v = source[ix+1]
                        elif source[0] == '@'+CHECK and ix == 2:
                            v = seed(source[1])  # verified by projection()
                        elif ix == 4 and source[:2] == ('proj', 0) and nodes[source[2]][0] == '@'+CHECK:
                            v = t('proj', ix, nodes[source[2]][1])  # frameExact
                        else:
                            v = t('proj', ix, obj)
                    elif op == 'inj':
                        v = t('inj', raw[0], arg(raw[2]))
                    elif op == 'call':
                        call, args = raw[0], list(map(arg, raw[1:]))
                        if call == '@'+RUN:
                            for tr, val in self.paths(fs, RUN, args, stable, trace):
                                env[key] = val
                                yield from rest(j+1, tr)
                            return
                        v = t(call, *args)
                        if call == '@resolve_targets_filter_loop' and args[1:] == [empty, zero]:
                            v = t('inj', 1, empty_map)
                        elif call == '@'+CHECK and name == RUN and stable and args == [checked] and initial in trace:
                            require(len(fs[CHECK]['out']['tuple']) == 2,
                                    'candidate repeated a proven stable check')
                            v = initial
                        elif call in ('@'+CHECK, '@decode_bf_module', '@resolve_targets_filter_loop',
                                      '@run_tests_exec_loop', '@collect_ordered_tests', '@compute_program_id'):
                            trace += (v,)
                    elif op == 'list_len' and arg(raw[0]) == empty:
                        v = zero
                    elif op == 'gt' and list(map(arg, raw)) == [zero, zero]:
                        v = t('lit','false')
                    elif name == RUN and op == 'eq':
                        require(list(map(arg, raw)) == [seed(decoded), seed(checked)], 'wrong reuse key')
                        v = t('lit', wire(stable))
                    elif op in ('const_str', 'const_bytes'):
                        v = t(op, wire(raw))
                    else:
                        v = t(op, *map(arg, raw))
                    env[key] = v
                end = b['t']
                if end[0] == 'ret':
                    yield trace, arg(end[1])
                    return
                require(end[0] in ('jmp','br','match'), end)
                choices = end[2] if end[0] == 'match' else end[2:] if end[0] == 'br' else end[1:]
                for i, (dst, *args) in enumerate(choices):
                    tr, passed = trace, list(map(arg, args))
                    if end[0] != 'jmp':
                        k = arg(end[1])
                        cond = nodes[k]
                        if end[0] == 'match' and cond[0] == 'inj':
                            if i != cond[1]:
                                continue
                            passed.insert(0, cond[2])
                        elif end[0] == 'br' and cond in [('lit','true'), ('lit','false')]:
                            if (i == 0) != (cond[1] == 'true'):
                                continue
                        else:
                            tr += (t(end[0], k, i),)
                            if end[0] == 'match':
                                passed.insert(0, t('payload', i, k))
                    yield from block(dst, passed, env, tr, visited | {pc})
            yield from rest(0, trace)
        yield from block(0, [], env, trace, set())


def compare(old, new):
    require(old.keys() == new.keys(), 'function set')
    changed = {name for name in old if wire(old[name]) != wire(new[name])}
    require(changed == {RUN, INDEX, CHECK, *PUBLIC, *INTERNAL}, ('other changes', changed))
    for name in changed - {RUN, CHECK}:
        require(wire(old[name]['in']) == wire(new[name]['in']) and
                wire(old[name]['out']) == wire(new[name]['out']), name)
    # The extra return field is private to the runner. All other clients
    # project only the unchanged fields. Reject forwarding the whole tuple.
    require(new[CHECK]['in'] == old[CHECK]['in'] and new[CHECK]['out']['tuple'] ==
            old[CHECK]['out']['tuple'] + [new['init_type_pool']['out']], 'static ABI')
    for name in new.keys() - {RUN}:
        blocks = new[name]['body']['b']
        refs = {'%'+str(i[0]) for b in blocks for i in b['i'] if i[1:3] == ['call', '@'+CHECK]}
        if refs:
            for b in blocks:
                require(not any('"' + r + '"' in wire(b['t']) for r in refs)
                        and b.get('dec') not in refs, name)
                for i in b['i']:
                    if any(isinstance(arg, str) and arg in refs for arg in i[2:]):
                        require(i[1] == 'proj' and i[2] in (0, 1), (name, i))
    # Zero targets: entry, i=0 >= 0, return the initial empty map.
    a, b, c = new['resolve_targets_filter_loop']['body']['b'][:3]
    require(a['i'] == [[0,'map_new','bytes','bool'],[1,'call','@pos_or0','$2']]
            and a['t'] == ['jmp',[1,0,'%0','%1']] and b['i'] ==
            [[2,'copy','^0'],[3,'copy','^1'],[4,'copy','^2'],[5,'ge','%2','$2']]
            and b['t'] == ['br','%5',[2],[3]] and c['i'][0][:3] == [6,'inj',1]
            and c['i'][0][4:] == ['%3'] and c['t'] == ['ret','%6'], 'empty target resolution')
    require(old[INDEX]['body']['b'][1]['dec'] == new[INDEX]['body']['b'][1]['dec'] == '^2'
            and new[INDEX]['body']['b'][1]['loop'] is True, 'index measure')
    # Equality alone would allow a return to the double check. Enforce the
    # saved work without relying on timing thresholds.
    for fs, expected in ((old, 2), (new, 1)):
        require(sum(i[1:3] == ['call', '@hash_ty_bytes']
                    for b in fs[INDEX]['body']['b'] for i in b['i']) == expected, 'type key count')
    paths = {}
    for name in (*PUBLIC, *INTERNAL, INDEX):
        dag = Terms()
        inputs = [dag.term('argument', i) for i in range(len(old[name]['in']))]
        for fixed in (False, True) if name in (*PUBLIC, 'serve_dispatch') else (False,):
            def results(fs):
                return list(dag.paths(fs, name, inputs, fixed, loop=name == INDEX))
            x, y = results(old), results(new)
            require(x and x == y, (name, fixed, 'different path, refusal, call or result',len(x),len(y)))
            paths[name] = len(x)
    return paths


def projection(fs, *, extended=True):
    """Check all successful loader paths and the three normalization results
    against the field/reader order used by the kernel statements."""
    dag = Terms()
    t = dag.term
    def lit(x):
        return t('lit', wire(x))

    def proj(i, v):
        return t('proj', i, v)

    def ok(v):
        return t('payload', 1, v)

    def passed(v):
        return t('match', v, 1)

    def absent(v):
        return t('br', v, 1)

    def paths(name, *args):
        return list(dag.paths(fs, name, args, False))

    def accepts(name, *args):
        return [(tr, v) for tr, v in paths(name, *args) if dag.nodes[v][:2] != ('inj', 0)]

    raw, flags = t('input'), t('flags')
    size = t('bytes_len', raw)
    pos, end = t('offset'), t('end')
    for name, op, args, default in [
            ('byte_u', 'byte_at', [raw, pos], lit(0)),
            ('slice_u', 'bytes_slice', [raw, pos, end], t('const_bytes', wire([''])))]:
        opval = t(op, *args)
        require(paths(name, *args) == [((t('match', opval, 0),), default),
                                      ((passed(opval),), ok(opval))], name)
    bounds = t('or', t('lt', pos, lit(0)), t('ge', pos, size))
    byte = t('tup', t('@byte_u', raw, pos), t('wadd', pos, lit(1)))
    require(accepts('r_u8', raw, pos) == [((absent(bounds),), t('inj', 1, byte))], 'byte bounds')
    for name, subread, shift in [('r_u16_le', '@r_u8', 8), ('r_u32_le', '@r_u16_le', 16)]:
        lo = t(subread, raw, pos)
        hi = t(subread, raw, proj(1, ok(lo)))
        joined = t('bit_or', proj(0, ok(lo)), t('shl', proj(0, ok(hi)), lit(shift)))
        require(accepts(name, raw, pos) == [
            ((passed(lo), passed(hi)), t('inj', 1, t('tup', joined, proj(1, ok(hi)))))], name)
    u16 = t('@r_u16_le', raw, lit(8))
    reserved = t('@r_u16_le', raw, lit(10))
    count = t('@r_u32_le', raw, lit(12))
    payload = t('@slice_u', raw, lit(48), size)
    mask = t('bit_xor', lit(65535), lit(7))
    header = (absent(t('gt', size, lit(67108864))), absent(t('lt', size, lit(48))),
              absent(t('ne', t('@slice_u', raw, lit(0), lit(7)), t('const_bytes', wire(['42414946414900'])))),
              absent(t('ne', t('@byte_u', raw, lit(7)), lit(2))),
              passed(u16), passed(reserved), passed(count),
              absent(t('ne', t('bit_and', proj(0, ok(u16)), mask), lit(0))),
              absent(t('ne', proj(0, ok(reserved)), lit(0))),
              absent(t('ne', t('wadd', lit(48), proj(0, ok(count))), size)),
              absent(t('ne', t('@sha256_digest', payload), t('@slice_u', raw, lit(16), lit(48)))))
    require(accepts('decode_bf_module', raw) == [(header, t('@decode_bf_payload', payload, proj(0, ok(u16))))],
            'header checks')

    def bit(k):
        return t('ne', t('bit_and', flags, lit(k)), lit(0))

    def read(name, *args):
        call = t('@'+name, raw, *args)
        trail.append(passed(call))
        return ok(call)

    def table(name, cursor, *args):
        n = read('r_count', cursor)
        return read('r_'+name+'_loop', proj(1, n), proj(0, n), *args)

    expected = []
    for cert in (True, False):
        trail = []
        ir = read('r_u32_le', lit(0))
        trail.append(absent(t('ne', proj(0, ir), lit(2))))
        name = read('r_raw_str', proj(1, ir))
        types = table('types', proj(1, name), bit(8))
        strings = table('strings', proj(1, types))
        blobs = table('blobs', proj(1, strings))
        ids = table('nodes', proj(1, blobs), t('@type_count', proj(0, types), bit(8)),
                    proj(0, strings), proj(0, blobs), bit(16))
        ns = proj(0, ids)
        aliases = table('aliases', proj(1, ids), proj(0, strings), ns)
        trail.append(passed(t('@check_sizes', proj(0, types), ns, proj(0, aliases))))
        trail.append(t('br', bit(2), int(not cert)))
        end = proj(2, aliases)
        if cert:
            r = table('certs', end, ns)
            claims, end = proj(0, r), proj(1, r)
        else:
            claims = t('map_new', lit('bytes'), lit({'tuple':['i64','str']}))
        trail.extend([absent(t('ne', end, size)), passed(t('@verify_module_hashes', proj(0, types), ns))])
        module = t('tup', proj(0, name), flags, proj(0, types), ns, proj(0, aliases), claims, proj(1, aliases))
        holes = t('@module_has_holes', module)
        trail.append(absent(t('ne', holes, bit(1))))
        keys = t('map_keys', ns)
        total = t('@check_total_proven_flag_loop', ns, claims, keys, t('list_len', keys))
        expected.append((tuple(trail + [t('br', bit(4), 0), absent(holes), passed(total)]), t('inj', 1, module)))
        expected.append((tuple(trail + [absent(bit(4))]), t('inj', 1, module)))
    require(accepts('decode_bf_payload', raw, flags) == expected, 'payload checks')

    # Accepted v2 flags exclude the unknown-type extension. The high half
    # of the reference bound is zero. Check the construction of the prefix,
    # the mask and both branches, even the one excluded by 'earlier'.
    prior = t('prior')
    count_read = t('@r_uleb', raw, pos)
    number = proj(0, ok(count_read))
    require(accepts('r_count', raw, pos) == [
        ((passed(count_read), absent(t('gt', number, lit(1000000)))), t('inj', 1, ok(count_read)))],
        'collection limit')
    require(paths('type_count', prior, lit(False)) == [((), t('list_len', prior))], 'type prefix')
    out = t('or', t('lt', number, lit(0)), t('ge', number, t('bit_and', prior, lit(4294967295))))
    sentinel = t('eq', t('wadd', number, lit(1)), t('ushr', prior, lit(32)))
    require(accepts('r_type_ref', raw, pos, prior) == [
        ((passed(count_read), absent(out), t('br', sentinel, 0)),
         t('inj', 1, t('tup', lit(-1), proj(1, ok(count_read))))),
        ((passed(count_read), absent(out), absent(sentinel)), t('inj', 1, ok(count_read)))], 'type bounds')

    def calls(name, callees):
        return [i[2:] for b in fs[name]['body']['b'] for i in b['i']
                if i[1] == 'call' and i[2] in callees]
    require(calls('r_types_loop', {'@type_count', '@r_one_type_ent'}) ==
            [['@type_count', '%4', '$3'], ['@r_one_type_ent', '$0', '%3', '%9', '$3']] and
            [i[-1] for i in calls('r_one_type_ent', {'@r_type_ref', '@r_type_refs_loop'})] == ['$2']*5
            and calls('r_type_refs_loop', {'@r_type_ref'}) == [['@r_type_ref', '$0', '%3', '$3']],
            'forward reference')
    for name, decs in [('hash_ty_bytes', 4), ('hash_ty_children_loop', 1)]:
        instructions = [i for b in fs[name]['body']['b'] for i in b['i']]
        fuel = ['%'+str(i[0]) for i in instructions if i[1:] == ['wsub', '$0', 1]]
        uses = [i[2] if i[1] == 'call_self' else i[3] for i in instructions
                if i[1] == 'call_self' or i[1:3] in (['call', '@hash_ty_bytes'], ['call', '@hash_ty_children_loop'])]
        require(len(fuel) == decs and uses == fuel, 'changed type walk step')
    require(fs['hash_ty_bytes']['body']['b'][0]['i'][0] == [0, 'le', '$0', 8]
            and fs['walk_steps']['body']['b'][0]['i'] == [
                [0, 'lt', '$0', 0], [1, 'sel', '%0', 0, '$0'], [2, 'gt', '%1', 100000000000],
                [3, 'sel', '%2', 100000000000, '%1'], [4, 'wmul', '%3', 2], [5, 'wadd', '%4', 16]],
            'walk allowance')

    # All keys originate in this node map. Traverse one arbitrary sibling
    # iteration, both accepted node shapes and every recursive scan edge.
    types, nodes, keys, seen = (t(k) for k in ('types', 'nodes', 'keys', 'seen'))
    group, count = t('group'), t('count')
    empty = t('map_new', lit('bytes'), lit('bool'))
    scan = 'verify_module_hashes_loop'
    fold = '__comb.fold.group_passed.y.M_y_b_.'
    require(paths('verify_module_hashes', types, nodes) == [
        ((), t('@'+scan, types, nodes, t('map_keys', nodes), lit(0), empty))], 'initial node scan')
    require(paths('group_passed', seen, pos) == [((), t('map_put', seen, pos, lit(True)))],
            'cache insertion')
    i, acc = t('phi', 0), t('phi', 1)
    item = t('list_get', group, i)
    entry = t('entry', lit(0), seen)
    more = t('lt', i, t('list_len', group))
    branch = t('br', more, 0)
    require(list(dag.paths(fs, fold, [group, seen], False, loop=True)) == [
        ((entry, branch, t('match', item, 0)), acc),
        ((entry, branch, passed(item)), t('next', t('add', i, lit(1)), t('@group_passed', acc, ok(item)))),
        ((entry, absent(more)), acc)], 'cache fold')

    entry = t('entry', lit(0), t('list_new', lit(fs['get_map_node']['out'])), t('@pos_or0', count))
    done = t('ge', i, count)
    sibling = t('@get_bytes', group, i)
    found = t('map_get', nodes, sibling)
    consistent = t('eq', proj(5, ok(found)), group)
    inc = t('wadd', i, lit(1))
    pushed = t('list_push', acc, t('@get_map_node', nodes, sibling))
    gather = list(dag.paths(fs, 'gather_scc_nodes', [nodes, group, count], False, loop=True))
    require([(tr, r) for tr, r in gather if dag.nodes[r][:2] != ('inj', 0)] == [
        ((entry, t('br', done, 0)), t('inj', 1, acc)),
        ((entry, absent(done), passed(found), t('br', consistent, 0)),
         t('next', inc, pushed, t('@pos_or0', t('wsub', count, inc))))], 'sibling consistency')

    at = t('list_get', keys, pos)
    key = ok(at)
    lookup = t('map_get', nodes, key)
    nd = ok(lookup)
    members = proj(5, nd)
    n = t('list_len', members)
    own = absent(t('ne', proj(0, nd), key))
    alone = t('eq', n, lit(0))
    single = t('eq', t('@standalone_node_id', types, nd), key)
    inside = t('@bytes_list_contains', members, n, key)
    siblings = t('@gather_scc_nodes', nodes, members, n)
    same = t('eq', t('@scc_node_ids', types, ok(siblings)), members)
    success = t('inj', 1, lit(None))
    require([(tr, r) for tr, r in accepts('verify_one_node_hash', types, nodes, key)
             if tr[0] == passed(lookup)] == [
        ((passed(lookup), own, t('br', alone, 0), t('br', single, 0)), success),
        ((passed(lookup), own, absent(alone), absent(t('lt', n, lit(2))),
          absent(t('not', inside)), passed(siblings), t('br', same, 0)), success)], 'node acceptance')

    hit = t('map_get', seen, key)
    check = t('@verify_one_node_hash', types, nodes, key)
    def advance(s):
        return t('call_self', types, nodes, keys, t('add', pos, lit(1)), s)
    expected = [((t('match', at, 0),), success)]
    for tag, cached in [(0, lit(False)), (1, ok(hit))]:
        prefix = (passed(at), passed(lookup), t('match', hit, tag))
        skip = t('and', cached, t('eq', proj(0, nd), key))
        expected.extend([
            ((*prefix, t('br', skip, 0)), advance(seen)),
            ((*prefix, absent(skip), t('match', check, 0)), t('inj', 0, t('payload', 0, check))),
            ((*prefix, absent(skip), passed(check)), advance(t('@'+fold, members, seen)))])
    require([(tr, r) for tr, r in paths(scan, types, nodes, keys, pos, seen)
             if len(tr) == 1 or tr[1] == passed(lookup)] == expected, 'node scan or refusal')

    pool = t('@init_type_pool', proj(2, raw))
    keys = t('map_keys', proj(3, raw))
    result = t('@'+TRAVERSE, raw, keys, t('list_len', keys), proj(0, pool), proj(1, pool))
    fields = [proj(i, raw) for i in range(7)]
    fields[2] = proj(0, result)
    normalized = t('tup', *fields)
    errors = proj(1, result)
    any_errors = t('gt', t('list_len', errors), lit(0))
    briefs = t('@briefs_of', normalized, keys)
    diag = lit(fs[CHECK]['out']['tuple'][1]['list'])
    def report(ds):
        return t('tup', normalized, ds, pool) if extended else t('tup', normalized, ds)

    require(paths(CHECK, raw) == [
        ((t('br', any_errors, 0),), report(errors)),
        ((absent(any_errors), t('match', briefs, 0)),
         report(t('list_of', diag, t('payload', 0, briefs)))),
        ((absent(any_errors), passed(briefs)), report(t('list_of', diag)))],
        'normalization or diagnostics')


def mutants(old, new):
    """Damage the inspected instructions *after* pinning so a digest check
    cannot account for rejection of these controls."""
    def paths(fs):
        compare(old, fs)

    payload = 'decode_bf_payload'
    changes = [
        (projection, 'r_type_ref', 2, 5, 1, 'gt', 'forward reference allowed'),
        (projection, 'r_types_loop', 3, 1, 5, '$2', 'whole table instead of prefix'),
        (projection, 'hash_ty_children_loop', 3, 1, 3, 2, 'different fuel consumption'),
        (projection, 'walk_steps', 0, 5, 3, 8, 'shorter walk'),
        (projection, 'verify_module_hashes_loop', 6, 3, 3, True, 'unchecked cached ID'),
        (projection, 'verify_module_hashes_loop', 10, 3, 4, '$1', 'wrong cache source'),
        (projection, 'verify_one_node_hash', 11, 0, 4, '$0', 'missing membership test'),
        (projection, 'gather_scc_nodes', 5, 1, 2, '$1', 'unchecked sibling list'),
        (projection, 'verify_one_node_hash', 15, 2, 2, '%3', 'unchecked group digest'),
        (projection, 'group_passed', 0, 0, 4, False, 'lost cache insert'),
        (projection, 'r_u8', 2, 1, 3, 0, 'stuck byte cursor'),
        (projection, 'r_u16_le', 4, 3, 3, 7, 'wrong flag shift'),
        (projection, 'r_u32_le', 4, 3, 3, 8, 'wrong size shift'),
        (projection, 'decode_bf_module', 20, 3, 3, '%66', 'digest compared with itself'),
        (projection, payload, 26, 2, 2, '@other', 'missing table bounds'),
        (projection, payload, 37, 0, 2, '@other', 'missing node integrity'),
        (projection, payload, 39, 5, 7, '%110', 'wrong certificates'),
        (projection, payload, 39, 11, 2, '%116', 'ignored holes'),
        (projection, payload, 51, 3, 2, '@other', 'missing total proof'),
        (projection, CHECK, 0, 15, 4, '%0', 'discarded interned types'),
        (projection, CHECK, 2, 0, 3, '$0', 'briefs on the original module'),
        (projection, CHECK, 6, 1, 4, '%7', 'incorrect seed'),
        (observations, 'chk_inst_op', 156, 2, 2, 2, 'raw type read in deep callee'),
        (paths, INDEX, 4, 0, 4, 0, 'wrong index on miss'),
        (paths, INDEX, 4, 3, 2, '@hash_ty_bytes', 'second key calculation'),
        (paths, RUN, 3, None, 1, False, 'ignored diagnostics'),
        (paths, RUN, 19, 1, 2, '%36', 'vacuous pool comparison'),
        (paths, RUN, 21, None, 1, True, 'skipped fallback'),
        (paths, RUN, 21, None, 1, False, 'restored redundant check'),
        (paths, RUN, 23, 4, 3, '%36', 'stale fallback pool'),
        (paths, PUBLIC[1], 2, 4, 2, 0, 'selection treated as bootstrap'),
        (paths, 'serve_dispatch', 76, 3, 2, 0, 'server skipped normalization'),
    ]
    for i, flag in enumerate(('IO', 'partial', 'trust', 'trace', 'steps', 'depth', 'metering', 'text')):
        changes.append((paths, PUBLIC[0], 2, 2, i+2, False if i == 6 else True if i < 4 else 0, flag))
    for test, name, pc, row, col, replacement, label in changes:
        fs = dict(new)
        fs[name] = deepcopy(new[name])
        block = fs[name]['body']['b'][pc]
        inst = block['t'] if row is None else block['i'][row]
        require(wire(inst[col]) != wire(replacement), label)
        inst[col] = replacement
        control(lambda: test(fs), label)
    return len(changes)


THEORY_SHA = 'ac4c8cd4efe1fab4cda57fad404cc388e25c3a9b78d2e80b6d0ffb72eb6ddf25'
CLAIMS = ('envelope', 'widths', 'joinExact', 'readers', 'flagsSmall', 'decoded', 'indexExact', 'seedExact',
          'frameExact', 'stable', 'normalization', 'runExact', 'earlier', 'walkBound', 'walkFuel', 'indexStop', 'sibling',
          'scanExact', 'nodeChecks', 'keyRequired', 'stopsExact', 'guardRequired')


def kernel(folder):
    script = folder / 'LoaderReuse.lean'

    def run(source):
        script.write_text(source)
        return subprocess.run(['lean', '+' + VERSION, '-j1', script.name], cwd=folder,
                              env=dict(os.environ, LEAN_PATH=str(folder)), text=True, timeout=90,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    source = THEORY.read_text()
    broken = run(source.replace('if r.2 = ready then', 'if True then'))
    require(broken.returncode == 1 and 'stable s m h' in broken.stdout and
            'is false' in broken.stdout and 'reuse witness' in broken.stdout, broken.stdout[:700])
    broken = run(source.replace('i ∈ seen ∧ v.keyOK i = true then', 'i ∈ seen then'))
    require(broken.returncode == 1 and 'is false' in broken.stdout and
            'memo mismatched' in broken.stdout, broken.stdout[:600])
    result = run(source)
    require(result.returncode == 0 and digest(script) == THEORY_SHA and
            'sorry' not in result.stdout, result.stdout[:1200])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        result.stdout, re.M)
    require([name for name, _ in claims] == ['LoaderReuse.'+k for k in CLAIMS], result.stdout)
    for name, uses in claims:
        require(set(re.split(r',\s*', uses)) <= {'', 'propext', 'Classical.choice', 'Quot.sound'}, name)
    return dict(version=VERSION, theory=THEORY_SHA, axioms=dict(claims), unconditional_reuse='refused', unchecked_group='refused')


def runs(cli, folder):
    import base64
    from zero_cases import FORGED

    def run(path, code, n, *options):
        proc = subprocess.run([cli, 'run', path, '--no-cache', '--full', '--json', *options],
                              cwd=ROOT, stdout=subprocess.PIPE, timeout=60)
        result = json.loads(proc.stdout)
        require(proc.returncode == int(bool(code)) and result['success'] is (not code)
                and not result.get('omitted') and len(result.get('tests', [])) == n, (path, code))
        errors = result.get('diagnostics', []) if not n else [
            r['diagnostic'] for r in result['tests'] if r.get('diagnostic')]
        require([e['code'] for e in errors] == ([code] * max(n, 1) if code else []), (path, errors))

    file = folder / 'fixture.bf'
    for name, code in [('good', None), ('registers in another order', 'E_MODULE_DECODE'),
                       ('a function outside its group', 'E_NODE_HASH_MISMATCH'),
                       ('an id of another body', 'E_NODE_HASH_MISMATCH')]:
        file.write_bytes(base64.b85decode(FORGED[name][0]))
        run(file, code, 0)
    # A refusal must leave the previously accepted workspace untouched.
    file.write_bytes(base64.b85decode(FORGED['an id of another body'][0]))
    session = [('load', {'path': 'examples/core.bf'}), ('run', {'full': True}),
               ('load', {'path': str(file)}), ('run', {'full': True})]
    requests = ''.join(wire(dict(id=i, method=name, params=params)) + '\n'
                       for i, (name, params) in enumerate(session))
    stream = subprocess.check_output([cli, 'serve'], cwd=ROOT, input=requests, text=True, timeout=60)
    replies = [json.loads(line) for line in stream.splitlines()]
    require([r['id'] for r in replies] == [0, 1, 2, 3] and
            [r['ok'] for r in replies] == [True, True, False, True] and
            replies[2]['error']['diagnostics'][0]['code'] == 'E_NODE_HASH_MISMATCH' and
            replies[1]['result']['success'] is True and len(replies[1]['result']['tests']) == 2 and
            replies[1]['result'] == replies[3]['result'], 'workspace changed on refused load')
    for offset, code in [(0, 'E_MODULE_MAGIC'), (16, 'E_MODULE_INTEGRITY')]:
        data = bytearray(base64.b85decode(FORGED['good'][0]))
        data[offset] ^= 1
        file.write_bytes(data)
        run(file, code, 0)
    run('examples/core.bf', None, 2)
    run('examples/core.bf', 'E_RESOURCE', 2, '--max-steps', '1')
    run('examples/core.bf', 'E_RESOURCE', 2, '--max-depth', '1')
    run('examples/io.bf', 'E_CAPABILITY', 1)
    run('examples/holes.bf', 'E_PARTIAL_MODULE', 2)
    run('examples/raytracer.bf', None, 3, '--allow-io', '--max-steps', '10000000')


def main(cli, guest):
    require(cli == ROOT / 'target/cli/baifai' and guest == ROOT / 'target/baifai/rebuilt.bf',
            'use the two-stage guest build')
    binary = digest(cli)

    def pinned():
        require(digest(VM) == AFTER[0] and digest(guest) == GUEST and digest(THEORY) == THEORY_SHA
                and digest(cli) == binary, 'review the exact source, compiler, runtime and proof')
        for stage in ('1', '2'):
            require(digest(cli.parent / stage / 'vm_host.bf') == AFTER[1] and
                    digest(cli.parent / stage / 'standalone') == binary, ('different stage', stage))

    def inspect(source, image, expected):
        require(digest(source) == expected[0], 'source pin')
        report = json.loads(subprocess.check_output([
            cli, 'self-build', source, image, '--compiler', guest, '--max-steps', '9000000000',
            '--cross-check', '--full', '--json'], cwd=ROOT, timeout=300))
        require(report['success'] is True and report['cross_checked'] is True and not report.get('omitted')
                and report['partial'] is False and report['compiler_sha256'] == GUEST
                and report['source_sha256'] == digest(source) == expected[0]
                and report['sha256'] == digest(image) == expected[1], 'guest image identity')
        doc = json.loads(subprocess.check_output([cli, 'inspect', image, '--source'], cwd=ROOT, timeout=90))
        require(set(doc) == {'name', 'aliases', 'ir_version', 'declarations', 'type_pool'} and
                doc['name'] == 'vm_host' and doc['ir_version'] == 2 and
                doc['aliases'] == {'MAX_SCOPE_VALUES': '@MAX_SCOPE_PARTS'} and
                len(doc['declarations']) == report['nodes'] == 752 and digest(image) == expected[1],
                'inspection metadata')
        return expand(doc)

    pinned()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        ref = folder / 'vm_host.bfc'
        ref.write_bytes(subprocess.check_output(['git', '--no-replace-objects', 'show',
                                                RELEASE + ':toolchain/vm_host.bfc'], cwd=ROOT))
        old = inspect(ref, folder / 'old.bf', BEFORE)
        new = inspect(VM, folder / 'new.bf', AFTER)
        projection(old, extended=False)
        projection(new)
        observed = observations(new)
        paths = compare(old, new)
        damaged = mutants(old, new)
        proof = kernel(folder)
        runs(cli, folder)
        pinned()
        print(json.dumps(dict(release=RELEASE, before=BEFORE, after=AFTER, compiler=GUEST, cli=binary,
                              inspected=len(new), traversal_functions=observed, paths_per_case=paths,
                              rejected_mutations=damaged, kernel=proof, runtime_tests=13,
                              scope='loader acceptance and normalization under shared operation semantics',
                              vm_refinement='unproven', native_refinement='unproven'), sort_keys=True))


if __name__ == '__main__':
    main(*[Path(arg).resolve() for arg in sys.argv[1:]])
