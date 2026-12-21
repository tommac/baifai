// Local build driver for trusted sources. Never linked into the origin.
package main

import (
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"strconv"
)

func project(v any) any {
	switch x := v.(type) {
	case tuple:
		out := make([]any, len(x))
		for i, v := range x {
			out[i] = project(v)
		}
		return out
	case seq:
		out := make([]any, x.count)
		for i := range out {
			out[i] = project(x.at(int64(i)))
		}
		return out
	case variant:
		return []any{x.tag, project(x.value)}
	case *tree:
		out := make([]any, 0, x.n())
		x.walk(func(k, v any) { out = append(out, []any{project(k), project(v)}) })
		return out
	case string:
		return hex.EncodeToString([]byte(x))
	default:
		return v
	}
}
func checked(v any) any {
	result := asVariant(v)
	if result.tag != 1 {
		fmt.Fprintln(os.Stderr, result.value)
		os.Exit(1)
	}
	return result.value
}
func main() {
	if len(os.Args) < 3 {
		panic("compile | decode | test | check <file>")
	}
	data, err := os.ReadFile(os.Args[2])
	if err != nil {
		panic(err)
	}
	if os.Args[1] == "compile" && len(os.Args) == 4 {
		result := checked(bf_selfhost_compile_wire_to_bf(string(data)))
		if err = os.WriteFile(os.Args[3], []byte(result.(string)), 0644); err != nil {
			panic(err)
		}
		return
	}
	module := checked(bf_bf_decode_module(string(data)))
	id := checked(bf_check_check_module(module))
	enc := json.NewEncoder(os.Stdout)
	switch os.Args[1] {
	case "check":
		fmt.Println(id)
	case "decode":
		err = enc.Encode(project(module))
	case "test":
		budget := int64(50000)
		if len(os.Args) == 4 {
			budget, err = strconv.ParseInt(os.Args[3], 10, 32)
			if err != nil || budget < 1 || budget > 500000000 {
				panic("bad step limit")
			}
		}
		tests := bf_vm_run_tests(module, true, budget).(seq)
		passed := tests.count > 0
		for i := int64(0); i < tests.count; i++ {
			row := tests.at(i).(tuple)
			if !truth(row[1]) {
				passed = false
			}
			if err = enc.Encode(row); err != nil {
				panic(err)
			}
		}
		if !passed {
			os.Exit(1)
		}
	default:
		panic("unknown action")
	}
	if err != nil {
		panic(err)
	}
}
