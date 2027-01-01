"""Project the binary export entry, its guest configuration and returned fields."""
from pathlib import Path

from guarantee_loaded import require, same
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["fuelFits", "entryExact", "loadedSuccess", "acceptedArity", "launchSafe", "reportedCost", "exhausted"]
FIELDS = {"%22":{1:"kind",2:"types"}, "%39":{0:"1",3:"2"}, "%12":{2:"id"},
          "%75":{0:"arena",3:"steps",4:"contracts",6:"output"}}


def emit(fields, calls, b, op, xs):
    def a(i):
        return old.atom(xs[i], b)
    if op == "proj" and xs[1] == "%22":
        return "l."+fields[xs[1]][xs[0]]+" r22"
    if op == "inj" and xs[1] == 106:
        return f"(Sum.{['inl','inr'][xs[0]]} {a(2)} : Export)"
    if op == "call" and xs[0] == "@val_to_json":
        return f"l.report {a(1)} {a(2)} {a(3)}"
    if op == "str_to_bytes":
        return a(0)
    if op == "ne":
        return f"{a(0)} != {a(1)}"
    if op == "tup" and len(xs) == 8:
        require(same([xs[j] for j in [1,6,7]],[False,True,"%61"]), "unknown export config")
        return f"(⟨{a(2)}, {a(3)}, {a(5)}, {a(4)}, {a(0)}, {a(7)}⟩ : Config)"
    if op == "const_str":
        if xs[0] in ("E_QUERY_TARGET","E_CALL_TARGET"):
            return '"'+xs[0]+'"'
        if xs[0].startswith("E_ARITY:"):
            return '"E_ARITY"'
    return old.expression(fields,calls,b,op,xs)


def render(fs, prelude):
    eq = old.graph(fs["eval_export"], {}, FIELDS, {
        "@decode_bf_module":"l.decode", "@diag_to_json":"id", "@diags_to_json":"diagnostics",
        "@check_module_static":"l.check", "@resolve_module_node":"l.resolve",
        "@json_parse":"l.parse", "@jnode_u":"l.node", "@init_type_pool":"l.pool",
        "@vm_state_new":"initial l", "@vals_from_json_tuple_loop":"allocate l",
        "@MAX_TEXT":"l.maxText", "@default_mocks":"l.mocks", "@mk_vm_ctx":"context l",
        "@vm_call_fuel":"fuel", "@vm_invoke_fn":"invokeImpl232 (engineAt p d)",
        "@val_to_json":"l.report"},
        ["bytes","str","str","bool","bool","i64","i64"],106,25,
        "entry (l : Load) (p : Parameters) (d : Nat) (a0 : List UInt8) (a1 a2 : String) "
        "(a3 a4 : Bool) (a5 a6 : W) : Export",emit)
    return prelude+"\n"+TEMPLATE.read_text().replace("-- EXPORT",eq)+"".join(
        "#print axioms ExportVM."+n+"\n" for n in CLAIMS)
