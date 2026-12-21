typedef unsigned char u8;
typedef unsigned long usize;
typedef unsigned long long u64;
typedef long long i64;

#if __STDC_HOSTED__
#include <stdio.h>
#include <setjmp.h>
static jmp_buf handler;
static int expecting;
static _Noreturn void fault(void) {
    if (expecting) longjmp(handler, 1);
    __builtin_trap();
}
#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "line %d: %s\n", __LINE__, #cond); return 1; } } while (0)
#define REJECT(expr) do { expecting = 1; if (!setjmp(handler)) { (void)(expr); CHECK(0); } expecting = 0; } while (0)
#else
static _Noreturn void fault(void) { __builtin_trap(); }
#define CHECK(cond) do { if (!(cond)) fault(); } while (0)
void *memcpy(void *dst, const void *src, usize count) {
    for (usize i = 0; i < count; ++i) ((u8 *)dst)[i] = ((const u8 *)src)[i];
    return dst;
}
void *memset(void *dst, int v, usize count) {
    for (usize i = 0; i < count; ++i) ((u8 *)dst)[i] = (u8)v;
    return dst;
}
#endif

#include "values.h"

int main(void) {
    reset_arena();
    const V high = vint(9223372036854775807LL), low = vint(-9223372036854775807LL - 1);
    const V zero = vint(0), one = vint(1), neg = vint(-1);
    CHECK(truth(prim_eq(prim_wadd(high,one),low)));
    CHECK(truth(prim_eq(prim_wsub(low,one),high)));
    CHECK(truth(prim_eq(prim_wmul(low,neg),low)));
    CHECK(number(prim_shr(low,neg)) == -1 && number(prim_ushr(low,neg)) == 1);
    CHECK(number(prim_shl(one,vint(127))) == low.n);
    CHECK(number(prim_div(vint(-7),vint(3))) == -2 && number(prim_mod(vint(-7),vint(3))) == -1);
    CHECK(number(prim_add(low, high)) == -1 && number(prim_sub(low, low)) == 0);
    CHECK(number(prim_mul(low,zero)) == 0 && number(prim_neg(high)) == -high.n);
    CHECK(number(prim_bit_xor(prim_bit_or(low,high),prim_bit_and(high,low))) == -1);
    CHECK(truth(prim_and(prim_gt(high,low),prim_lt(low,zero))));
    CHECK(truth(prim_or(prim_ge(low,zero),prim_le(low,zero))));
    CHECK(truth(prim_not(prim_ne(one,one))) && number(prim_sel(vbool(0),zero,one)) == 1);

    V text = vstr("A\xce\xb1",3);
    V bytes = prim_str_to_bytes(text);
    CHECK(number(prim_str_len(text)) == 3 && number(prim_bytes_len(bytes)) == 3);
    CHECK(number(vpayload(prim_byte_at(bytes,vint(2)))) == 0xb1);
    CHECK(!prim_byte_at(bytes,neg).n && !prim_byte_at(bytes,vint(3)).n);
    CHECK(!prim_str_slice(text,vint(2),vint(2)).n);
    CHECK(!prim_str_slice(text,zero,vint(2)).n);
    CHECK(prim_bytes_slice(bytes,vint(2),vint(2)).n == 1);
    CHECK(prim_bytes_slice(vbytes(0,0),zero,zero).n == 1);
    CHECK(!prim_bytes_slice(bytes,zero,high).n && !prim_bytes_slice(bytes,one,zero).n);
    V tail = vpayload(prim_str_slice(text,one,vint(3)));
    CHECK(truth(prim_eq(prim_str_concat(vstr("A",1),tail),text)));
    CHECK(truth(prim_eq(prim_bytes_concat(vbytes("A",1),prim_str_to_bytes(tail)),bytes)));
    CHECK(truth(prim_eq(vpayload(prim_bytes_to_str(bytes)),text)));
    CHECK(!prim_bytes_to_str(vbytes("\xed\xa0\x80",3)).n);
    CHECK(!prim_bytes_to_str(vbytes("\xc0\x80",2)).n);
    CHECK(!prim_bytes_to_str(vbytes("\xe0\x9f\xbf",3)).n);
    CHECK(!prim_bytes_to_str(vbytes("\xf0\x80\x80\x80",4)).n);
    CHECK(!prim_bytes_to_str(vbytes("\xf4\x90\x80\x80",4)).n);
    CHECK(!prim_bytes_to_str(vbytes("\xf0\x90\x80",3)).n);
    CHECK(prim_bytes_to_str(vbytes("\xf4\x8f\xbf\xbf",4)).n == 1);
    CHECK(prim_bytes_to_str(vbytes("\0",1)).n == 1);

    V originals[] = {zero,one};
    V tuple = vtuple(originals,2), list = vlist(originals,2);
    originals[0] = neg;
    CHECK(vtuple(0,0).tag == UNIT && number(vproj(tuple,0)) == 0);
    CHECK(number(prim_list_len(prim_list_push(list,neg))) == 3);
    CHECK(!prim_list_get(list,neg).n && !prim_list_set(list,vint(2),one).n);
    V newer = vpayload(prim_list_set(list,zero,neg));
    CHECK(number(vpayload(prim_list_get(newer,zero))) == -1);
    CHECK(number(vpayload(prim_list_get(list,zero))) == 0);
    CHECK(truth(prim_ne(vinj(1,list),vinj(1,newer))));
    CHECK(truth(prim_eq(vinj(1,tuple),vinj(1,vtuple((V[]){zero,one},2)))));
    V map = vmap(0,0);
    for (int i = 0; i < 256; i++) {
        int n = (i * 173) % 256;
        map = prim_map_put(map,vint(n),vint(-n));
    }
    V keys = prim_map_keys(map);
    CHECK(number(prim_map_len(map)) == 256 && keys.n == 256);
    for (int i = 0; i < 256; i++) {
        CHECK(number(vpayload(prim_list_get(keys,vint(i)))) == i);
        CHECK(number(vpayload(prim_map_get(map,vint(i)))) == -i);
    }
    V modified = prim_map_put(map,one,high);
    CHECK(modified.n == map.n && truth(prim_ne(map,modified)));
    CHECK(number(vpayload(prim_map_get(map,one))) == -1);
    CHECK(!prim_map_get(map,neg).n && !prim_map_get(map,high).n);
    V keyed = vmap((V[]){tuple,low},1);
    CHECK(number(vpayload(prim_map_get(keyed,vtuple((V[]){zero,one},2)))) == low.n);
    CHECK(truth(prim_eq(keyed,prim_map_put(vmap(0,0),tuple,low))));

#if __STDC_HOSTED__
    REJECT(prim_add(high,one));
    REJECT(prim_sub(low,one));
    REJECT(prim_mul(low,neg));
    REJECT(prim_neg(low));
    REJECT(prim_div(high,zero));
    REJECT(prim_mod(low,neg));
    REJECT(prim_div(low,neg));
    REJECT(prim_eq(one,vbool(1)));
    REJECT(prim_or(vbool(1),one));
    REJECT(prim_and(vbool(0),one));
    REJECT(prim_bytes_len(text));
    REJECT(prim_str_len(bytes));
    REJECT(prim_list_len(tuple));
    REJECT(prim_map_get(keyed,text));
    REJECT(vmap((V[]){one,zero,one,one},2));
    REJECT(vmap((V[]){one,zero,zero,one},2));
    REJECT(vmap(0,~0UL));
    REJECT(vtuple(0,~0UL));
    REJECT(prim_map_get(((V){MAP, high.n, originals}),zero));
    REJECT(prim_list_get(((V){LIST, high.n, originals}),one));
    REJECT(vproj(tuple,2));
    REJECT(vpayload(tuple));
    REJECT(vinj(255,zero));
    REJECT(truth((V){BOOL,2,0}));
    REJECT(vstr("\x80",1));
    REJECT(vbytes(0,1));
    REJECT(allocate(~0UL));
    reset_arena();
    void *first = allocate(1);
    CHECK(!((usize)first & 15));
    allocate((4UL << 20)-16);
    REJECT(allocate(1));
    reset_arena();
    CHECK(allocate(4UL<<20) == first);
    REJECT(allocate(1));
    puts("values tests passed");
#endif
    return 0;
}
