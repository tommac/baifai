"""The same answers from statements that say what a value is, instead of steps that work it out.

Runs three of the programs in pairs/ as Dripstone statements, compares every answer with the one Python returns, and
counts visible o200k_base tokens of the statements and of the Python functions they replace. This is a test harness.

  derived.py          run, compare and count. Needs target/dripstone/dripstone (make dripstone) and tiktoken

After the 18 cases it tries inputs that no case covers: every journey between two stops, with two rides added that
make the network go round in circles, and orders of other sizes.
"""
import dataclasses, importlib, json, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE.parents[1] / "target/dripstone/dripstone"
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE / "pairs")]
from pairs import bare, n, source  # noqa: E402

W, T, R = (importlib.import_module(m) for m in ("warehouse_inventory", "transit_router", "round_robin"))

# What the statements share. A program would say it once.
SHIP = "let ship=min(qty,item.hand)"
ROUTE = ("let t(k)=if(k=0,if(@='stop/Harbor',0,null),min(t(k-1),<ride/to.(min+from.t(k-1)))) let d=t(count(stop/)) "
         "let prev=<ride/to[min+from.d=^.d sort @ limit 1] let route=(prev.from.route|prev)")
FEWEST = ROUTE.replace("min+from", "1+from")
trip = lambda to: T.shortest_journey(T.NETWORK, "Harbor", to)

# (program, Python functions replaced, shared part, own part, Python's answer)
CASES = [
    ("warehouse_inventory", "Item OrderLine item_map", "", "scan item/ (hand<0 or point<0 or pack<1)", []),
    ("warehouse_inventory", "validate_order", "", "scan line/ (qty<1 or count(item.<line/item)>1 or item.hand=null)", []),
    ("warehouse_inventory", "Allocation allocate_order", SHIP, "scan line/ {} show item,qty,ship,qty-ship",
     W.allocate_order(W.STOCK, W.ORDER)),
    ("warehouse_inventory", "stock_after_order", SHIP, "scan item/ {} show @,hand-sum(<line/item.ship)",
     W.stock_after_order(W.STOCK, W.ORDER)),
    ("warehouse_inventory", "packs_needed reorder_plan", "", "scan item/ let short=point-hand+sum(<line/item.qty) "
     "let packs=floor((short+pack-1)/pack) short>0 show @,packs,packs*pack",
     W.reorder_plan(W.STOCK, {"A10": 8, "B20": 9, "C30": 2})),
    ("warehouse_inventory", "stock_valuation", "", "scan item/ show @,hand*cost\nscan item/ show sum(hand*cost)",
     W.stock_valuation(W.STOCK, W.COSTS)),
    ("warehouse_inventory", "fulfillment_rate", SHIP, "scan line/ {} show sum(ship),sum(qty)",
     W.fulfillment_rate(W.STOCK, W.ORDER)),
    ("transit_router", "Ride validate_network", "", "scan ride/ (min<1 or from=to or line='')", []),
    ("transit_router", "Journey departures shortest_journey", ROUTE, "scan 'stop/Museum' {} show d,route.(line,from,to,min)",
     [trip("Museum").minutes, trip("Museum").rides]),
    ("transit_router", "fewest_rides", FEWEST, "scan 'stop/Museum' {} show sum(route.min),route.(line,from,to,min)",
     (lambda j: [j.minutes, j.rides])(T.fewest_rides(T.NETWORK, "Harbor", "Museum"))),
    ("transit_router", "reachable_stops", ROUTE, "scan stop/ {} d<=10 sort d,@ show @,d", T.reachable_stops(T.NETWORK, "Harbor", 10)),
    ("transit_router", "line_changes", ROUTE, "scan 'stop/Museum' {} show count(route[from.prev!=null from.prev.line!=line])",
     [T.line_changes(trip("Museum"))]),
    ("transit_router", "journey_legs", ROUTE, "scan 'stop/Airport' {} let leg=if(from.prev.line=line,from.prev.leg,@) "
     "each r=route by r.leg show first(r.line),first(r.from),last(r.to),sum(r.min),count()", T.journey_legs(trip("Airport"))),
    ("transit_router", "direct_services", "", "scan ride/ from='stop/Old Town' to='stop/Museum' sort min,line show line,from,to,min",
     T.direct_services(T.NETWORK, "Old Town", "Museum")),
    ("round_robin", "check_results", "", "scan match/ (h<0 or a<0 or home.is=null or away.is=null)", []),
    ("round_robin", "TeamRow blank_row apply_result league_table", "",
     "scan team/ let m=(<match/home|<match/away)[h!=null] let gf=sum(<match/home.h)+sum(<match/away.a) "
     "let ga=sum(<match/home.a)+sum(<match/away.h) let won=count(<match/home[h>a])+count(<match/away[a>h]) "
     "let drawn=count(m[h=a]) let p=3*won+drawn sort -p,-(gf-ga),-gf,@ "
     "show @,count(m),won,drawn,count(m)-won-drawn,gf,ga,gf-ga,p", R.league_table(R.TEAMS, R.RESULTS)),
    ("round_robin", "remaining_fixtures", "", "scan match/ h=null show home,away", R.remaining_fixtures(R.TEAMS, R.RESULTS)),
    ("round_robin", "matches_for", "", "scan match/ h!=null (home=team/Aster or away=team/Aster) let at=home=team/Aster "
     "show if(at,away,home),if(at,'home','away'),if(at,h,a),if(at,a,h)", R.matches_for("Aster", R.TEAMS, R.RESULTS)),
]


