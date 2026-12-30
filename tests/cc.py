#!/usr/bin/env python3
# End-to-end harness only. The compiler itself is toolchain/cc.bfc.
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "target" / "cc"
BAIFAI = ROOT / "target" / "cli" / "baifai"
COMPILER = ROOT / "target" / "baifai" / "rebuilt.bf"
NATIVE = ROOT / "target" / "dripstone" / "native"
RUNTIME = ROOT / "target" / "dripstone" / "native_rt.bf"
CC = OUT / "cc"


def run(args, expected=0, capture=False, env=None):
    p = subprocess.run([str(x) for x in args], cwd=ROOT, text=True, env=env,
                       stdout=subprocess.PIPE if capture else subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    if p.returncode != expected:
        print(p.stdout, end="")
        raise SystemExit(f"command returned {p.returncode}, expected {expected}: {args}")
    return p.stdout


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    build_env = os.environ.copy()
    # This guest self-build's peak footprint exceeds the runtime's 8 GiB default.
    build_env.setdefault("BAIFAI_MAX_MEMORY", "16384")
    run([BAIFAI, "self-build", ROOT / "toolchain" / "cc.bfc", OUT / "cc.bf",
         "--compiler", COMPILER, "--cross-check", "--max-steps", "9000000000", "--json"], env=build_env)
    result = json.loads(run([BAIFAI, "run", OUT / "cc.bf", "--json", "--max-steps", "20000000"], capture=True))
    if not result.get("success"):
        print(json.dumps(result, indent=2))
        raise SystemExit("BAIFAI unit tests failed")
    run([NATIVE, "--allow", "fs.read,files", OUT / "cc.bf", RUNTIME, CC])
    CC.chmod(CC.stat().st_mode | 0o111)

    cases = [
        ("arithmetic.c", False, 42, None),
        ("control.c", False, 8, None),
        ("memory.c", False, 42, None),
        ("global.c", False, 42, None),
        ("include.c", False, 42, None),
        ("include_level.c", False, 42, None),
        ("include_level.cpp", True, 42, None),
        ("base_file.c", False, 42, None),
        ("base_file.cpp", True, 42, None),
        ("has_include.c", False, 42, None),
        ("has_include.cpp", True, 42, None),
        ("logical.c", False, 42, None),
        ("macro.c", False, 42, None),
        ("line_splicing.c", False, 42, None),
        ("line_directive.c", False, 42, None),
        ("line_directive_extra.c", False, 42, None),
        ("line_marker.c", False, 42, None),
        ("line_marker_flags.c", False, 42, None),
        ("line_marker_system.c", False, 42, None),
        ("line_marker_extern_c.c", False, 42, None),
        ("line_marker_extern_cpp.cpp", True, 42, None),
        ("line_marker_extern_cpp_include.cpp", True, 42, None),
        ("null_directive.c", False, 42, None),
        ("string.c", False, 0, "cc string ok\n"),
        ("overload.cpp", True, 42, None),
        ("overload-long.cpp", True, 43, None),
        ("namespace.cpp", True, 42, None),
        ("record_self.c", False, 5, None),
        ("array_plus.c", False, 30, None),
        ("array_of_ptr.c", False, 123, None),
        ("array_element_ptr.c", False, 30, None),
        ("array_argument.c", False, 8, None),
        ("record_array.c", False, 5, None),
        ("record_ptr_size.c", False, 7, None),
        ("array_decay_variations.c", False, 42, None),
        ("type_int_long.cpp", True, 22, None),
        ("type_minus_long.cpp", True, 2, None),
        ("type_literal.cpp", True, 22, None),
        ("type_assign.c", False, 1, None),
        ("minus_long.c", False, 1, None),
        ("mixed_long.c", False, 3, None),
        ("expression_type_variations.cpp", True, 42, None),
        ("assignment_conversion.c", False, 42, None),
        ("neg_less.c", False, 1, None),
        ("neg_div.c", False, 7, None),
        ("neg_mod.c", False, 9, None),
        ("neg_char.c", False, 1, None),
        ("neg_short.c", False, 1, None),
        ("neg_arg.c", False, 1, None),
        ("neg_global.c", False, 1, None),
        ("neg_equal.c", False, 1, None),
        ("neg_to_long.c", False, 1, None),
        ("neg_shift.c", False, 1, None),
        ("neg_index.c", False, 30, None),
        ("countdown.c", False, 6, None),
        ("count_from_neg.c", False, 6, None),
        ("neg_call.c", False, 1, None),
        ("neg_record.c", False, 3, None),
        ("signed_variations.c", False, 42, None),
        ("ulong_div.c", False, 18, None),
        ("ulong_less.c", False, 1, None),
        ("ulong_shift.c", False, 15, None),
        ("unsigned_not.c", False, 1, None),
        ("unsigned_wrap.c", False, 1, None),
        ("unsigned_neg.c", False, 1, None),
        ("unsigned_ops.c", False, 20, None),
        ("unsigned_variations.c", False, 42, None),
        ("ptr_inc.c", False, 30, None),
        ("ptr_first_inc.c", False, 30, None),
        ("ptr_dec.c", False, 30, None),
        ("ptr_add_assign.c", False, 30, None),
        ("ptr_sub_assign.c", False, 30, None),
        ("ptr_int_plus.c", False, 30, None),
        ("ptr_diff.c", False, 2, None),
        ("pointer_variations.c", False, 42, None),
        ("bool.c", False, 1, None),
        ("frame.c", False, 3, None),
        ("frame_member.c", False, 3, None),
        ("bool_variations.c", False, 42, None),
        ("large_frame_variations.c", False, 42, None),
        ("unsigned_long.c", False, 5, None),
        ("numeric_literal_variations.c", False, 42, None),
        ("scope_variations.c", False, 42, None),
        ("member_access_variations.cpp", True, 42, None),
        ("function_macro.c", False, 42, None),
        ("function_macro_variadic.c", False, 42, None),
        ("function_macro_named_variadic.c", False, 42, None),
        ("function_macro_va_opt.c", False, 42, None),
        ("function_macro_va_opt_nonvariadic.c", False, 42, None),
        ("function_macro_operators.c", False, 42, None),
        ("macro_include.c", False, 42, None),
        ("macro_include_extra.c", False, 0, None),
        ("include_extra.c", False, 0, None),
        ("include_once.c", False, 42, None),
        ("include_guard.c", False, 42, None),
        ("predefined_macros.c", False, 42, None),
        ("predefined_macros.cpp", True, 42, None),
        ("predefined_atomic_scopes.c", False, 42, None),
        ("predefined_atomic_scopes.cpp", True, 42, None),
        ("predefined_integer_limits.c", False, 42, None),
        ("predefined_integer_limits.cpp", True, 42, None),
        ("predefined_apple_qualifiers.c", False, 42, None),
        ("predefined_apple_qualifiers.cpp", True, 42, None),
        ("predefined_exact_types.c", False, 42, None),
        ("predefined_exact_types.cpp", True, 42, None),
        ("predefined_default_driver.c", False, 42, None),
        ("predefined_default_driver.cpp", True, 42, None),
        ("conditional.c", False, 42, None),
        ("conditional_include.c", False, 42, None),
    ]
    for name, cpp, status, stdout in cases:
        source = ROOT / "tests" / "cc" / name
        stem = source.stem
        assembly = OUT / f"{stem}.s"
        executable = OUT / stem
        args = [CC, "--c++", source, assembly] if cpp else [CC, source, assembly]
        if name in {"macro_include.c", "has_include.c", "has_include.cpp"}:
            args = [CC, "-S", "-I", source.parent]
            if cpp:
                args += ["-x", "c++"]
            args += [source, "-o", assembly]
        run(args)
        run(["clang", assembly, "-o", executable])
        actual = run([executable], status, capture=True)
        if stdout is not None and actual != stdout:
            raise SystemExit(f"{name}: expected stdout {stdout!r}, got {actual!r}")
        print(f"PASS {name}: exit {status}" + (f", stdout {stdout.strip()!r}" if stdout else ""))

    invalid = ["syntax.c", "unknown.c", "namespace.c", "extra-brace.c", "include-missing.c", "suffix.c", "too_big.c", "numeric_suffix_variations.c", "numeric_radix_overflow.c", "twice.c", "twice_local.c", "private.cpp", "function_macro_arity.c", "function_macro_named_variadic_duplicate.c", "function_macro_named_variadic_trailing.c", "function_macro_named_variadic_unterminated.c", "function_macro_va_opt_object.c", "function_macro_va_opt_nested.c", "function_macro_va_opt_unterminated.c", "function_macro_va_opt_missing_open.c", "function_macro_hash.c", "function_macro_paste_start.c", "function_macro_paste_end.c", "function_macro_paste_result.c", "macro_include_empty.c", "macro_include_name.c", "macro_include_missing.c", "line_directive_missing.c", "line_directive_number.c", "line_directive_filename.c", "line_directive_escape.c", "line_marker_number.c", "line_marker_return.c", "conditional_unterminated.c", "conditional_duplicate_else.c", "conditional_divzero.c", "conditional_trailing.c", "conditional_unmatched.c", "conditional_malformed.c", "has_include_missing_close.c", "has_include_bad_operand.c", "has_include_empty.c", "has_include_extra.c", "has_include_bare.c", "has_include_outside.c"]
    for name in invalid:
        source = ROOT / "tests" / "cc" / name
        output = OUT / f"invalid-{source.stem}.s"
        output.unlink(missing_ok=True)
        args = [CC, "--c++", source, output] if source.suffix == ".cpp" else [CC, source, output]
        message = run(args, 1, capture=True)
        if "cc:" not in message:
            raise SystemExit(f"{name}: missing diagnostic")
        if output.exists():
            raise SystemExit(f"{name}: rejected input produced an output file")
        print(f"PASS {name}: rejected with diagnostic")
    unsupported = [("static_local.c", "static local")]
    for name, fragment in unsupported:
        source = ROOT / "tests" / "cc" / name
        output = OUT / f"unsupported-{source.stem}.s"
        output.unlink(missing_ok=True)
        message = run([CC, source, output], 1, capture=True)
        if "cc:" not in message or fragment not in message:
            raise SystemExit(f"{name}: missing specific diagnostic")
        if output.exists():
            raise SystemExit(f"{name}: refused input produced an output file")
        print(f"PASS {name}: explicit unsupported diagnostic")
    print(f"PASS {len(result['tests'])} BAIFAI unit tests and {len(cases) + len(invalid) + len(unsupported)} end-to-end cases")


if __name__ == "__main__":
    main()
