"""Guest file-map results. Effects, external paths and permissions are not modeled."""
from guarantees import require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay

PINS = {
    "vm.fs_without": "ddc1749a827861f99c92f8cf421005d83ede853e976fea69c36f5010d8df3d77",
    "vm.fs_change": "f70306e1072d6c69f680a69698779d92c69a0adc1e3f62ea2fd518c230555101",
}
FILES = '(map_put (map_put (map_new S Bytes) "a" b"01") "b" b"02")'
ONLY_B = '(map_put (map_new S Bytes) "b" b"02")'
SPEC = {
    "vm.fs_without": ("without", f'{FILES} "a" (list S "a" "b") 0 (map_new S Bytes)', ONLY_B, (4, 1, "ne")),
    "vm.fs_change": ("change", f'{FILES} 117 "a" "" b"03" false',
                     f'(ok (+ S (* {{S Bytes}} B)) (tup {FILES} false))', (28, 3, True)),
}

HEADER = """
abbrev Files := String → Option Octets
abbrev Without := Files → String → List String → W → Files → Files
abbrev Change := Sum String (Files × Bool)
"""

CLAIMS = """
def insertOther (src : Files) (skip : String) (acc : Files) (name : String) : Files :=
  if name == skip then acc else putMap acc name ((src name).getD [])

def without : Without := fun src skip names i acc =>
  if i.toInt < 0 then acc else (names.drop i.toNat).foldl (insertOther src skip) acc

theorem oneRead (again : Without) (src : Files) (skip : String) (names : List String)
    (i : W) (acc : Files) :
    observedWithout again src skip names i acc =
    (match readAt names i with
     | none => acc
     | some name => again src skip names (i+1) (insertOther src skip acc name)) := by
  unfold observedWithout
  cases h : readAt names i with
  | none => rfl
  | some name =>
    cases hit : src name <;> cases eq : (name == skip) <;> simp [insertOther, eq, hit]

theorem withoutResult (run : Without) (equation : ∀ src key xs i a,
    run src key xs i a = observedWithout run src key xs i a)
    (src : Files) (key : String) (xs : List String) (i : W) (acc : Files)
    (fits : xs.length < 2^63) :
    run src key xs i acc = without src key xs i acc := by
  generalize h : xs.length - i.toNat = n
  induction n using Nat.strongRecOn generalizing i acc with
  | ind n ih =>
    rw [equation, oneRead]
    by_cases neg : i.toInt < 0
    · simp [readAt, without, neg]
    by_cases valid : i.toNat < xs.length
    · have inc : (i+1).toNat = i.toNat + 1 := by
        have one : (1 : W).toNat = 1 := by decide
        rw [BitVec.toNat_add_of_lt (by rw [one]; omega), one]
      have positive : ¬(i+1).toInt < 0 := by
        rw [BitVec.toInt_eq_toNat_of_lt (by omega)]
        omega
      have next := ih (xs.length - (i+1).toNat) (by omega) (i+1)
        (insertOther src key acc xs[i.toNat]) rfl
      simp only [readAt, ite_eq_right neg, List.getElem?_eq_getElem valid]
      rw [next]
      simp only [without, ite_eq_right neg, ite_eq_right positive, List.drop_eq_getElem_cons valid,
                 inc, List.foldl_cons]
    · simp [readAt, without, neg, valid, List.drop_eq_nil_of_le (Nat.le_of_not_gt valid)]

def change (pathOK : String → Bool) (remove : Without) (keys : Files → List String)
    (countKeys : Files → W) (src : Files) (op : W) (path dst : String) (data : Octets)
    (replace : Bool) : Change :=
  let pathError : Change := .inl "E_PATH: not a writable path"
  let source := src path
  let existsHere := source.isSome
  let rename := op == 118
  if pathOK path == false || (rename && pathOK dst == false) then pathError else
  if op == 117 then
    let name := encodeUtf8 path
    let ending := (octet name (sizeW name - 1)).getD 0
    if (0 : W).slt (sizeW data) && ending == 47 then pathError
    else if existsHere && replace == false then .inr (src,false) else .inr (putMap src path data,true)
  else if existsHere == false then .inr (src,false)
  else if rename && (src dst).isSome then .inl "E_EXISTS: target name is taken"
  else
    let left := remove src path (keys src) 0 emptyMap
    let out := if rename then putMap left dst (source.getD [])
               else if countKeys left == 0 then putMap left "@gone:" [] else left
    .inr (out,true)

theorem changeResult (pathOK : String → Bool) (remove : Without) (keys : Files → List String)
    (countKeys : Files → W) (src : Files) (op : W) (path dst : String) (data : Octets) (replace : Bool) :
    observedChange pathOK remove keys countKeys src op path dst data replace =
      change pathOK remove keys countKeys src op path dst data replace := by
  unfold observedChange change
  dsimp only
  cases h : src path <;> cases d : src dst <;>
    cases last : octet (encodeUtf8 path) (sizeW (encodeUtf8 path) - 1) <;>
    simp only [Option.isSome, Option.getD] <;> repeat' first | rfl | split
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    without, deps = projection(nodes["vm.fs_without"], refs)
    change, helpers = projection(nodes["vm.fs_change"], refs)
    require(not deps and {n["bind"] for n in helpers} == {"vm.fs_without", "vm.fs_path_ok"}, helpers)
    lines = [PRELUDE, HEADER,
             "def observedWithout (again : Without) (x0 : Files) (x1 : String) (x2 : List String) "
             f"(x3 : W) (x4 : Files) : Files := {without}",
             "def observedChange (vm_fs_path_ok : String → Bool) (vm_fs_without : Without) "
             "(keys : Files → List String) (countKeys : Files → W) (x0 : Files) (x1 : W) "
             f"(x2 x3 : String) (x4 : Octets) (x5 : Bool) : Change := {change}", CLAIMS]
    claims = {"oneRead", "withoutResult", "changeResult"}
    lines += ["#print axioms " + n for n in sorted(claims)]
    return replay(root, "FileMap", lines, claims,
                  "inspected_pure_recursive_equations_representable_length_and_shared_map_operations")


def check_filesystem(cli, guest, root, module, lean):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "filemap", __file__)
