package main

import (
	"os"
	"strings"
	"testing"
)

func TestGuest(t *testing.T) {
	image, err := os.ReadFile("server.bf")
	if err != nil {
		t.Fatal(err)
	}
	p, err := loadProgram(image)
	if err != nil {
		t.Fatal(err)
	}
	for _, i := range []int{8, 48, len(image) - 1} {
		image[i] ^= 1
		if _, err = loadProgram(image); err == nil {
			t.Fatal("changed image accepted")
		}
		image[i] ^= 1
	}
	cat := catalogFor(map[string]int64{"/": 0, "/404.html": 1})
	route := []any{false, "baifai.dev", "GET", "/", cat}
	if _, err = p.invoke("route", 1, 16, route...); err == nil {
		t.Fatal("step limit ignored")
	}
	if _, err = p.invoke("route", 2048, 1, route...); err == nil {
		t.Fatal("depth limit ignored")
	}
	if _, err = p.Eval("mime", false); err == nil {
		t.Fatal("type error accepted")
	}
	if _, err = p.Eval("catalog"); err == nil {
		t.Fatal("test callable")
	}
	arena := bf_vm_arena_init()
	arg := bf_vm_alloc_str(arena, "html").(tuple)
	for _, test := range []struct {
		name         string
		ids          seq
		steps, depth int64
	}{
		{"missing", seq{}, 2048, 16}, {"catalog", seq{}, 2048, 16}, {"mime", seq{}, 2048, 16},
		{"mime", sequence(arg[0]), 0, 16}, {"mime", sequence(arg[0]), 2048, 501},
	} {
		result := asVariant(bf_vm_invoke_pure(p.module, test.name, arg[1], test.ids, test.steps, test.depth))
		if result.tag != 0 || !strings.HasPrefix(result.value.(string), "E_ENTRY:") {
			t.Fatal(test, result)
		}
	}
	for i := 0; i < 8; i++ {
		t.Run("parallel", func(t *testing.T) {
			t.Parallel()
			got, err := p.Eval("route", route...)
			if err != nil {
				t.Fatal(err)
			}
			v := got.([]any)
			if v[0] != int64(200) || v[1] != int64(0) || v[2] != true {
				t.Fatal(v)
			}
		})
	}
}

func TestNativeValues(t *testing.T) {
	var s seq
	var m *tree
	for i := int64(0); i < 5000; i++ {
		s = s.with(i, i)
		m = m.put(i, i)
	}
	if m.h() > 20 || order(prim_map_keys(m), s) != 0 {
		t.Fatal("map order or depth")
	}
	if s.with(4096, false).at(4096) != false || s.at(4096) != int64(4096) {
		t.Fatal("list sharing")
	}
	if m.put(int64(0), false).size != 5000 || prim_map_get(m, int64(0)).value != int64(0) {
		t.Fatal("map sharing")
	}
	if prim_str_slice("α", int64(1), int64(1)).tag != 0 || prim_bytes_slice("α", int64(1), int64(1)).tag != 1 {
		t.Fatal("utf8 slice")
	}
	if prim_byte_at("α", int64(-1)).tag != 0 || prim_ushr(int64(-1), int64(127)) != 1 {
		t.Fatal("integer boundaries")
	}
}

func TestGuestSortedLookup(t *testing.T) {
	// Build an ordered map through the VM itself, in reverse order, then
	// replace one key. Check hits on both boundaries and every gap.
	arena := bf_vm_arena_init().(seq)
	var pairs seq
	for i := int64(256); i >= 0; i -= 2 {
		k := bf_vm_alloc_i64(arena, i).(tuple)
		v := bf_vm_alloc_i64(k[1], -i).(tuple)
		arena = v[1].(seq)
		pairs = bf_vm_map_put_vid(arena, pairs, k[0], v[0]).(seq)
	}
	key := bf_vm_alloc_i64(arena, int64(42)).(tuple)
	value := bf_vm_alloc_i64(key[1], int64(123)).(tuple)
	arena = value[1].(seq)
	pairs = bf_vm_map_put_vid(arena, pairs, key[0], value[0]).(seq)
	if pairs.count != 129 {
		t.Fatal("duplicate key")
	}
	if asVariant(bf_vm_map_get_vid(arena, seq{}, key[0])).tag != 0 {
		t.Fatal("empty map")
	}
	for i := int64(-1); i <= 257; i++ {
		arg := bf_vm_alloc_i64(arena, i).(tuple)
		found := asVariant(bf_vm_map_get_vid(arg[1], pairs, arg[0]))
		if (found.tag == 1) != (i%2 == 0) {
			t.Fatal(i, found)
		}
		if found.tag == 1 {
			want := -i
			if i == 42 {
				want = 123
			}
			if unpack(arena, number(found.value), false) != want {
				t.Fatal(i, found)
			}
		}
	}
}