def data():
    q = lambda s: "'" + str(s) + "'"
    out = [f"put item/{i.sku} name={q(i.name)} hand={i.on_hand} point={i.reorder_point} pack={i.pack_size} cost={W.COSTS[i.sku]}" for i in W.STOCK]
    out += [f"put line/{k} item=item/{l.sku} qty={l.quantity}" for k, l in enumerate(W.ORDER, 1)]
    out += [f"put {q('stop/' + s)} is=1" for s in T.stops(T.NETWORK)]
    out += [f"put ride/{k} line={r.line} from={q('stop/' + r.origin)} to={q('stop/' + r.destination)} min={r.minutes}" for k, r in enumerate(T.NETWORK, 1)]
    out += [f"put team/{t} is=1" for t in R.TEAMS]
    for k, (i, j, m) in enumerate(R.all_pairings(R.schedule(R.TEAMS)), 1):
        s = R.RESULTS.get((i, j))
        out.append(f"put match/{k} home=team/{m.home} away=team/{m.away}" + (f" h={s[0]} a={s[1]}" if s else ""))
    return "\n".join(out) + "\n"


def flat(v):
    if dataclasses.is_dataclass(v): v = dataclasses.astuple(v)
    if isinstance(v, (list, tuple)): return [y for x in v for y in flat(x)]
    return [re.sub(r"^(item|stop|team)/", "", v) if isinstance(v, str) else v]


def answer(db, text):
    p = subprocess.run([DB, db, text], capture_output=True, text=True)
    if p.returncode or p.stdout.startswith("!"): raise SystemExit(text + "\n" + p.stdout + p.stderr)
    out, dec = [], json.JSONDecoder()
    for line in p.stdout.splitlines():
        # A row starts with its name and version, or with the value it is grouped by. Keep it only if the statement asks for it.
        head = re.match(r'("[^"]*"|[^\s"@]+/[^\s"@]+)(@\d+)?(?: |$)', line)
        if head and (head[2] or " by " in text):
            if "show @" in text: out += flat(head[1].strip('"'))
            line = line[head.end():]
        while line and line != "none":
            v, at = dec.raw_decode(line); out += flat(v); line = line[at:].lstrip()
    return out


def functions(program, names):
    import ast
    text = bare(source(program, ".py")); lines = text.split("\n"); out = []
    for x in ast.parse(text).body:
        if getattr(x, "name", None) in names:
            out += lines[min([x.lineno] + [d.lineno for d in x.decorator_list]) - 1:x.end_lineno]
    return "\n".join(out)


def probe(db):
    """Other inputs, in both languages. Returns (tried, different)."""
    tried = bad = 0
    net = T.NETWORK + (T.Ride("Night", "Airport", "Harbor", 3), T.Ride("Blue", "Central", "Old Town", 1))
    for k, r in enumerate(net[len(T.NETWORK):], len(T.NETWORK) + 1):
        answer(db, f"put ride/{k} line={r.line} from='stop/{r.origin}' to='stop/{r.destination}' min={r.minutes}")
    for a in T.stops(net):
        for common, find, value in ((ROUTE, T.shortest_journey, "d"), (FEWEST, T.fewest_rides, "d")):
            got = answer(db, f"scan stop/ {common.replace('stop/Harbor', 'stop/' + a)} show @,{value}")
            for b, d in zip(got[::2], got[1::2]):
                j = find(net, a, b); want = j and (j.minutes if find is T.shortest_journey else len(j.rides))
                tried += 1; bad += d != want
    for sizes in ((18, 7, 3), (19, 8, 4), (1, 1, 1), (100, 100, 100)):
        lines = [W.OrderLine(i.sku, q) for i, q in zip(W.STOCK, sizes)]
        for k, l in enumerate(lines, 1): answer(db, f"set line/{k} qty={l.quantity}")
        for (_, names, common, own, _), want in zip(CASES[2:4] + CASES[6:7], (W.allocate_order(W.STOCK, lines), W.stock_after_order(W.STOCK, lines), W.fulfillment_rate(W.STOCK, lines))):
            tried += 1; bad += answer(db, own.replace("{}", common)) != flat(want)
    return tried, bad


def main():
    wrong, rows, shared = 0, {}, {}
    with tempfile.TemporaryDirectory() as db:
        subprocess.run([DB, db], input=data(), text=True, check=True, capture_output=True)
        for program, names, common, own, want in CASES:
            text = own.replace("{} ", common + " " if common else "")
            got, want = answer(db, text), flat(want)
            ok = got == want; wrong += not ok
            py, once, whole = n(functions(program, names.split())), n(own.replace("{} ", "")), n(text)
            row = rows.setdefault(program, [0, 0, 0]); row[0] += py; row[1] += once; row[2] += whole
            if common: shared.setdefault(program, set()).add(common)
            print("ok   " if ok else "WRONG", f"{py:5}{whole:5}  {names}" + ("" if ok else f"\n  got  {got}\n  want {want}"))
        tried, bad = probe(db); wrong += bad
        print(f"\n{tried} further inputs, {bad} different")
    print(f"\n{'program':22}{'Python':>8}{'shared part once':>18}{'repeated':>10}")
    for p in rows: rows[p][1] += sum(n(s) for s in shared.get(p, ()))
    for p, r in [*rows.items(), ("together", [sum(c) for c in zip(*rows.values())])]:
        print(f"{p:22}{r[0]:8}{r[1]:12} {r[1] / r[0] - 1:+.0%}{r[2]:6} {r[2] / r[0] - 1:+.0%}")
    raise SystemExit(bool(wrong))


if __name__ == "__main__":
    main()
