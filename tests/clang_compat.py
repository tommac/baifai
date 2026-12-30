#!/usr/bin/env python3
"""Differential smoke tests for the BAIFAI compiler against a Clang oracle."""
import argparse
import json
from pathlib import Path
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "toolchain" / "clang_compat.json"
VALID = [
    "arithmetic.c",
    "control.c",
    "memory.c",
    "global.c",
    "include_level.c",
    "include_level.cpp",
    "base_file.c",
    "base_file.cpp",
    "has_include.c",
    "has_include.cpp",
    "logical.c",
    "macro.c",
    "line_splicing.c",
    "line_directive.c",
    "line_directive_extra.c",
    "line_marker.c",
    "line_marker_flags.c",
    "line_marker_system.c",
    "line_marker_extern_c.c",
    "line_marker_extern_cpp.cpp",
    "line_marker_extern_cpp_include.cpp",
    "null_directive.c",
    "string.c",
    "overload.cpp",
    "overload-long.cpp",
    "namespace.cpp",
    "record_self.c",
    "array_plus.c",
    "array_of_ptr.c",
    "array_element_ptr.c",
    "array_argument.c",
    "record_array.c",
    "record_ptr_size.c",
    "array_decay_variations.c",
    "type_int_long.cpp",
    "type_minus_long.cpp",
    "type_literal.cpp",
    "type_assign.c",
    "minus_long.c",
    "mixed_long.c",
    "expression_type_variations.cpp",
    "assignment_conversion.c",
    "neg_less.c",
    "neg_div.c",
    "neg_mod.c",
    "neg_char.c",
    "neg_short.c",
    "neg_arg.c",
    "neg_global.c",
    "neg_equal.c",
    "neg_to_long.c",
    "neg_shift.c",
    "neg_index.c",
    "countdown.c",
    "count_from_neg.c",
    "neg_call.c",
    "neg_record.c",
    "signed_variations.c",
    "ulong_div.c",
    "ulong_less.c",
    "ulong_shift.c",
    "unsigned_not.c",
    "unsigned_wrap.c",
    "unsigned_neg.c",
    "unsigned_ops.c",
    "unsigned_variations.c",
    "ptr_inc.c",
    "ptr_first_inc.c",
    "ptr_dec.c",
    "ptr_add_assign.c",
    "ptr_sub_assign.c",
    "ptr_int_plus.c",
    "ptr_diff.c",
    "pointer_variations.c",
    "bool.c",
    "frame.c",
    "frame_member.c",
    "bool_variations.c",
    "large_frame_variations.c",
    "unsigned_long.c",
    "numeric_literal_variations.c",
    "scope_variations.c",
    "member_access_variations.cpp",
    "function_macro.c",
    "function_macro_variadic.c",
    "function_macro_named_variadic.c",
    "function_macro_va_opt.c",
    "function_macro_va_opt_nonvariadic.c",
    "function_macro_operators.c",
    "macro_include.c",
    "macro_include_extra.c",
    "include_extra.c",
    "include_once.c",
    "include_guard.c",
    "predefined_macros.c",
    "predefined_macros.cpp",
    "predefined_atomic_scopes.c",
    "predefined_atomic_scopes.cpp",
    "predefined_integer_limits.c",
    "predefined_integer_limits.cpp",
    "predefined_apple_qualifiers.c",
    "predefined_apple_qualifiers.cpp",
    "predefined_exact_types.c",
    "predefined_exact_types.cpp",
    "predefined_default_driver.c",
    "predefined_default_driver.cpp",
    "conditional.c",
    "conditional_include.c",
]
INVALID = ["syntax.c", "unknown.c", "namespace.c", "extra-brace.c", "suffix.c", "too_big.c", "numeric_suffix_variations.c", "numeric_radix_overflow.c", "twice.c", "twice_local.c", "private.cpp", "function_macro_arity.c", "function_macro_named_variadic_duplicate.c", "function_macro_named_variadic_trailing.c", "function_macro_named_variadic_unterminated.c", "function_macro_va_opt_object.c", "function_macro_va_opt_nested.c", "function_macro_va_opt_unterminated.c", "function_macro_va_opt_missing_open.c", "function_macro_hash.c", "function_macro_paste_start.c", "function_macro_paste_end.c", "function_macro_paste_result.c", "macro_include_empty.c", "macro_include_name.c", "macro_include_missing.c", "line_directive_missing.c", "line_directive_number.c", "line_directive_filename.c", "line_directive_escape.c", "line_marker_number.c", "line_marker_return.c", "conditional_unterminated.c", "conditional_duplicate_else.c", "conditional_divzero.c", "conditional_unmatched.c", "conditional_malformed.c", "has_include_missing_close.c", "has_include_bad_operand.c", "has_include_empty.c", "has_include_extra.c", "has_include_bare.c", "has_include_outside.c"]
# Apple Clang accepts extra tokens after #else as an extension; cc.py retains the strict diagnostic.


def execute(args, timeout=120, cwd=ROOT):
    return subprocess.run([os.fspath(x) for x in args], cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout)


def text(data):
    return data.decode("utf-8", "backslashreplace")


