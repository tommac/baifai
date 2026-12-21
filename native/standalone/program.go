// Beacon's only VM boundary. The build pins both the complete certified
// release and the raw compiler output. There is no runtime compilation.
package main

import (
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"runtime"
	"runtime/debug"
	"slices"
	"sort"
)

type Program struct {
	module tuple
	id     string
}

func (p *Program) ID() string { return p.id }

func loadProgram(image []byte) (*Program, error) {
	if len(image) <= guestBytes || originHash(image) != certifiedSHA {
		return nil, errOrigin
	}
	// The v2 guest decoder predates the TOTAL_PROVEN header flag. Reconstruct
	// only the pinned core bytes. No arbitrary certificate or flag is trusted.
	raw := slices.Clone(image[:guestBytes])
	binary.LittleEndian.PutUint16(raw[8:], 0)
	binary.LittleEndian.PutUint32(raw[12:], uint32(len(raw)-48))
	hash := sha256.Sum256(raw[48:])
	copy(raw[16:], hash[:])
	if originHash(raw) != guestSHA {
		return nil, errOrigin
	}
	decoded := asVariant(bf_bf_decode_module(string(raw)))
	if decoded.tag != 1 {
		return nil, errOrigin
	}
	module := decoded.value.(tuple)
	id := asVariant(bf_check_check_module(module))
	if id.tag != 1 || id.value != guestID {
		return nil, errOrigin
	}
	pure := true
	module[2].(*tree).walk(func(_, v any) {
		if number(field(v, 5)) != 0 {
			pure = false
		}
	})
	if !pure {
		return nil, errOrigin
	}
	return &Program{module, guestID}, nil
}

// Only these five entry points of the pinned module cross the socket adapter.
var signatures = map[string]string{
	"mime": "s", "route": "bsssm", "conditional": "iss",
	"policy": "ssbbbb", "representation": "isibb",
}

type catalogRef struct {
	arena seq
	id    int64
}

func catalogFor(paths map[string]int64) catalogRef {
	arena := bf_vm_arena_init().(seq)
	names := make([]string, 0, len(paths))
	for k := range paths {
		names = append(names, k)
	}
	sort.Strings(names)
	pairs := seq{}
	for _, key := range names {
		k := bf_vm_alloc_str(arena, key).(tuple)
		v := bf_vm_alloc_i64(k[1], paths[key]).(tuple)
		arena = v[1].(seq)
		pairs = pairs.with(pairs.count, tuple{k[0], v[0]})
	}
	m := bf_vm_alloc_map(arena, pairs).(tuple)
	return catalogRef{m[1].(seq), number(m[0])}
}

func (p *Program) Eval(name string, args ...any) (any, error) {
	return p.invoke(name, 2048, 16, args...)
}
func (p *Program) invoke(name string, steps, depth int64, args ...any) (value any, err error) {
	sig, ok := signatures[name]
	if !ok || len(args) != len(sig) {
		return nil, errOrigin
	}
	defer func() {
		if recover() != nil {
			value = nil
			err = errOrigin
		}
	}()
	var catalog catalogRef
	if name == "route" {
		var ok bool
		catalog, ok = args[4].(catalogRef)
		if !ok {
			return nil, errOrigin
		}
	} else {
		catalog.arena = bf_vm_arena_init().(seq)
	}
	arena := catalog.arena
	var ids seq
	for i, v := range args {
		var id int64
		switch sig[i] {
		case 'm':
			id = catalog.id
		case 'b':
			id = 1
			if truth(v) {
				id = 2
			}
		case 'i', 's':
			var pair tuple
			if sig[i] == 's' {
				pair = bf_vm_alloc_str(arena, v.(string)).(tuple)
			} else {
				pair = bf_vm_alloc_i64(arena, number(v)).(tuple)
			}
			id, arena = number(pair[0]), pair[1].(seq)
		default:
			return nil, errOrigin
		}
		ids = ids.with(ids.count, id)
	}
	result := asVariant(bf_vm_invoke_pure(p.module, name, arena, ids, steps, depth))
	if result.tag != 1 {
		return nil, errors.New("BAIFAI invocation failed")
	}
	row := result.value.(tuple)
	return unpack(field(row[2], 0).(seq), number(row[0]), true), nil
}

func unpack(arena seq, id int64, allowTuple bool) any {
	value := arena.at(id).(tuple)
	switch number(value[0]) {
	case 1:
		if n := number(value[1]); n == 0 || n == 1 {
			return n == 1
		}
	case 2:
		return number(value[1])
	case 4:
		return value[2].(string)
	case 5:
		ids := value[4].(seq)
		if allowTuple && ids.count <= 5 {
			fields := make([]any, ids.count)
			for i := range fields {
				fields[i] = unpack(arena, number(ids.at(int64(i))), false)
			}
			return fields
		}
	}
	panic("unexpected guest return value")
}

func main() {
	runtime.GOMAXPROCS(2)
	debug.SetMemoryLimit(80 << 20)
	if err := runOrigin(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
