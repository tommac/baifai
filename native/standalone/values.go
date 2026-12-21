// Value operations for ahead-of-time lowering. Instruction dispatch, frames,
// budgets, mocks and the register machine live in BAIFAI.
package main

import (
	"cmp"
	"math"
	"slices"
	"strings"
	"unicode/utf8"
)

type tuple []any
type variant struct {
	tag   int
	value any
}

func asVariant(v any) variant { return v.(variant) }
func field(v any, n int) any  { return v.(tuple)[n] }
func number(v any) int64      { return v.(int64) }
func truth(v any) bool        { return v.(bool) }

func prim_wadd(a, b any) int64    { return number(a) + number(b) }
func prim_wsub(a, b any) int64    { return number(a) - number(b) }
func prim_wmul(a, b any) int64    { return number(a) * number(b) }
func prim_bit_and(a, b any) int64 { return number(a) & number(b) }
func prim_bit_or(a, b any) int64  { return number(a) | number(b) }
func prim_bit_xor(a, b any) int64 { return number(a) ^ number(b) }
func prim_shl(a, b any) int64     { return number(a) << (number(b) & 63) }
func prim_shr(a, b any) int64     { return number(a) >> (number(b) & 63) }
func prim_ushr(a, b any) int64    { return int64(uint64(number(a)) >> (number(b) & 63)) }
func divisor(a, b any) int64 {
	if number(a) == math.MinInt64 && number(b) == -1 {
		panic("division overflow")
	}
	return number(b)
}
func prim_div(a, b any) int64 { return number(a) / divisor(a, b) }
func prim_mod(a, b any) int64 { return number(a) % divisor(a, b) }
func prim_eq(a, b any) bool   { return order(a, b) == 0 }
func prim_ne(a, b any) bool   { return order(a, b) != 0 }
func prim_lt(a, b any) bool   { return order(a, b) < 0 }
func prim_gt(a, b any) bool   { return order(a, b) > 0 }
func prim_le(a, b any) bool   { return order(a, b) <= 0 }
func prim_ge(a, b any) bool   { return order(a, b) >= 0 }
func prim_and(a, b any) bool  { return truth(a) && truth(b) }
func prim_or(a, b any) bool   { return truth(a) || truth(b) }
func prim_not(a any) bool     { return !truth(a) }
func prim_sel(a, b, c any) any {
	if truth(a) {
		return b
	}
	return c
}

func prim_bytes_len(a any) int64        { return int64(len(a.(string))) }
func prim_str_len(a any) int64          { return prim_bytes_len(a) }
func prim_bytes_concat(a, b any) string { return a.(string) + b.(string) }
func prim_str_concat(a, b any) string   { return prim_bytes_concat(a, b) }
func prim_bytes_to_str(a any) variant {
	if utf8.ValidString(a.(string)) {
		return variant{1, a}
	}
	return variant{}
}
func prim_byte_at(a, b any) variant {
	s, i := a.(string), number(b)
	if i < 0 || i >= int64(len(s)) {
		return variant{}
	}
	return variant{1, int64(s[i])}
}
func prim_bytes_slice(a, b, c any) variant {
	lo, hi := number(b), number(c)
	if lo < 0 || hi < lo || hi > prim_bytes_len(a) {
		return variant{}
	}
	return variant{1, a.(string)[lo:hi]}
}
func prim_str_slice(a, b, c any) variant {
	v := prim_bytes_slice(a, b, c)
	if v.tag == 0 {
		return v
	}
	s := a.(string)
	for _, i := range []int64{number(b), number(c)} {
		if i < int64(len(s)) && !utf8.RuneStart(s[i]) {
			return variant{}
		}
	}
	return v
}

// Persistent radix vectors. Copy only the modified path, including when
// branching from the shared immutable asset catalog in concurrent requests.
type branch [16]any
type seq struct {
	root  *branch
	count int64
	shift uint
}