def observation(process):
    return {
        "status": process.returncode,
        "stdout": text(process.stdout),
        "stderr": text(process.stderr),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=ROOT / "target" / "cc" / "cc")
    parser.add_argument("--oracle", default=os.environ.get("CLANG_ORACLE", "clang"))
    parser.add_argument("--out", type=Path, default=ROOT / "target" / "clang-compat")
    args = parser.parse_args()
    contract = json.loads(MANIFEST.read_text())
    if contract["complete"]:
        raise SystemExit("a completed contract needs the full release gate, not only this smoke harness")
    if not args.compiler.is_file():
        raise SystemExit(f"build the candidate first with make cc-check: {args.compiler}")
    oracle_version = execute([args.oracle, "--version"])
    if oracle_version.returncode:
        raise SystemExit("cannot run the Clang oracle: " + text(oracle_version.stderr))
    args.out.mkdir(parents=True, exist_ok=True)
    report = {
        "upstream_version": contract["upstream"]["version"],
        "upstream_commit": contract["upstream"]["commit"],
        "oracle_version": text(oracle_version.stdout).splitlines(),
        "oracle_command": args.oracle,
        "complete": False,
        "valid": [],
        "invalid": [],
        "multi": {},
        "syntax_only": [],
        "dependencies": [],
        "includes": [],
        "include_next": [],
        "sidecar": [],
        "deployment": [],
        "macro_options": [],
        "end_options": [],
        "response": {},
        "config": {},
        "config_search": {},
        "default_config": {},
        "driver": [],
    }
    failures = []

    for name in VALID:
        source = ROOT / "tests" / "cc" / name
        stem = source.stem
        oracle_exe = args.out / (stem + "-oracle")
        candidate_exe = args.out / (stem + "-candidate")
        assembly = args.out / (stem + ".s")
        include_options = ["-I", source.parent] if name in {"macro_include.c", "has_include.c", "has_include.cpp"} else []
        # Apple Clang 21 defaults to C++14; the pinned target defaults to GNU C++17.
        oracle_options = [*include_options, *(["-std=gnu++17"] if name == "predefined_macros.cpp" else [])]
        oracle_build = execute([args.oracle, *oracle_options, source, "-o", oracle_exe])
        candidate_command = [args.compiler, "-S", *include_options]
        if stem == "overload-long":
            candidate_command += ["-x", "c++"]
        if stem == "control":
            candidate_command += [source]
        else:
            candidate_command += [source, "-o", assembly]
        candidate_build = execute(candidate_command, cwd=args.out if stem == "control" else ROOT)
        if candidate_build.returncode == 0:
            candidate_build = execute([args.oracle, assembly, "-o", candidate_exe])
        record = {"name": name, "oracle_build": oracle_build.returncode,
                  "candidate_build": candidate_build.returncode}
        if oracle_build.returncode == 0 and candidate_build.returncode == 0:
            oracle_run = observation(execute([oracle_exe], timeout=30))
            candidate_run = observation(execute([candidate_exe], timeout=30))
            record["oracle"] = oracle_run
            record["candidate"] = candidate_run
            record["pass"] = oracle_run == candidate_run
        else:
            record["pass"] = False
            record["oracle_diagnostic"] = text(oracle_build.stderr)
            record["candidate_diagnostic"] = text(candidate_build.stderr + candidate_build.stdout)
        report["valid"].append(record)
        if record["pass"]:
            print(f"PASS differential {name}")
        else:
            failures.append(name)
            print(f"FAIL differential {name}: {record}")

    for name in INVALID:
        source = ROOT / "tests" / "cc" / name
        output = args.out / ("invalid-" + source.stem + ".s")
        output.unlink(missing_ok=True)
        oracle_build = execute([args.oracle, "-fsyntax-only", source])
        candidate_build = execute([args.compiler, source, output])
        passed = oracle_build.returncode != 0 and candidate_build.returncode != 0 and not output.exists()
        record = {"name": name, "oracle_build": oracle_build.returncode,
                  "candidate_build": candidate_build.returncode,
                  "candidate_output_created": output.exists(), "pass": passed}
        report["invalid"].append(record)
        if passed:
            print(f"PASS differential rejection {name}")
        else:
            failures.append(name)
            print(f"FAIL differential rejection {name}: {record}")

    multi_dir = args.out / "multi"
    multi_dir.mkdir(exist_ok=True)
    multi_names = ["arithmetic", "logical"]
    multi_build = execute([args.compiler, "-S"] +
                          [ROOT / "tests" / "cc" / (name + ".c") for name in multi_names],
                          cwd=multi_dir)
    multi_pass = multi_build.returncode == 0
    multi_results = {}
    for name in multi_names:
        assembly = multi_dir / (name + ".s")
        executable = multi_dir / name
        build = execute([args.oracle, assembly, "-o", executable]) if assembly.is_file() else None
        if build is None or build.returncode != 0:
            multi_pass = False
            multi_results[name] = "missing or invalid assembly"
            continue
        actual = observation(execute([executable], timeout=30))
        expected = next(x["oracle"] for x in report["valid"] if x["name"] == name + ".c")
        multi_results[name] = actual
        multi_pass = multi_pass and actual == expected
    report["multi"] = {"status": multi_build.returncode, "results": multi_results, "pass": multi_pass}
    if multi_pass:
        print("PASS driver multiple inputs")
    else:
        failures.append("multiple-inputs")
        print(f"FAIL driver multiple inputs: {report['multi']}")

    syntax_dir = args.out / "syntax-only"
    syntax_dir.mkdir(exist_ok=True)
    syntax_cases = [
        ("c", False, ["-fsyntax-only", ROOT / "tests" / "cc" / "arithmetic.c"]),
        ("cpp", False, ["-fsyntax-only", "-x", "c++", ROOT / "tests" / "cc" / "overload.cpp"]),
        ("syntax-before-S", False, ["-fsyntax-only", "-S", ROOT / "tests" / "cc" / "arithmetic.c"]),
        ("syntax-after-S", False, ["-S", "-fsyntax-only", ROOT / "tests" / "cc" / "arithmetic.c"]),
        ("multiple", False, ["-fsyntax-only", ROOT / "tests" / "cc" / "arithmetic.c", ROOT / "tests" / "cc" / "logical.c"]),
        ("invalid", True, ["-fsyntax-only", ROOT / "tests" / "cc" / "unknown.c"]),
    ]
    for name, invalid, arguments in syntax_cases:
        record = {"name": name, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            output = syntax_dir / (name + "-" + kind + ".out")
            output.unlink(missing_ok=True)
            build = execute([compiler, *arguments, "-o", output])
            passed = (build.returncode != 0 if invalid else build.returncode == 0) and not output.exists()
            record[kind] = {"status": build.returncode, "output_created": output.exists(), "pass": passed,
                            "diagnostic": text(build.stdout + build.stderr)}
            record["pass"] = record["pass"] and passed
        report["syntax_only"].append(record)
        if not record["pass"]:
            failures.append("syntax-" + name)
            print(f"FAIL syntax-only {name}: {record}")
    if all(x["pass"] for x in report["syntax_only"]):
        print("PASS driver syntax-only modes, precedence, and no-output behavior")

    dep_dir = args.out / "dependencies"
    dep_dir.mkdir(exist_ok=True)
    (dep_dir / "plain.c").write_text("int plain(void) { return 0; }\n")
    (dep_dir / "pragma.c").write_text('#pragma unknown\n#include "value.h"\n')
    (dep_dir / "main.c").write_text('#include "value.h"\nint main(void) { return VALUE; }\n')
    (dep_dir / "value.h").write_text("#define VALUE 42\n")
    (dep_dir / "sub").mkdir(exist_ok=True)
    (dep_dir / "transitive.c").write_text('#include "a.h"\n#include "b.h"\n#include "a.h"\n')
    (dep_dir / "a.h").write_text('#include "sub/nested.h"\n')
    (dep_dir / "b.h").write_text('#include "sub/nested.h"\n')
    (dep_dir / "sub" / "nested.h").write_text("")
    (dep_dir / "cycle.c").write_text('#include "cycle-a.h"\n')
    (dep_dir / "cycle-a.h").write_text('#include "cycle-b.h"\n')
    (dep_dir / "cycle-b.h").write_text('#include "cycle-a.h"\n')
    (dep_dir / "conditional.c").write_text(
        '#if 0\n#include "missing.h"\n#endif\n'
        '#include "value.h"\n'
        '#if VALUE == 42\n#include "branch.h"\n#endif\n'
        '#if defined(BRANCH)\n#include "after.h"\n#endif\n')
    (dep_dir / "branch.h").write_text('#define BRANCH 1\n#include "sub/nested.h"\n')
    (dep_dir / "after.h").write_text("")
    (dep_dir / "line-marker-system.c").write_text(
        '# 1 "outer.h" 1 3\n#include "value.h"\n'
        '# 2 "inner.h" 1\n#include "after.h"\n'
        '# 3 "outer.h" 2 3\n# 4 "primary.c" 2\n')
    (dep_dir / "line-marker-extern.c").write_text(
        '# 1 "outer.h" 1 3 4\n#include "value.h"\n'
        '# 2 "primary.c" 2 3 4\n')
    (dep_dir / "line-marker-extern.cpp").write_text(
        '# 1 "outer.h" 1 3 4\n#include "value.h"\n'
        '# 2 "primary.cpp" 2\n')
    (dep_dir / "line-marker-no-file.c").write_text(
        '# 1 "outer.h" 1 3 4\n# 2\n#include "value.h"\n'
        '# 3 "primary.c" 2\n')
    (dep_dir / "line-marker-renamed-user.c").write_text(
        '# 1 "outer.h" 1 3 4\n# 2 "user.h"\n#include "value.h"\n')
    for name in ("standard.c", "standard.cpp"):
        (dep_dir / name).write_text('#include "standard-branch.h"\nint main(){return STANDARD_VALUE;}\n')
    (dep_dir / "standard-branch.h").write_text(
        '#if defined(__cplusplus)\n#include "standard-cpp.h"\n'
        '#elif defined(__STDC_VERSION__)\n#include "standard-c.h"\n'
        '#else\n#include "standard-unknown.h"\n#endif\n')
    (dep_dir / "standard-c.h").write_text('#define STANDARD_VALUE 1\n')
    (dep_dir / "standard-cpp.h").write_text('#define STANDARD_VALUE 42\n')
    (dep_dir / "standard-unknown.h").write_text('#define STANDARD_VALUE 0\n')
    (dep_dir / "unterminated.c").write_text('#if 1\n')
    (dep_dir / "macro-include.c").write_text(
        '#define QUOTED "value.h"\n'
        '#define ANGLED <choice.h>\n'
        '#include QUOTED\n#include ANGLED\n')
    (dep_dir / "has-include.c").write_text(
        '#define HEADER "value.h"\n'
        '#define HAS(x) __has_include(x)\n'
        '#if !__has_include("value.h") || !__has_include(HEADER) || !HAS("value.h")\n'
        '#error existing header probe failed\n#endif\n'
        '#if __has_include("absent.h")\n#error missing header probe succeeded\n#endif\n')
    (dep_dir / "has-include-skipped.c").write_text(
        '#if 0\n#if __has_include("value.h")\n#endif\n#endif\n'
        '#if 1\n#elif __has_include("value.h")\n#endif\n')
    (dep_dir / "has-include-system.c").write_text(
        '#if !__has_include(<choice.h>)\n#error system header probe failed\n#endif\n')
    (dep_dir / "has-include-system-parent.c").write_text('#include <probe-parent.h>\n')
    (dep_dir / "comments.c").write_text(
        '/* #include "bad.h" */\n'
        '/* lead */ # /* mid */ include /* gap */ "value.h" // "bad2.h"\n'
        'const char *text = "#include \\"bad3.h\\"";\n')
    (dep_dir / "splice.h").write_text("")
    for newline_name, newline in (("lf", b"\n"), ("crlf", b"\r\n"), ("cr", b"\r")):
        (dep_dir / f"splice-{newline_name}.c").write_bytes(
            b"#inc\\" + newline + b'lude "spli\\' + newline + b'ce.h"' + newline)
    (dep_dir / "missing.c").write_text('#include "missing.h"\n')
    (dep_dir / "missing-angle.c").write_text('#include <absent.h>\n')
    (dep_dir / "search.c").write_text('#include <choice.h>\n#include "quoted.h"\n')
    (dep_dir / "system-parent.c").write_text('#include <parent.h>\n')
    for directory in ("user", "system"):
        (dep_dir / directory).mkdir(exist_ok=True)
        for header in ("choice.h", "quoted.h"):
            (dep_dir / directory / header).write_text("")
    (dep_dir / "system" / "probe-parent.h").write_text(
        '#if !__has_include("quoted.h")\n#error relative system header probe failed\n#endif\n')
    (dep_dir / "system" / "parent.h").write_text('#include "absent-child.h"\n')
    (dep_dir / "a b#$c.c").write_text("int special(void) { return 0; }\n")
    (dep_dir / "a b#$c.h").write_text("")
    (dep_dir / "phony.c").write_text('#include "value.h"\n#include "a b#$c.h"\n')
    wrap_headers = [
        "headers/first-component-with-a-long-name.h",
        "headers/second-component-with-a-long-name.h",
        "headers/third-component-with-a-long-name.h",
    ]
    (dep_dir / "headers").mkdir(exist_ok=True)
    (dep_dir / "wrap.c").write_text("".join(f'#include "{name}"\n' for name in wrap_headers))
    for name in wrap_headers:
        (dep_dir / name).write_text("\n")
    dep_cases = [
        ("M", ["-M", "plain.c"], None),
        ("pragma", ["-M", "pragma.c"], None),
        ("MM", ["-MM", "main.c"], None),
        ("comments", ["-M", "comments.c"], None),
        ("splice-lf", ["-M", "splice-lf.c"], None),
        ("splice-crlf", ["-M", "splice-crlf.c"], None),
        ("splice-cr", ["-M", "splice-cr.c"], None),
        ("transitive", ["-M", "transitive.c"], None),
        ("include-once", ["-M", "../../../tests/cc/include_once.c"], None),
        ("include-guard", ["-M", "-MP", "../../../tests/cc/include_guard.c"], None),
        ("conditional", ["-M", "conditional.c"], None),
        ("line-marker-system-M", ["-M", "line-marker-system.c"], None),
        ("line-marker-system-MM", ["-MM", "line-marker-system.c"], None),
        ("line-marker-extern-M", ["-M", "line-marker-extern.c"], None),
        ("line-marker-extern-MM", ["-MM", "line-marker-extern.c"], None),
        ("line-marker-extern-c++-M", ["-M", "line-marker-extern.cpp"], None),
        ("line-marker-extern-c++-MM", ["-MM", "line-marker-extern.cpp"], None),
        ("line-marker-no-file-M", ["-M", "line-marker-no-file.c"], None),
        ("line-marker-no-file-MM", ["-MM", "line-marker-no-file.c"], None),
        ("line-marker-renamed-user-M", ["-M", "line-marker-renamed-user.c"], None),
        ("line-marker-renamed-user-MM", ["-MM", "line-marker-renamed-user.c"], None),
        ("standard-c", ["-M", "standard.c"], None),
        ("standard-c++", ["-M", "standard.cpp"], None),
        ("macro-include", ["-M", "-I", "user", "macro-include.c"], None),
        ("has-include", ["-M", "-I", "../../../tests/cc", "../../../tests/cc/has_include.c"], None),
        ("has-include-MM", ["-MM", "-I", "../../../tests/cc", "../../../tests/cc/has_include.c"], None),
        ("has-include-skipped", ["-M", "has-include-skipped.c"], None),
        ("has-include-generated", ["-M", "has-include.c"], None),
        ("has-include-system-M", ["-M", "-isystem", "system", "has-include-system.c"], None),
        ("has-include-system-MM", ["-MM", "-isystem", "system", "has-include-system.c"], None),
        ("has-include-system-parent-M", ["-M", "-isystem", "system", "has-include-system-parent.c"], None),
        ("has-include-system-parent-MM", ["-MM", "-isystem", "system", "has-include-system-parent.c"], None),
        ("multiple", ["-M", "plain.c", "main.c"], None),
        ("MF", ["-M", "-MF", "{kind}.d", "main.c"], "{kind}.d"),
        ("MF-joined", ["-M", "-MF{kind}.d", "main.c"], "{kind}.d"),
        ("output", ["-M", "-o", "{kind}.d", "main.c"], "{kind}.d"),
        ("MF-over-output", ["-M", "-o", "ignored-{kind}.d", "-MF", "{kind}.d", "main.c"], "{kind}.d"),
        ("MT-MQ", ["-M", "-MT", "raw target", "-MQ", "quoted target", "-MT", "x$y#z", "-MQ", "x$y#z", "plain.c"], None),
        ("MT-MQ-joined", ["-M", "-MTraw target", "-MQquoted #$", "plain.c"], None),
        ("escaped-default", ["-M", "a b#$c.c"], None),
        ("dependency-wrapping", ["-M", "wrap.c"], None),
        ("target-wrapping", ["-M", "-MT", "a" * 40, "-MQ", "b" * 40, "plain.c"], None),
        ("I-joined", ["-M", "-Iuser", "search.c"], None),
        ("I-separate", ["-M", "-I", "user", "search.c"], None),
        ("I-trailing-slash", ["-M", "-I", "user/", "search.c"], None),
        ("system-M", ["-M", "-isystem", "system", "search.c"], None),
        ("system-MM", ["-MM", "-isystem", "system", "search.c"], None),
        ("search-precedence", ["-M", "-isystem", "system", "-I", "user", "search.c"], None),
        ("iquote-joined", ["-M", "-iquoteuser", "-I", "system", "search.c"], None),
        ("iquote-separate", ["-M", "-iquote", "user", "-I", "system", "search.c"], None),
        ("iquote-classification-MM", ["-MM", "-iquote", "system", "-I", "user", "search.c"], None),
        ("idirafter-joined", ["-M", "-idiraftersystem", "search.c"], None),
        ("idirafter-separate-M", ["-M", "-idirafter", "system", "search.c"], None),
        ("idirafter-MM", ["-MM", "-idirafter", "system", "search.c"], None),
        ("after-vs-system", ["-M", "-idirafter", "system", "-isystem", "user", "search.c"], None),
        ("after-order-independent", ["-M", "-isystem", "system", "-idirafter", "user", "search.c"], None),
        ("MP-no-headers", ["-M", "-MP", "plain.c"], None),
        ("MP", ["-M", "-MP", "main.c"], None),
        ("MP-escaped", ["-M", "-MP", "phony.c"], None),
        ("MP-system-M", ["-M", "-MP", "-isystem", "system", "search.c"], None),
        ("MP-system-MM", ["-MM", "-MP", "-isystem", "system", "search.c"], None),
        ("MP-multiple", ["-M", "-MP", "plain.c", "main.c"], None),
        ("MP-MF", ["-M", "-MP", "-MF", "{kind}.d", "main.c"], "{kind}.d"),
        ("MG-existing", ["-M", "-MG", "main.c"], None),
        ("MG-quoted", ["-M", "-MG", "missing.c"], None),
        ("MG-MM", ["-MM", "-MG", "missing.c"], None),
        ("MG-angled", ["-M", "-MG", "missing-angle.c"], None),
        ("MG-searched", ["-M", "-MG", "-I", "user", "missing.c"], None),
        ("MG-MP", ["-M", "-MG", "-MP", "missing.c"], None),
        ("MG-system-parent-M", ["-M", "-MG", "-isystem", "system", "system-parent.c"], None),
        ("MG-system-parent-MM", ["-MM", "-MG", "-isystem", "system", "system-parent.c"], None),
        ("MV-files", ["-M", "-MV", "phony.c"], None),
        ("MV-phony", ["-M", "-MV", "-MP", "phony.c"], None),
        ("MV-targets", ["-M", "-MV", "-MT", "raw target", "-MQ", "quoted #$", "plain.c"], None),
        ("MV-implicit-target", ["-M", "-MV", "a b#$c.c"], None),
        ("MV-wrapping", ["-M", "-MV", "wrap.c"], None),
        ("MV-MG", ["-M", "-MV", "-MG", "missing.c"], None),
        ("MV-MF", ["-M", "-MV", "-MF", "{kind}.d", "phony.c"], "{kind}.d"),
    ]
    for name, arguments, output_pattern in dep_cases:
        record = {"name": name, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            actual_arguments = [x.replace("{kind}", kind) for x in arguments]
            output_name = output_pattern.replace("{kind}", kind) if output_pattern else None
            if output_name:
                (dep_dir / output_name).unlink(missing_ok=True)
            if "MF-over-output" == name:
                (dep_dir / ("ignored-" + kind + ".d")).unlink(missing_ok=True)
            command = [compiler, *actual_arguments]
            if kind == "oracle":
                # Apple Clang otherwise injects SDKSettings.json into every depfile.
                command = [compiler, "-isysroot", "/nonexistent", *actual_arguments]
            build = execute(command, cwd=dep_dir)
            dependency = (dep_dir / output_name).read_bytes() if output_name and (dep_dir / output_name).is_file() else None
            record[kind] = {"status": build.returncode, "stdout": text(build.stdout),
                            "diagnostic": text(build.stderr),
                            "dependency": text(dependency) if dependency is not None else None}
            passed = build.returncode == 0
            if name == "MF-over-output":
                passed = passed and not (dep_dir / ("ignored-" + kind + ".d")).exists()
            record["pass"] = record["pass"] and passed
        record["pass"] = (record["pass"] and
                          record["oracle"]["stdout"] == record["candidate"]["stdout"] and
                          record["oracle"]["dependency"] == record["candidate"]["dependency"])
        report["dependencies"].append(record)
        if not record["pass"]:
            failures.append("dependencies-" + name)
            print(f"FAIL dependencies {name}: {record}")

    for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
        output = dep_dir / ("missing-" + kind + ".d")
        output.unlink(missing_ok=True)
        command = [compiler, "-M", "-MF", output.name, "missing.c"]
        if kind == "oracle":
            command = [compiler, "-isysroot", "/nonexistent", "-M", "-MF", output.name, "missing.c"]
        build = execute(command, cwd=dep_dir)
        report["dependencies"].append({"name": "missing", "kind": kind, "status": build.returncode,
                                       "stdout": text(build.stdout), "diagnostic": text(build.stderr),
                                       "output_created": output.exists(),
                                       "pass": build.returncode != 0 and not build.stdout and not output.exists()})
    missing_records = report["dependencies"][-2:]
    if any(not x["pass"] for x in missing_records):
        failures.append("dependencies-missing")
        print(f"FAIL dependencies missing header: {missing_records}")
    if all(x["pass"] for x in report["dependencies"]):
        print(f"PASS {len(report['dependencies'])} quoted-include dependency scenarios")

    include_dir = args.out / "includes"
    (include_dir / "nested").mkdir(parents=True, exist_ok=True)
    (include_dir / "user").mkdir(exist_ok=True)
    (include_dir / "main.c").write_text(
        "#define LOCAL 1\n"
        "int before_include(void) { return 1; }\n"
        '#include "quoted.h"\n'
        '#include <angled.h>\n'
        '#include "empty.h"\n'
        "int main(void) { return quoted_value() + angled_value() + LOCAL - 1; }\n")
    (include_dir / "quoted.h").write_text(
        '#include "nested/value.h"\n'
        "#define QUOTED_BIAS 1\n"
        "int quoted_value(void) { return nested_value() + QUOTED_BIAS; }\n")
    (include_dir / "nested" / "value.h").write_text(
        '#include "deeper.h"\n'
        "int nested_value(void) { return deeper_value(); }\n")
    (include_dir / "nested" / "deeper.h").write_text("int deeper_value(void) { return 39; }\n")
    (include_dir / "user" / "angled.h").write_text("int angled_value(void) { return 2; }\n")
    (include_dir / "empty.h").write_text("")
    (include_dir / "missing.c").write_text('#include "absent-source.h"\nint main(void) { return 0; }\n')
    (include_dir / "macro-include.c").write_text("#include HEADER\nint main(void) { return 0; }\n")
    (include_dir / "function-like.c").write_text("#define F(x) x\nint main(void) { return F(0); }\n")
    for name, dependency_option in (("MD", "-MD"), ("MMD", "-MMD")):
        record = {"name": name, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            assembly = include_dir / f"{name}-{kind}.s"
            dependency = include_dir / f"{name}-{kind}.d"
            executable = include_dir / f"{name}-{kind}"
            for output in (assembly, dependency, executable):
                output.unlink(missing_ok=True)
            command = [compiler, "-S", dependency_option, "-MT", "include.o", "-I", "user", "main.c", "-o", assembly.name]
            if kind == "oracle":
                command = [compiler, "-isysroot", "/nonexistent", *command[1:]]
            build = execute(command, cwd=include_dir)
            actual = None
            link_status = None
            if build.returncode == 0:
                link = execute([args.oracle, assembly, "-o", executable])
                link_status = link.returncode
                if link.returncode == 0:
                    actual = observation(execute([executable], timeout=30))
            passed = (build.returncode == 0 and link_status == 0 and
                      actual == {"status": 42, "stdout": "", "stderr": ""})
            record[kind] = {"status": build.returncode, "link_status": link_status,
                            "diagnostic": text(build.stdout + build.stderr), "run": actual,
                            "dependency": text(dependency.read_bytes()) if dependency.is_file() else None}
            record["pass"] = record["pass"] and passed
        record["pass"] = (record["pass"] and
                          record["oracle"]["dependency"] == record["candidate"]["dependency"] and
                          record["oracle"]["run"] == record["candidate"]["run"])
        report["includes"].append(record)
        if record["pass"]:
            print(f"PASS primary literal includes with {name}")
        else:
            failures.append("includes-" + name)
            print(f"FAIL primary literal includes {name}: {record}")

    include_next_root = args.out / "include-next"
    include_next_cases = [
        ("angle-chain", {
            "main.c": "#include <first.h>\nint main(void) { return FIRST + SECOND + THIRD; }\n",
            "a/first.h": "#ifndef A_GUARD\n#define A_GUARD\n#define FIRST 10\n#include_next <first.h>\n#endif\n",
            "b/first.h": "#ifndef B_GUARD\n#define B_GUARD\n#define SECOND 20\n#include_next <first.h>\n#endif\n",
            "c/first.h": "#define THIRD 12\n",
        }, ["-I", "a", "-I", "b", "-I", "c"], False),
        ("quoted-chain", {
            "main.c": "#include \"first.h\"\nint main(void) { return QUOTED_FIRST + QUOTED_SECOND; }\n",
            "q/first.h": "#define QUOTED_FIRST 10\n#include_next \"first.h\"\n",
            "r/first.h": "#define QUOTED_SECOND 32\n",
        }, ["-iquote", "q", "-I", "r"], False),
        ("macro-operand", {
            "main.c": "#include <first.h>\nint main(void) { return MACRO_FIRST + MACRO_SECOND; }\n",
            "ma/first.h": "#define NEXT_HEADER <first.h>\n#define MACRO_FIRST 10\n#include_next NEXT_HEADER\n",
            "mb/first.h": "#define MACRO_SECOND 32\n",
        }, ["-I", "ma", "-I", "mb"], False),
        ("nested-relative-origin", {
            "main.c": "#include <first.h>\nint main(void) { return NESTED_FIRST + NESTED_SECOND + NESTED_SUCCESSOR; }\n",
            "na/first.h": "#define NESTED_FIRST 10\n#include \"sub/second.h\"\n",
            "na/sub/second.h": "#define NESTED_SECOND 20\n#include_next <first.h>\n",
            "nb/first.h": "#define NESTED_SUCCESSOR 12\n",
        }, ["-I", "na", "-I", "nb"], False),
        ("explicit-relative-restart", {
            "main.c": "#include \"ea/first.h\"\n#if !defined(EXPLICIT_LOCAL) || defined(EXPLICIT_SUCCESSOR)\n#error wrong explicit-path restart\n#endif\nint main(void) { return EXPLICIT_LOCAL; }\n",
            "ea/first.h": "#ifndef EXPLICIT_GUARD\n#define EXPLICIT_GUARD\n#define EXPLICIT_LOCAL 42\n#include_next <first.h>\n#endif\n",
            "eb/first.h": "#define EXPLICIT_SUCCESSOR 1\n",
        }, ["-I", "ea", "-I", "eb"], False),
        ("primary-restart", {
            "main.c": "#include_next <first.h>\nint main(void) { return PRIMARY_VALUE; }\n",
            "pa/first.h": "#define PRIMARY_VALUE 42\n",
        }, ["-I", "pa"], False),
        ("pragma-once", {
            "main.c": "#include <first.h>\n#include <first.h>\nint main(void) { return ONCE_FIRST + ONCE_SECOND; }\n",
            "oa/first.h": "#pragma once\n#define ONCE_FIRST 10\n#include_next <first.h>\n",
            "ob/first.h": "#ifdef ONCE_SECOND\n#error duplicate successor\n#endif\n#define ONCE_SECOND 32\n",
        }, ["-I", "oa", "-I", "ob"], False),
        ("system-successor", {
            "main.c": "#include <first.h>\nint main(void) { return USER_FIRST + SYSTEM_SECOND; }\n",
            "ua/first.h": "#define USER_FIRST 10\n#include_next <first.h>\n",
            "sa/first.h": "#define SYSTEM_SECOND 32\n",
        }, ["-I", "ua", "-isystem", "sa"], False),
        ("missing-successor", {
            "main.c": "#include <first.h>\nint main(void) { return 0; }\n",
            "za/first.h": "#include_next <first.h>\n",
        }, ["-I", "za"], True),
    ]
    for name, files, options, invalid in include_next_cases:
        record = {"name": name, "invalid": invalid, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            work = include_next_root / name / kind
            work.mkdir(parents=True, exist_ok=True)
            for filename, source in files.items():
                path = work / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            result = {"dependencies_only": {}, "sidecars": {}, "pass": True}
            for mode in ("M", "MM"):
                build = execute([compiler, "-isysroot", "/nonexistent", f"-{mode}", *options, "main.c"]
                                if kind == "oracle" else
                                [compiler, f"-{mode}", *options, "main.c"], cwd=work)
                result["dependencies_only"][mode] = {
                    "status": build.returncode, "stdout": text(build.stdout),
                    "diagnostic": text(build.stderr)}
                result["pass"] = result["pass"] and ((build.returncode != 0) if invalid else (build.returncode == 0))
            for mode in ("MD", "MMD"):
                assembly = work / f"{mode}.s"
                dependency = work / f"{mode}.d"
                executable = work / mode
                for output in (assembly, dependency, executable):
                    output.unlink(missing_ok=True)
                arguments = ["-S", f"-{mode}", "-MT", "main.o", "-MF", f"{mode}.d",
                             *options, "main.c", "-o", f"{mode}.s"]
                build = execute([compiler, "-isysroot", "/nonexistent", *arguments]
                                if kind == "oracle" else [compiler, *arguments], cwd=work)
                actual = None
                link_status = None
                if not invalid and build.returncode == 0:
                    link = execute([args.oracle, assembly.name, "-o", executable.name], cwd=work)
                    link_status = link.returncode
                    if link.returncode == 0:
                        actual = observation(execute([executable], cwd=work, timeout=30))
                result["sidecars"][mode] = {
                    "status": build.returncode, "diagnostic": text(build.stdout + build.stderr),
                    "dependency": text(dependency.read_bytes()) if dependency.is_file() else None,
                    "assembly_created": assembly.is_file(), "link_status": link_status, "run": actual}
                if invalid:
                    result["pass"] = (result["pass"] and build.returncode != 0 and
                                      not assembly.is_file() and not dependency.is_file())
                else:
                    result["pass"] = (result["pass"] and build.returncode == 0 and link_status == 0 and
                                      actual == {"status": 42, "stdout": "", "stderr": ""} and dependency.is_file())
            record[kind] = result
        record["pass"] = record["oracle"]["pass"] and record["candidate"]["pass"]
        for mode in ("M", "MM"):
            record["pass"] = (record["pass"] and
                              record["oracle"]["dependencies_only"][mode]["stdout"] ==
                              record["candidate"]["dependencies_only"][mode]["stdout"])
        for mode in ("MD", "MMD"):
            record["pass"] = (record["pass"] and
                              record["oracle"]["sidecars"][mode]["dependency"] ==
                              record["candidate"]["sidecars"][mode]["dependency"])
        report["include_next"].append(record)
        if record["pass"]:
            print(f"PASS include-next {name} execution and dependency modes")
        else:
            failures.append("include-next-" + name)
            print(f"FAIL include-next {name}: {record}")
    if all(x["pass"] for x in report["include_next"]):
        print(f"PASS {len(report['include_next'])} include-next execution and dependency scenarios")

    sidecar_root = args.out / "sidecar"
    sidecar_cases = [
        ("MD", ["-S", "-MD", "sidecar.c"], ["sidecar.s"], ["sidecar.d"], []),
        ("MMD", ["-S", "-MMD", "sidecar.c"], ["sidecar.s"], ["sidecar.d"], []),
        ("MP", ["-S", "-MD", "-MP", "sidecar.c"], ["sidecar.s"], ["sidecar.d"], []),
        ("MV", ["-S", "-MD", "-MV", "sidecar.c"], ["sidecar.s"], ["sidecar.d"], []),
        ("custom-output", ["-S", "-MMD", "-o", "out/custom.s", "sidecar.c"], ["out/custom.s"], ["out/custom.d"], []),
        ("MF", ["-S", "-MD", "-MF", "chosen.d", "-o", "named.s", "sidecar.c"], ["named.s"], ["chosen.d"], ["named.d"]),
        ("targets", ["-S", "-MD", "-MT", "raw target", "-MQ", "quoted #$", "sidecar.c"], ["sidecar.s"], ["sidecar.d"], []),
        ("multiple", ["-S", "-MD", "sidecar.c", "other.c"], ["sidecar.s", "other.s"], ["sidecar.d", "other.d"], []),
        ("language-c++", ["-S", "-MD", "standard.cpp"], ["standard.s"], ["standard.d"], []),
    ]
    for name, arguments, assemblies, dependencies, forbidden in sidecar_cases:
        record = {"name": name, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            work = sidecar_root / name / kind
            work.mkdir(parents=True, exist_ok=True)
            (work / "out").mkdir(exist_ok=True)
            (work / "sidecar.c").write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
            (work / "other.c").write_bytes((ROOT / "tests" / "cc" / "logical.c").read_bytes())
            if name == "language-c++":
                for source in ("standard.cpp", "standard-branch.h", "standard-c.h", "standard-cpp.h", "standard-unknown.h"):
                    (work / source).write_bytes((dep_dir / source).read_bytes())
            for output in [*assemblies, *dependencies, *forbidden]:
                (work / output).unlink(missing_ok=True)
            command = [compiler, *arguments]
            if kind == "oracle":
                command = [compiler, "-isysroot", "/nonexistent", *arguments]
            build = execute(command, cwd=work)
            actual_dependencies = {}
            for dependency in dependencies:
                path = work / dependency
                actual_dependencies[dependency] = text(path.read_bytes()) if path.is_file() else None
            passed = (build.returncode == 0 and
                      all((work / assembly).is_file() for assembly in assemblies) and
                      all(value is not None for value in actual_dependencies.values()) and
                      all(not (work / path).exists() for path in forbidden))
            runs = []
            if kind == "candidate" and passed:
                for assembly in assemblies:
                    executable = work / (Path(assembly).stem + "-run")
                    link = execute([args.oracle, assembly, "-o", executable.name], cwd=work)
                    if link.returncode != 0:
                        passed = False
                        runs.append({"assembly": assembly, "link": link.returncode,
                                     "diagnostic": text(link.stdout + link.stderr)})
                        continue
                    actual = observation(execute([executable], cwd=work, timeout=30))
                    runs.append({"assembly": assembly, "result": actual})
                    passed = passed and actual == {"status": 42, "stdout": "", "stderr": ""}
            record[kind] = {"status": build.returncode, "dependencies": actual_dependencies,
                            "diagnostic": text(build.stdout + build.stderr), "runs": runs,
                            "pass": passed}
            record["pass"] = record["pass"] and passed
        record["pass"] = (record["pass"] and
                          record["oracle"]["dependencies"] == record["candidate"]["dependencies"])
        report["sidecar"].append(record)
        if not record["pass"]:
            failures.append("sidecar-" + name)
            print(f"FAIL dependency sidecar {name}: {record}")
    if all(x["pass"] for x in report["sidecar"]):
        print(f"PASS {len(report['sidecar'])} dependency sidecar scenarios")

    deployment_root = args.out / "deployment"
    deployment_cases = [
        ("10.4-c", "10.4", 1040, "c", 0, 1, []),
        ("10.4.11-c", "10.4.11", 1049, "c", 0, 1, []),
        ("10.5-c", "10.5", 1050, "c", 1, 1, []),
        ("10.6-c", "10.6", 1060, "c", 1, 1, []),
        ("10.9.12-c", "10.9.12", 1099, "c", 1, 1, []),
        ("10.10.12-c", "10.10.12", 101012, "c", 1, 1, []),
        ("14.6.0-c", "14.6.0", 140600, "c", 1, 1, []),
        ("99.98.97-c", "99.98.97", 999897, "c", 1, 1, []),
        ("14.6.0-cpp", "14.6.0", 140600, "cpp", 1, 1, []),
        ("10.4-normal-c", "10.4", 1040, "c", 1, 1, ["-fstack-protector"]),
        ("14.6-disabled-c", "14.6", 140600, "c", 0, 0, ["-fno-stack-protector"]),
        ("14.6-strong-c", "14.6", 140600, "c", 2, 2, ["-fstack-protector-strong"]),
        ("14.6-all-c", "14.6", 140600, "c", 3, 3, ["-fstack-protector-all"]),
        ("14.6-order-strong-c", "14.6", 140600, "c", 2, 2,
         ["-fstack-protector-all", "-fno-stack-protector", "-fstack-protector-strong"]),
        ("14.6-order-normal-c", "14.6", 140600, "c", 1, 1,
         ["-fstack-protector-strong", "-fstack-protector"]),
        ("10.4-all-disabled-c", "10.4", 1040, "c", 0, 0,
         ["-fstack-protector-all", "-fno-stack-protector"]),
        ("14.6-strong-cpp", "14.6", 140600, "cpp", 2, 2, ["-fstack-protector-strong"]),
    ]
    for name, version, expected, extension, pinned_mode, oracle_mode, options in deployment_cases:
        target = "arm64-apple-macosx" + version
        source_name = "main." + extension
        record = {"name": name, "target": target, "expected": expected,
                  "expected_mode": pinned_mode, "options": options, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            work = deployment_root / name / kind
            work.mkdir(parents=True, exist_ok=True)
            (work / source_name).write_text(
                '#if __clang_major__ == 23\n'
                f'#define EXPECTED_SSP_MODE {pinned_mode}\n'
                '#else\n'
                f'#define EXPECTED_SSP_MODE {oracle_mode}\n'
                '#endif\n'
                '#if EXPECTED_SSP_MODE == 0\n'
                '#if defined(__SSP__) || defined(__SSP_STRONG__) || defined(__SSP_ALL__)\n'
                '#error disabled stack protectors must not define a protector macro\n'
                '#endif\n'
                '#elif EXPECTED_SSP_MODE == 1\n'
                '#if !defined(__SSP__) || __SSP__ != 1 || defined(__SSP_STRONG__) || defined(__SSP_ALL__)\n'
                '#error normal stack protector macro mismatch\n'
                '#endif\n'
                '#elif EXPECTED_SSP_MODE == 2\n'
                '#if defined(__SSP__) || !defined(__SSP_STRONG__) || __SSP_STRONG__ != 2 || defined(__SSP_ALL__)\n'
                '#error strong stack protector macro mismatch\n'
                '#endif\n'
                '#elif EXPECTED_SSP_MODE == 3\n'
                '#if defined(__SSP__) || defined(__SSP_STRONG__) || !defined(__SSP_ALL__) || __SSP_ALL__ != 3\n'
                '#error all-functions stack protector macro mismatch\n'
                '#endif\n'
                '#else\n'
                '#error invalid stack protector test expectation\n'
                '#endif\n'
                '#include "check.h"\n'
                'int main(void) {\n'
                f'#if __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ != {expected} || '
                f'__ENVIRONMENT_OS_VERSION_MIN_REQUIRED__ != {expected}\n'
                'return 0;\n#else\nreturn deployment_value();\n#endif\n}\n')
            (work / "check.h").write_text(
                f'#if __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__ == {expected} && '
                f'__ENVIRONMENT_OS_VERSION_MIN_REQUIRED__ == {expected}\n'
                '#include "value.h"\n#else\n#include "wrong.h"\n#endif\n')
            (work / "value.h").write_text("int deployment_value(void) { return 42; }\n")
            (work / "wrong.h").unlink(missing_ok=True)
            assembly = work / "main.s"
            dependency = work / "main.d"
            executable = work / "main"
            for output in (assembly, dependency, executable):
                output.unlink(missing_ok=True)
            arguments = ["--target=" + target, *options, "-S", "-MD", source_name, "-o", "main.s"]
            command = [compiler, *arguments]
            if kind == "oracle":
                command = [compiler, "-isysroot", "/nonexistent", *arguments]
            build = execute(command, cwd=work)
            actual = None
            link_status = None
            link_diagnostic = ""
            if build.returncode == 0 and assembly.is_file():
                link = execute([args.oracle, "main.s", "-o", "main"], cwd=work)
                link_status = link.returncode
                link_diagnostic = text(link.stdout + link.stderr)
                if link.returncode == 0:
                    actual = observation(execute([executable], cwd=work, timeout=30))
            dep_arguments = ["--target=" + target, *options, "-MM", source_name]
            dep_command = [compiler, *dep_arguments]
            if kind == "oracle":
                dep_command = [compiler, "-isysroot", "/nonexistent", *dep_arguments]
            dependency_only = execute(dep_command, cwd=work)
            record[kind] = {
                "status": build.returncode,
                "diagnostic": text(build.stdout + build.stderr),
                "link_status": link_status,
                "link_diagnostic": link_diagnostic,
                "run": actual,
                "dependency": text(dependency.read_bytes()) if dependency.is_file() else None,
                "dependency_only_status": dependency_only.returncode,
                "dependency_only": text(dependency_only.stdout),
                "dependency_only_diagnostic": text(dependency_only.stderr),
            }
            passed = (build.returncode == 0 and link_status == 0 and
                      actual == {"status": 42, "stdout": "", "stderr": ""} and
                      dependency.is_file() and dependency_only.returncode == 0)
            record["pass"] = record["pass"] and passed
        record["pass"] = (record["pass"] and
                          record["oracle"]["dependency"] == record["candidate"]["dependency"] and
                          record["oracle"]["dependency_only"] == record["candidate"]["dependency_only"] and
                          record["oracle"]["run"] == record["candidate"]["run"])
        report["deployment"].append(record)
        if not record["pass"]:
            failures.append("deployment-" + name)
            print(f"FAIL versioned macOS deployment {name}: {record}")
    if all(x["pass"] for x in report["deployment"]):
        print(f"PASS {len(report['deployment'])} versioned macOS deployment scenarios")

    macro_option_root = args.out / "macro-options"
    macro_option_cases = [
        ("joined-definition", ["-DVALUE=42"], "VALUE == 42"),
        ("separate-definition", ["-D", "VALUE=42"], "VALUE == 42"),
        ("default-one", ["-DVALUE"], "VALUE == 1"),
        ("empty-replacement", ["-D", "EMPTY="], "defined(EMPTY)"),
        ("function-like", ["-D", "F(x)=x+1"], "F(41) == 42"),
        ("undef-predefined", ["-U", "__STDC__"], "!defined(__STDC__)"),
        ("ordered-redefine", ["-DVALUE=0", "-UVALUE", "-DVALUE=42"], "VALUE == 42"),
        ("last-definition", ["-DVALUE=1", "-DVALUE=42"], "VALUE == 42"),
        ("define-then-undef", ["-DVALUE=1", "-UVALUE"], "!defined(VALUE)"),
        ("undef-then-define", ["-UVALUE", "-DVALUE=42"], "VALUE == 42"),
        ("embedded-newline", ["-DVALUE=42\nVALUE=0"], "VALUE == 42"),
        ("embedded-carriage-return", ["-DVALUE=42\rVALUE=0"], "VALUE == 42"),
        ("trailing-backslash", ["-DVALUE=abc\\"], "defined(VALUE)"),
        ("trailing-backslash-whitespace", ["-DVALUE=abc\\ \t\v\f"], "defined(VALUE)"),
        ("trailing-double-backslash", ["-DVALUE=abc\\\\"], "defined(VALUE)"),
        ("trailing-backslash-newline", ["-DVALUE=abc\\\n0"], "defined(VALUE)"),
        ("trailing-backslash-expansion", ["-DVALUE=abc\\"], "1"),
    ]
    for name, options, condition in macro_option_cases:
        record = {"name": name, "options": options, "condition": condition, "pass": True}
        for kind, compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
            work = macro_option_root / name / kind
            work.mkdir(parents=True, exist_ok=True)
            if name == "trailing-backslash-expansion":
                (work / "main.c").write_text(
                    "#define STR_INNER(x) #x\n#define STR(x) STR_INNER(x)\n"
                    "int strcmp(char *a, char *b);\n"
                    'int main(void) { if (strcmp(STR(VALUE), "abc") != 0) return 1; return 42; }\n')
            else:
                (work / "main.c").write_text(
                    '#include "check.h"\nint main(void) { return macro_value(); }\n')
            (work / "check.h").write_text(
                f'#if {condition}\n#include "value.h"\n#else\n#include "wrong.h"\n#endif\n')
            (work / "value.h").write_text("int macro_value(void) { return 42; }\n")
            (work / "wrong.h").unlink(missing_ok=True)
            assembly = work / "main.s"
            dependency = work / "main.d"
            executable = work / "main"
            for output in (assembly, dependency, executable):
                output.unlink(missing_ok=True)
            arguments = [*options, "-S", "-MD", "main.c", "-o", "main.s"]
            command = [compiler, *arguments]
            if kind == "oracle":
                command = [compiler, "-isysroot", "/nonexistent", *arguments]
            build = execute(command, cwd=work)
            actual = None
            link_status = None
            link_diagnostic = ""
            if build.returncode == 0 and assembly.is_file():
                link = execute([args.oracle, "main.s", "-o", "main"], cwd=work)
                link_status = link.returncode
                link_diagnostic = text(link.stdout + link.stderr)
                if link.returncode == 0:
                    actual = observation(execute([executable], cwd=work, timeout=30))
            dep_arguments = [*options, "-MM", "main.c"]
            dep_command = [compiler, *dep_arguments]
            if kind == "oracle":
                dep_command = [compiler, "-isysroot", "/nonexistent", *dep_arguments]
            dependency_only = execute(dep_command, cwd=work)
            record[kind] = {
                "status": build.returncode,
                "diagnostic": text(build.stdout + build.stderr),
                "link_status": link_status,
                "link_diagnostic": link_diagnostic,
                "run": actual,
                "dependency": text(dependency.read_bytes()) if dependency.is_file() else None,
                "dependency_only_status": dependency_only.returncode,
                "dependency_only": text(dependency_only.stdout),
                "dependency_only_diagnostic": text(dependency_only.stderr),
            }
            passed = (build.returncode == 0 and link_status == 0 and
                      actual == {"status": 42, "stdout": "", "stderr": ""} and
                      dependency.is_file() and dependency_only.returncode == 0)
            record["pass"] = record["pass"] and passed
        record["pass"] = (record["pass"] and
                          record["oracle"]["dependency"] == record["candidate"]["dependency"] and
                          record["oracle"]["dependency_only"] == record["candidate"]["dependency_only"] and
                          record["oracle"]["run"] == record["candidate"]["run"])
        report["macro_options"].append(record)
        if record["pass"]:
            print(f"PASS command-line macro {name}")
        else:
            failures.append("macro-options-" + name)
            print(f"FAIL command-line macro {name}: {record}")
    if all(x["pass"] for x in report["macro_options"]):
        print(f"PASS {len(report['macro_options'])} command-line macro scenarios")

    end_dir = args.out / "end-options"
    end_dir.mkdir(exist_ok=True)
    end_cases = [
        ("dash-source", "-source.c", False),
        ("config-filename", "--config=ignored.cfg", True),
        ("target-filename", "--target=x86_64-unknown-linux-gnu", True),
        ("version-filename", "--version", True),
    ]
    expected_end = next(x["oracle"] for x in report["valid"] if x["name"] == "arithmetic.c")
    for name, filename, explicit_c in end_cases:
        source = end_dir / filename
        source.write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
        oracle_s = end_dir / (name + "-oracle.s")
        candidate_s = end_dir / (name + "-candidate.s")
        oracle_s.unlink(missing_ok=True)
        candidate_s.unlink(missing_ok=True)
        language = ["-x", "c"] if explicit_c else []
        oracle_build = execute([args.oracle, "-S", *language, "-o", oracle_s, "--", filename], cwd=end_dir)
        candidate_build = execute([args.compiler, "-S", *language, "-o", candidate_s, "--", filename], cwd=end_dir)
        end_pass = candidate_build.returncode == 0
        record = {"name": name, "oracle_build": oracle_build.returncode,
                  "oracle_matches": oracle_build.returncode == candidate_build.returncode,
                  "candidate_build": candidate_build.returncode,
                  "oracle_diagnostic": text(oracle_build.stdout + oracle_build.stderr),
                  "candidate_diagnostic": text(candidate_build.stdout + candidate_build.stderr)}
        if end_pass:
            executable = end_dir / name
            link = execute([args.oracle, candidate_s, "-o", executable])
            end_pass = link.returncode == 0
            if end_pass:
                actual = observation(execute([executable], timeout=30))
                record["execution"] = actual
                end_pass = actual == expected_end
        record["pass"] = end_pass
        report["end_options"].append(record)
        if not end_pass:
            failures.append("end-options-" + name)
            print(f"FAIL end-of-options {name}: {record}")
    if all(x["pass"] for x in report["end_options"]):
        print("PASS source-derived driver end-of-options and option-like filenames")

    response_dir = args.out / "response"
    response_dir.mkdir(exist_ok=True)
    spaced_source = response_dir / "source with space.c"
    spaced_source.write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
    inner_rsp = response_dir / "inner.rsp"
    outer_rsp = response_dir / "outer.rsp"
    inner_rsp.write_text(f'-S\n"{spaced_source}"\n')
    outer_rsp.write_text(f'@{inner_rsp}\n')
    response_oracle_s = response_dir / "oracle.s"
    response_candidate_s = response_dir / "candidate.s"
    response_oracle = execute([args.oracle, "@" + os.fspath(outer_rsp), "-o", response_oracle_s])
    response_candidate = execute([args.compiler, "@" + os.fspath(outer_rsp), "-o", response_candidate_s])
    response_pass = response_oracle.returncode == 0 and response_candidate.returncode == 0
    if response_pass:
        response_exe = response_dir / "candidate"
        response_link = execute([args.oracle, response_candidate_s, "-o", response_exe])
        response_pass = response_link.returncode == 0
        if response_pass:
            actual = observation(execute([response_exe], timeout=30))
            expected = next(x["oracle"] for x in report["valid"] if x["name"] == "arithmetic.c")
            response_pass = actual == expected
            report["response"]["execution"] = actual
    report["response"].update({"oracle_build": response_oracle.returncode,
                               "candidate_build": response_candidate.returncode,
                               "pass": response_pass})
    if response_pass:
        print("PASS driver nested quoted response file")
    else:
        failures.append("response-file")
        print(f"FAIL driver response file: {report['response']}: {text(response_candidate.stderr + response_candidate.stdout)}")

    config_dir = args.out / "config"
    config_dir.mkdir(exist_ok=True)
    config_source = config_dir / "source.input"
    config_source.write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
    config_file = config_dir / "assembly.cfg"
    config_file.write_text("-S\n-x\nc\n")
    config_option = "--config=" + os.fspath(config_file)
    config_oracle_s = config_dir / "oracle.s"
    config_candidate_s = config_dir / "candidate.s"
    config_oracle = execute([args.oracle, "--no-default-config", config_option,
                             config_source, "-o", config_oracle_s])
    config_candidate = execute([args.compiler, "--no-default-config", config_option,
                                config_source, "-o", config_candidate_s])
    config_pass = config_oracle.returncode == 0 and config_candidate.returncode == 0
    if config_pass:
        config_oracle_exe = config_dir / "oracle"
        config_candidate_exe = config_dir / "candidate"
        oracle_link = execute([args.oracle, config_oracle_s, "-o", config_oracle_exe])
        candidate_link = execute([args.oracle, config_candidate_s, "-o", config_candidate_exe])
        config_pass = oracle_link.returncode == 0 and candidate_link.returncode == 0
        if config_pass:
            oracle_run = observation(execute([config_oracle_exe], timeout=30))
            candidate_run = observation(execute([config_candidate_exe], timeout=30))
            config_pass = oracle_run == candidate_run
            report["config"].update({"oracle": oracle_run, "candidate": candidate_run})
    report["config"].update({"oracle_build": config_oracle.returncode,
                             "candidate_build": config_candidate.returncode,
                             "pass": config_pass})
    if config_pass:
        print("PASS driver explicit config and no-default-config")
    else:
        failures.append("config-file")
        print(f"FAIL driver config file: {report['config']}: {text(config_candidate.stderr + config_candidate.stdout)}")

    search_root = args.out / "config-search"
    search_source = search_root / "source.input"
    search_root.mkdir(exist_ok=True)
    search_source.write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
    expected_search = next(x["oracle"] for x in report["valid"] if x["name"] == "arithmetic.c")
    search_pass = True
    for kind, search_compiler in (("oracle", args.oracle), ("candidate", args.compiler)):
        kind_dir = search_root / kind
        user_dir = kind_dir / "user"
        system_dir = kind_dir / "system"
        bad_user_dir = kind_dir / "bad-user"
        for directory in (kind_dir, user_dir, system_dir, bad_user_dir):
            directory.mkdir(parents=True, exist_ok=True)
        user_option = "--config-user-dir=" + os.fspath(user_dir)
        system_option = "--config-system-dir=" + os.fspath(system_dir)

        def invoke_search(name, extra):
            assembly = kind_dir / (name + ".s")
            build = execute([search_compiler, *extra, search_source, "-o", assembly])
            actual = None
            if build.returncode == 0:
                executable = kind_dir / name
                link = execute([args.oracle, assembly, "-o", executable])
                if link.returncode == 0:
                    actual = observation(execute([executable], timeout=30))
            return {"build": build.returncode, "run": actual,
                    "diagnostic": text(build.stdout + build.stderr)}

        (user_dir / "choice.cfg").write_text("-S\n-x\nc\n")
        (system_dir / "choice.cfg").write_text('"unterminated')
        (bad_user_dir / "choice.cfg").write_text('"unterminated')
        explicit_result = invoke_search("explicit", [
            "--no-default-config", system_option,
            "--config-user-dir=" + os.fspath(bad_user_dir), "--config=choice.cfg", user_option])

        triple = "arm64-apple-darwin" if kind == "candidate" else text(execute([search_compiler, "-dumpmachine"]).stdout).strip()
        for directory in (user_dir, system_dir):
            (directory / (triple + "-clang.cfg")).unlink(missing_ok=True)
        (user_dir / (triple + ".cfg")).unlink(missing_ok=True)
        (system_dir / "clang.cfg").unlink(missing_ok=True)
        (user_dir / "clang.cfg").write_text("-S\n")
        (system_dir / (triple + ".cfg")).write_text("-x\nc\n")
        split_result = invoke_search("default-split", [system_option, user_option])

        (user_dir / "clang.cfg").write_text('"unterminated')
        (system_dir / (triple + ".cfg")).write_text('"unterminated')
        bypass_result = invoke_search("default-bypass", [
            "--no-default-config", system_option, user_option, "-S", "-x", "c"])
        missing = execute([search_compiler, "--no-default-config", system_option, user_option,
                           "--config=absent.cfg"])
        missing_pass = missing.returncode != 0

        target_dir = kind_dir / "target"
        empty_dir = kind_dir / "empty"
        target_dir.mkdir(exist_ok=True)
        empty_dir.mkdir(exist_ok=True)
        full_target = "arm64-apple-darwin23.6.0"
        major_target = "arm64-apple-darwin23"
        base_target = "arm64-apple-darwin"
        full_config = target_dir / (full_target + "-clang.cfg")
        major_config = target_dir / (major_target + "-clang.cfg")
        base_config = target_dir / (base_target + "-clang.cfg")
        (target_dir / "clang.cfg").unlink(missing_ok=True)
        target_dirs = ["--config-user-dir=" + os.fspath(empty_dir),
                       "--config-system-dir=" + os.fspath(target_dir)]
        full_config.write_text("-S\n-x\nc\n")
        major_config.write_text('"unterminated')
        base_config.write_text('"unterminated')
        full_result = invoke_search("target-full", ["--target=" + full_target, *target_dirs])
        full_config.unlink()
        major_config.write_text("-S\n-x\nc\n")
        major_result = invoke_search("target-major", ["--target=" + full_target, *target_dirs])
        major_config.unlink()
        base_config.write_text("-S\n-x\nc\n")
        base_result = invoke_search("target-base", ["--target=" + full_target, *target_dirs])
        base_config.write_text('"unterminated')
        major_only_result = invoke_search("target-major-only", [
            "--target=" + major_target, *target_dirs, "-S", "-x", "c"])
        results = {"explicit": explicit_result, "default_split": split_result,
                   "default_bypass": bypass_result, "target_full": full_result,
                   "target_major": major_result, "target_base": base_result,
                   "target_major_only": major_only_result,
                   "missing": {"status": missing.returncode, "pass": missing_pass}}
        report["config_search"][kind] = results
        search_pass = search_pass and missing_pass
        for result in (explicit_result, split_result, bypass_result, full_result,
                       major_result, base_result, major_only_result):
            search_pass = search_pass and result["build"] == 0 and result["run"] == expected_search
    if search_pass:
        print("PASS driver user/system config search and ordering")
    else:
        failures.append("config-search")
        print(f"FAIL driver config search: {report['config_search']}")

    default_dir = args.out / "default-config" / "candidate"
    default_source = default_dir / "source.input"
    bin_dir = default_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    default_source.write_bytes((ROOT / "tests" / "cc" / "arithmetic.c").read_bytes())
    expected_default = next(x["oracle"] for x in report["valid"] if x["name"] == "arithmetic.c")
    default_compiler = bin_dir / "clang"
    shutil.copy2(args.compiler, default_compiler)
    target_mode_config = bin_dir / "arm64-apple-darwin-clang.cfg"
    mode_config = bin_dir / "clang.cfg"
    target_config = bin_dir / "arm64-apple-darwin.cfg"

    def invoke_default(name, extra=()):
        assembly = default_dir / (name + ".s")
        build = execute([default_compiler, *extra, default_source, "-o", assembly])
        actual = None
        if build.returncode == 0:
            executable = default_dir / name
            link = execute([args.oracle, assembly, "-o", executable])
            if link.returncode == 0:
                actual = observation(execute([executable], timeout=30))
        return {"build": build.returncode, "run": actual,
                "diagnostic": text(build.stdout + build.stderr)}

    mode_config.write_text("-S\n")
    target_config.write_text("-x\nc\n")
    target_mode_config.unlink(missing_ok=True)
    split_result = invoke_default("split")

    target_mode_config.write_text("-S\n-x\nc\n")
    mode_config.write_text('"unterminated')
    target_config.write_text('"unterminated')
    override_result = invoke_default("override")

    target_mode_config.write_text('"unterminated')
    bypass_result = invoke_default("bypass", ["--no-default-config", "-S", "-x", "c"])
    invalid_default = execute([default_compiler, default_source])
    invalid_pass = invalid_default.returncode != 0 and "unterminated quote" in text(invalid_default.stderr)
    results = {"split": split_result, "override": override_result, "bypass": bypass_result,
               "invalid": {"status": invalid_default.returncode, "pass": invalid_pass}}
    report["default_config"] = {"candidate": results, "oracle_discovery": "not relocatable on this host"}
    default_pass = invalid_pass and all(result["build"] == 0 and result["run"] == expected_default
                                       for result in (split_result, override_result, bypass_result))
    if default_pass:
        print("PASS driver default config selection, rejection, and bypass")
    else:
        failures.append("default-config")
        print(f"FAIL driver default config: {report['default_config']}")

    bad_rsp = response_dir / "bad.rsp"
    bad_config = config_dir / "bad.cfg"
    missing_config = config_dir / "missing.cfg"
    bad_config.write_text('"unterminated')
    cycle_rsp = response_dir / "cycle.rsp"
    bad_rsp.write_text('"unterminated')
    cycle_rsp.write_text("@" + os.fspath(cycle_rsp))
    driver_cases = [
        ("version", ["--version"], 0, "compatibility target Clang 23.1.8"),
        ("help", ["--help"], 0, "usage: bfclang"),
        ("dumpmachine", ["-dumpmachine"], 0, "arm64-apple-darwin"),
        ("dumpmachine-target", ["--target=arm64-apple-darwin23.6.0", "-dumpmachine"], 0, "arm64-apple-darwin23.6.0"),
        ("reject-unsupported-target", ["--target=x86_64-unknown-linux-gnu", "-S", ROOT / "tests" / "cc" / "arithmetic.c", "-o", args.out / "unsupported-target.s"], 1, "unsupported target"),
        ("reject-object-mode", ["-c", ROOT / "tests" / "cc" / "arithmetic.c", "-o", args.out / "unsupported.o"], 1, "not implemented"),
        ("reject-unknown-option", ["-S", "-funknown", ROOT / "tests" / "cc" / "arithmetic.c", "-o", args.out / "unknown.s"], 1, "unsupported option"),
        ("reject-multiple-output", ["-S", ROOT / "tests" / "cc" / "arithmetic.c", ROOT / "tests" / "cc" / "logical.c", "-o", args.out / "multiple.s"], 1, "multiple inputs"),
        ("reject-bad-response", ["@" + os.fspath(bad_rsp)], 1, "unterminated quote"),
        ("reject-cyclic-response", ["@" + os.fspath(cycle_rsp)], 1, "nesting exceeds"),
        ("reject-bad-config", ["--config=" + os.fspath(bad_config)], 1, "unterminated quote"),
        ("reject-missing-config", ["--config=" + os.fspath(missing_config)], 1, "cannot read configuration file"),
        ("reject-dependency-unterminated", ["-M", dep_dir / "unterminated.c"], 1, "unterminated conditional"),
        ("reject-include-cycle", ["-M", dep_dir / "cycle.c"], 1, "include cycle"),
        ("reject-compile-missing-include", ["-S", include_dir / "missing.c", "-o", args.out / "missing-include.s"], 1, "file not found"),
        ("reject-compile-macro-include", ["-S", include_dir / "macro-include.c", "-o", args.out / "macro-include.s"], 1, "literal quoted or angled"),
        ("reject-compile-include-cycle", ["-S", dep_dir / "cycle.c", "-o", args.out / "compile-cycle.s"], 1, "include cycle"),
        ("compile-conditionals", ["-S", dep_dir / "conditional.c", "-o", args.out / "compile-conditional.s"], 0, "cc ok"),
        ("compile-macros", ["-S", dep_dir / "main.c", "-o", args.out / "compile-macros.s"], 0, "cc ok"),
        ("compile-function-like-macros", ["-S", include_dir / "function-like.c", "-o", args.out / "function-like.s"], 0, "cc ok"),
        ("reject-D-missing", ["-S", "-D"], 1, "missing argument"),
        ("reject-U-missing", ["-S", "-U"], 1, "missing argument"),
        ("reject-D-empty-name", ["-S", "-D=1", dep_dir / "plain.c"], 1, "expected a macro name"),
        ("reject-D-nonidentifier", ["-S", "-D1VALUE=1", dep_dir / "plain.c"], 1, "expected a macro name"),
        ("reject-D-malformed-function", ["-S", "-DF(=1", dep_dir / "plain.c"], 1, "macro parameter"),
        ("reject-U-extra-tokens", ["-S", "-UVALUE EXTRA", dep_dir / "plain.c"], 1, "extra tokens"),
        ("reject-sidecar-without-S", ["-MD", dep_dir / "plain.c"], 1, "require '-S'"),
        ("reject-sidecar-syntax", ["-fsyntax-only", "-MD", dep_dir / "plain.c"], 1, "not implemented"),
        ("reject-sidecar-M", ["-M", "-MD", dep_dir / "plain.c"], 1, "not implemented"),
        ("reject-MT-missing", ["-M", dep_dir / "plain.c", "-MT"], 1, "missing argument"),
        ("reject-MQ-missing", ["-M", dep_dir / "plain.c", "-MQ"], 1, "missing argument"),
        ("reject-I-missing", ["-M", dep_dir / "plain.c", "-I"], 1, "missing argument"),
        ("reject-isystem-missing", ["-M", dep_dir / "plain.c", "-isystem"], 1, "missing argument"),
        ("reject-iquote-missing", ["-M", dep_dir / "plain.c", "-iquote"], 1, "missing argument"),
        ("reject-idirafter-missing", ["-M", dep_dir / "plain.c", "-idirafter"], 1, "missing argument"),
        ("reject-missing-angled", ["-M", dep_dir / "missing-angle.c"], 1, "file not found"),
        ("reject-MG-sidecar", ["-S", "-MD", "-MG", dep_dir / "plain.c"], 1, "requires '-M' or '-MM'"),
    ]
    for name, arguments, status, fragment in driver_cases:
        output = execute([args.compiler, *arguments])
        combined = text(output.stdout + output.stderr)
        passed = output.returncode == status and fragment in combined
        record = {"name": name, "status": output.returncode, "pass": passed}
        report["driver"].append(record)
        if passed:
            print(f"PASS driver {name}")
        else:
            failures.append(name)
            print(f"FAIL driver {name}: {record}: {combined}")

    report["passed"] = not failures
    report["failures"] = failures
    destination = args.out / "results.json"
    destination.write_text(json.dumps(report, indent=2) + "\n")
    if failures:
        raise SystemExit(f"differential failures: {', '.join(failures)}; results: {destination}")
    print(f"PASS {len(VALID)} differential programs, {len(INVALID)} differential rejections, and {len(driver_cases)} driver cases")
    print(f"Upstream target: Clang {contract['upstream']['version']}; complete: false")
    print(f"Results: {destination}")


if __name__ == "__main__":
    main()