func sequence(values ...any) seq {
	var s seq
	for _, v := range values {
		s = s.with(s.count, v)
	}
	return s
}
func (s seq) at(i int64) any {
	if i < 0 || i >= s.count {
		panic("bad list index")
	}
	p := s.root
	for n := s.shift; n > 0; n -= 4 {
		p = p[(i>>n)&15].(*branch)
	}
	return p[i&15]
}
func replace(p *branch, n uint, i int64, v any) *branch {
	var out branch
	if p != nil {
		out = *p
	}
	slot := (i >> n) & 15
	if n > 0 {
		child, _ := out[slot].(*branch)
		v = replace(child, n-4, i, v)
	}
	out[slot] = v
	return &out
}
func (s seq) with(i int64, v any) seq {
	if i == s.count {
		if i>>s.shift == 16 {
			s.root = &branch{s.root}
			s.shift += 4
		}
		s.count++
	}
	s.root = replace(s.root, s.shift, i, v)
	return s
}
func prim_list_push(a, b any) seq { s := a.(seq); return s.with(s.count, b) }
func prim_list_len(a any) int64   { return a.(seq).count }
func prim_list_get(a, b any) variant {
	s, i := a.(seq), number(b)
	if i < 0 || i >= s.count {
		return variant{}
	}
	return variant{1, s.at(i)}
}
func prim_list_set(a, b, c any) variant {
	s, i := a.(seq), number(b)
	if i < 0 || i >= s.count {
		return variant{}
	}
	return variant{1, s.with(i, c)}
}

// The compiler uses ordered maps with structural keys. Persistent AVL
// updates preserve previous SSA values and deterministic map_keys order.
type tree struct {
	key, value  any
	left, right *tree
	height      int
	size        int64
}

func (t *tree) h() int {
	if t == nil {
		return 0
	}
	return t.height
}
func (t *tree) n() int64 {
	if t == nil {
		return 0
	}
	return t.size
}
func makeTree(k, v any, l, r *tree) *tree {
	return &tree{k, v, l, r, 1 + max(l.h(), r.h()), 1 + l.n() + r.n()}
}
func (t *tree) rotateRight() *tree {
	l := t.left
	return makeTree(l.key, l.value, l.left, makeTree(t.key, t.value, l.right, t.right))
}
func (t *tree) rotateLeft() *tree {
	r := t.right
	return makeTree(r.key, r.value, makeTree(t.key, t.value, t.left, r.left), r.right)
}
func (t *tree) put(k, v any) *tree {
	if t == nil {
		return makeTree(k, v, nil, nil)
	}
	l, r := t.left, t.right
	switch order(k, t.key) {
	case -1:
		l = l.put(k, v)
	case 1:
		r = r.put(k, v)
	default:
		return makeTree(k, v, l, r)
	}
	if l.h() > r.h()+1 {
		if l.right.h() > l.left.h() {
			l = l.rotateLeft()
		}
		return makeTree(t.key, t.value, l, r).rotateRight()
	}
	if r.h() > l.h()+1 {
		if r.left.h() > r.right.h() {
			r = r.rotateRight()
		}
		return makeTree(t.key, t.value, l, r).rotateLeft()
	}
	return makeTree(t.key, t.value, l, r)
}
func (t *tree) walk(f func(any, any)) {
	if t != nil {
		t.left.walk(f)
		f(t.key, t.value)
		t.right.walk(f)
	}
}
func prim_map_put(a, b, c any) *tree { return a.(*tree).put(b, c) }
func prim_map_get(a, b any) variant {
	for t := a.(*tree); t != nil; {
		switch order(b, t.key) {
		case -1:
			t = t.left
		case 1:
			t = t.right
		default:
			return variant{1, t.value}
		}
	}
	return variant{}
}
func prim_map_keys(a any) seq {
	var s seq
	a.(*tree).walk(func(k, v any) { s = s.with(s.count, k) })
	return s
}
func prim_map_len(a any) int64 { return a.(*tree).n() }
func order(a, b any) int {
	switch x := a.(type) {
	case nil:
		if b == nil {
			return 0
		}
	case int64:
		return cmp.Compare(x, number(b))
	case bool:
		if x == truth(b) {
			return 0
		}
		if x {
			return 1
		}
		return -1
	case string:
		return strings.Compare(x, b.(string))
	case tuple:
		return slices.CompareFunc(x, b.(tuple), order)
	case variant:
		y := asVariant(b)
		if c := cmp.Compare(x.tag, y.tag); c != 0 {
			return c
		}
		return order(x.value, y.value)
	case seq:
		y := b.(seq)
		for i := int64(0); i < min(x.count, y.count); i++ {
			if c := order(x.at(i), y.at(i)); c != 0 {
				return c
			}
		}
		return cmp.Compare(x.count, y.count)
	case *tree:
		pairs := func(t *tree) []any {
			var out []any
			t.walk(func(k, v any) { out = append(out, tuple{k, v}) })
			return out
		}
		return slices.CompareFunc(pairs(x), pairs(b.(*tree)), order)
	}
	panic("unsupported comparison")
}
