#if !defined(__STDC__) || __STDC__ != 1
#error C++ __STDC__ is wrong
#endif
#if !defined(__STDC_HOSTED__) || __STDC_HOSTED__ != 1
#error C++ __STDC_HOSTED__ is wrong
#endif
#if defined(__STDC_VERSION__)
#error C++ must not define __STDC_VERSION__
#endif
#if !defined(__cplusplus) || __cplusplus != 201703L
#error default C++17 __cplusplus is wrong
#endif
#if __STDC_UTF_16__ != 1 || __STDC_UTF_32__ != 1
#error C++ UTF predefined macros are wrong
#endif
#if __STDC_NO_THREADS__ != 1 || __STDC_EMBED_EMPTY__ != 2 || __STDC_EMBED_FOUND__ != 1 || __STDC_EMBED_NOT_FOUND__ != 0
#error C++ standard C environment macros are wrong
#endif
#if __FPCLASS_SNAN != 0x0001 || __FPCLASS_QNAN != 0x0002 || __FPCLASS_NEGINF != 0x0004 || __FPCLASS_NEGNORMAL != 0x0008 || __FPCLASS_NEGSUBNORMAL != 0x0010 || __FPCLASS_NEGZERO != 0x0020 || __FPCLASS_POSZERO != 0x0040 || __FPCLASS_POSSUBNORMAL != 0x0080 || __FPCLASS_POSNORMAL != 0x0100 || __FPCLASS_POSINF != 0x0200
#error C++ floating-point classification macros are wrong
#endif
#if defined(__FPCLASS_NAN) || defined(__FPCLASS_INF) || defined(__STDC_ISO_10646__) || defined(__STDC_MB_MIGHT_NEQ_WC__)
#error C++ unsupported environment macros must remain undefined
#endif
#if __CHAR_BIT__ != 8 || __SIZEOF_SHORT__ != 2 || __SIZEOF_INT__ != 4 || __SIZEOF_LONG__ != 8 || __SIZEOF_LONG_LONG__ != 8 || __SIZEOF_POINTER__ != 8
#error C++ target integer layout macros are wrong
#endif
#if __SIZEOF_FLOAT__ != 4 || __SIZEOF_DOUBLE__ != 8 || __SIZEOF_LONG_DOUBLE__ != 8 || __SIZEOF_INT128__ != 16 || __SIZEOF_PTRDIFF_T__ != 8 || __SIZEOF_SIZE_T__ != 8 || __SIZEOF_WCHAR_T__ != 4 || __SIZEOF_WINT_T__ != 4
#error C++ scalar size macros are wrong
#endif
#if __BOOL_WIDTH__ != 1 || __SHRT_WIDTH__ != 16 || __INT_WIDTH__ != 32 || __LONG_WIDTH__ != 64 || __LLONG_WIDTH__ != 64 || __POINTER_WIDTH__ != 64 || _LP64 != 1 || __LP64__ != 1
#error C++ scalar width and LP64 macros are wrong
#endif
#if defined(__SIZEOF_FLOAT16__) || defined(__SIZEOF_BOOL__) || defined(__SCHAR_WIDTH__) || defined(__CHAR_WIDTH__) || defined(__UCHAR_WIDTH__) || defined(__INT128_WIDTH__) || defined(__LP32__) || defined(_LP32)
#error C++ unsupported scalar layout macros must remain undefined
#endif
#if __ORDER_LITTLE_ENDIAN__ != 1234 || __ORDER_BIG_ENDIAN__ != 4321 || __ORDER_PDP_ENDIAN__ != 3412 || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__ || __LITTLE_ENDIAN__ != 1 || __BIGGEST_ALIGNMENT__ != 8 || __PIC__ != 2 || __pic__ != 2
#error C++ byte order, alignment, and PIC macros are wrong
#endif
#if !defined(__REGISTER_PREFIX__) || !defined(__USER_LABEL_PREFIX__)
#error C++ register and user label prefix macros must be defined
#endif
#if defined(__BIG_ENDIAN__) || defined(__PDP_ENDIAN__) || defined(__PIE__) || defined(__pie__)
#error C++ unsupported target layout macros must remain undefined
#endif
#if __SCHAR_MAX__ != 127 || __SHRT_MAX__ != 32767 || __INT_MAX__ != 2147483647 || __LONG_MAX__ != 9223372036854775807L || __LONG_LONG_MAX__ != 9223372036854775807LL
#error C++ signed integer maximum macros are wrong
#endif
#if __INT8_MAX__ != 127 || __INT16_MAX__ != 32767 || __INT32_MAX__ != 2147483647 || __INT64_MAX__ != 9223372036854775807LL || __UINT8_MAX__ != 255 || __UINT16_MAX__ != 65535 || __UINT32_MAX__ != 4294967295U || __UINT64_MAX__ != 18446744073709551615ULL
#error C++ fixed-width integer maximum macros are wrong
#endif
#if defined(__INT8_WIDTH__) || defined(__INT16_WIDTH__) || defined(__INT32_WIDTH__) || defined(__INT64_WIDTH__) || defined(__UINT8_WIDTH__) || defined(__UINT16_WIDTH__) || defined(__UINT32_WIDTH__) || defined(__UINT64_WIDTH__)
#error C++ fixed-width integer WIDTH macros must remain undefined
#endif
#if !defined(__INT8_C) || !defined(__INT16_C) || !defined(__INT32_C) || !defined(__INT64_C) || !defined(__UINT8_C) || !defined(__UINT16_C) || !defined(__UINT32_C) || !defined(__UINT64_C)
#error C++ exact-width constant macros must be defined
#endif
#if __INT8_C(1) != 1 || __INT16_C(2) != 2 || __INT32_C(3) != 3 || __INT64_C(4) != 4LL || __UINT8_C(5) != 5 || __UINT16_C(6) != 6 || __UINT32_C(7) != 7U || __UINT64_C(8) != 8ULL
#error C++ exact-width constant macro values are wrong
#endif
#if !defined(__INT8_C_SUFFIX__) || !defined(__INT16_C_SUFFIX__) || !defined(__INT32_C_SUFFIX__) || !defined(__INT64_C_SUFFIX__) || !defined(__UINT8_C_SUFFIX__) || !defined(__UINT16_C_SUFFIX__) || !defined(__UINT32_C_SUFFIX__) || !defined(__UINT64_C_SUFFIX__)
#error C++ exact-width constant suffix macros must be defined
#endif
#if defined(__INTPTR_C) || defined(__UINTPTR_C) || defined(__INTPTR_C_SUFFIX__) || defined(__UINTPTR_C_SUFFIX__)
#error C++ pointer-width constant macros must remain undefined
#endif
#if __INTPTR_MAX__ != 9223372036854775807L || __UINTPTR_MAX__ != 18446744073709551615UL || __SIZE_MAX__ != 18446744073709551615UL || __PTRDIFF_MAX__ != 9223372036854775807L
#error C++ sized integer maximum macros are wrong
#endif
#if __INTPTR_WIDTH__ != 64 || __UINTPTR_WIDTH__ != 64 || __SIZE_WIDTH__ != 64 || __PTRDIFF_WIDTH__ != 64
#error C++ sized integer width macros are wrong
#endif
#if __INTMAX_C(7) != 7L || __UINTMAX_C(9) != 9UL || __INTMAX_MAX__ != 9223372036854775807L || __UINTMAX_MAX__ != 18446744073709551615UL
#error C++ widest integer value macros are wrong
#endif
#if __INTMAX_WIDTH__ != 64 || __UINTMAX_WIDTH__ != 64
#error C++ widest integer width macros are wrong
#endif
#if __SIG_ATOMIC_MAX__ != 2147483647 || __WCHAR_MAX__ != 2147483647 || __WINT_MAX__ != 2147483647
#error C++ character-related maximum macros are wrong
#endif
#if __SIG_ATOMIC_WIDTH__ != 32 || __WCHAR_WIDTH__ != 32 || __WINT_WIDTH__ != 32
#error C++ character-related width macros are wrong
#endif
#if defined(__SIG_ATOMIC_TYPE__)
#error C++ SIG_ATOMIC_TYPE must remain undefined
#endif
#if __INT_LEAST8_MAX__ != 127 || __INT_LEAST16_MAX__ != 32767 || __INT_LEAST32_MAX__ != 2147483647 || __INT_LEAST64_MAX__ != 9223372036854775807LL || __UINT_LEAST8_MAX__ != 255 || __UINT_LEAST16_MAX__ != 65535 || __UINT_LEAST32_MAX__ != 4294967295U || __UINT_LEAST64_MAX__ != 18446744073709551615ULL
#error C++ least-width maximum macros are wrong
#endif
#if __INT_LEAST8_WIDTH__ != 8 || __INT_LEAST16_WIDTH__ != 16 || __INT_LEAST32_WIDTH__ != 32 || __INT_LEAST64_WIDTH__ != 64
#error C++ signed least-width macros are wrong
#endif
#if defined(__UINT_LEAST8_WIDTH__) || defined(__UINT_LEAST16_WIDTH__) || defined(__UINT_LEAST32_WIDTH__) || defined(__UINT_LEAST64_WIDTH__)
#error C++ unsigned least-width WIDTH macros must remain undefined
#endif
#if __INT_FAST8_MAX__ != 127 || __INT_FAST16_MAX__ != 32767 || __INT_FAST32_MAX__ != 2147483647 || __INT_FAST64_MAX__ != 9223372036854775807LL || __UINT_FAST8_MAX__ != 255 || __UINT_FAST16_MAX__ != 65535 || __UINT_FAST32_MAX__ != 4294967295U || __UINT_FAST64_MAX__ != 18446744073709551615ULL
#error C++ fast integer maximum macros are wrong
#endif
#if __INT_FAST8_WIDTH__ != 8 || __INT_FAST16_WIDTH__ != 16 || __INT_FAST32_WIDTH__ != 32 || __INT_FAST64_WIDTH__ != 64
#error C++ signed fast integer width macros are wrong
#endif
#if defined(__UINT_FAST8_WIDTH__) || defined(__UINT_FAST16_WIDTH__) || defined(__UINT_FAST32_WIDTH__) || defined(__UINT_FAST64_WIDTH__)
#error C++ unsigned fast integer WIDTH macros must remain undefined
#endif
#if __FLT_RADIX__ != 2 || __FLT_EVAL_METHOD__ != 0 || __FP_FAST_FMA != 1 || __FP_FAST_FMAF != 1
#error C++ floating evaluation predefined macros are wrong
#endif
#if defined(__FLT_EVAL_METHOD_TS_18661_3__) || defined(__FLT_ROUNDS__) || defined(__FP_FAST_FMAL) || defined(__FP_FAST_FMAF16) || defined(__STDC_IEC_559__) || defined(__STDC_IEC_559_COMPLEX__) || defined(__STDC_IEC_60559_BFP__) || defined(__STDC_IEC_60559_COMPLEX__)
#error C++ unsupported floating evaluation macros must remain undefined
#endif
#if __FLT_MANT_DIG__ != 24 || __FLT_DIG__ != 6 || __FLT_DECIMAL_DIG__ != 9 || __FLT_MIN_EXP__ != (-125) || __FLT_MIN_10_EXP__ != (-37) || __FLT_MAX_EXP__ != 128 || __FLT_MAX_10_EXP__ != 38 || __FLT_HAS_DENORM__ != 1 || __DBL_MANT_DIG__ != 53 || __DBL_DIG__ != 15 || __DBL_DECIMAL_DIG__ != 17 || __DBL_MIN_EXP__ != (-1021) || __DBL_MIN_10_EXP__ != (-307) || __DBL_MAX_EXP__ != 1024 || __DBL_MAX_10_EXP__ != 308 || __DBL_HAS_DENORM__ != 1 || __LDBL_MANT_DIG__ != 53 || __LDBL_DIG__ != 15 || __LDBL_DECIMAL_DIG__ != 17 || __LDBL_MIN_EXP__ != (-1021) || __LDBL_MIN_10_EXP__ != (-307) || __LDBL_MAX_EXP__ != 1024 || __LDBL_MAX_10_EXP__ != 308 || __LDBL_HAS_DENORM__ != 1 || __DECIMAL_DIG__ != 17
#error C++ floating characteristic macros are wrong
#endif
#if __ATOMIC_RELAXED != 0 || __ATOMIC_CONSUME != 1 || __ATOMIC_ACQUIRE != 2 || __ATOMIC_RELEASE != 3 || __ATOMIC_ACQ_REL != 4 || __ATOMIC_SEQ_CST != 5
#error C++ atomic memory order macros are wrong
#endif
#if __CLANG_ATOMIC_BOOL_LOCK_FREE != 2 || __CLANG_ATOMIC_CHAR_LOCK_FREE != 2 || __CLANG_ATOMIC_SHORT_LOCK_FREE != 2 || __CLANG_ATOMIC_INT_LOCK_FREE != 2 || __CLANG_ATOMIC_LONG_LOCK_FREE != 2 || __CLANG_ATOMIC_LLONG_LOCK_FREE != 2 || __CLANG_ATOMIC_POINTER_LOCK_FREE != 2 || __CLANG_ATOMIC_WCHAR_T_LOCK_FREE != 2 || __CLANG_ATOMIC_CHAR16_T_LOCK_FREE != 2 || __CLANG_ATOMIC_CHAR32_T_LOCK_FREE != 2
#error C++ Clang atomic lock-free macros are wrong
#endif
#if __GCC_ATOMIC_BOOL_LOCK_FREE != 2 || __GCC_ATOMIC_CHAR_LOCK_FREE != 2 || __GCC_ATOMIC_SHORT_LOCK_FREE != 2 || __GCC_ATOMIC_INT_LOCK_FREE != 2 || __GCC_ATOMIC_LONG_LOCK_FREE != 2 || __GCC_ATOMIC_LLONG_LOCK_FREE != 2 || __GCC_ATOMIC_POINTER_LOCK_FREE != 2 || __GCC_ATOMIC_WCHAR_T_LOCK_FREE != 2 || __GCC_ATOMIC_CHAR16_T_LOCK_FREE != 2 || __GCC_ATOMIC_CHAR32_T_LOCK_FREE != 2 || __GCC_ATOMIC_TEST_AND_SET_TRUEVAL != 1
#error C++ GCC atomic lock-free macros are wrong
#endif
#if defined(__ATOMIC_HLE_ACQUIRE) || defined(__ATOMIC_HLE_RELEASE) || defined(__CLANG_ATOMIC_INT128_LOCK_FREE) || defined(__GCC_ATOMIC_INT128_LOCK_FREE) || defined(__CLANG_ATOMIC_CHAR8_T_LOCK_FREE) || defined(__GCC_ATOMIC_CHAR8_T_LOCK_FREE) || defined(__CLANG_ATOMIC_FLOAT_LOCK_FREE) || defined(__CLANG_ATOMIC_DOUBLE_LOCK_FREE) || defined(__CLANG_ATOMIC_LONG_DOUBLE_LOCK_FREE)
#error C++ unsupported atomic extension macros must remain undefined
#endif
#if __GCC_HAVE_SYNC_COMPARE_AND_SWAP_1 != 1 || __GCC_HAVE_SYNC_COMPARE_AND_SWAP_2 != 1 || __GCC_HAVE_SYNC_COMPARE_AND_SWAP_4 != 1 || __GCC_HAVE_SYNC_COMPARE_AND_SWAP_8 != 1 || __GCC_HAVE_SYNC_COMPARE_AND_SWAP_16 != 1
#error C++ compare-and-swap capability macros are wrong
#endif
#if __FLT_HAS_INFINITY__ != 1 || __FLT_HAS_QUIET_NAN__ != 1 || __DBL_HAS_INFINITY__ != 1 || __DBL_HAS_QUIET_NAN__ != 1 || __LDBL_HAS_INFINITY__ != 1 || __LDBL_HAS_QUIET_NAN__ != 1
#error C++ floating special-value capability macros are wrong
#endif
#if defined(__GCC_HAVE_SYNC_COMPARE_AND_SWAP_32) || defined(__GCC_HAVE_SYNC_COMPARE_AND_SWAP) || defined(__FLT128_HAS_INFINITY__) || defined(__FLT128_HAS_QUIET_NAN__)
#error C++ unsupported capability macros must remain undefined
#endif
#if __FLT16_MANT_DIG__ != 11 || __FLT16_DIG__ != 3 || __FLT16_DECIMAL_DIG__ != 5 || __FLT16_MIN_EXP__ != (-13) || __FLT16_MIN_10_EXP__ != (-4) || __FLT16_MAX_EXP__ != 16 || __FLT16_MAX_10_EXP__ != 4 || __FLT16_HAS_DENORM__ != 1 || __FLT16_HAS_INFINITY__ != 1 || __FLT16_HAS_QUIET_NAN__ != 1
#error C++ half-precision characteristic macros are wrong
#endif
#if defined(__FLT16_TRUE_MIN__) || defined(__FLT16_NORM_MIN__) || defined(__FLT16_HAS_SUBNORM__) || defined(__FLT16_IS_IEC_60559__) || defined(__FLT16_EVAL_METHOD__)
#error C++ unsupported half-precision macros must remain undefined
#endif
#if defined(__FLT_HAS_SUBNORM__) || defined(__DBL_HAS_SUBNORM__) || defined(__LDBL_HAS_SUBNORM__)
#error C++ floating HAS_SUBNORM macros must remain undefined
#endif
#if defined(__FLT_TRUE_MIN__) || defined(__DBL_TRUE_MIN__) || defined(__LDBL_TRUE_MIN__) || defined(__FLT_NORM_MIN__) || defined(__DBL_NORM_MIN__) || defined(__LDBL_NORM_MIN__)
#error C++ floating TRUE_MIN and NORM_MIN macros must remain undefined
#endif
#if __aarch64__ != 1 || __arm64 != 1 || __arm64__ != 1 || __AARCH64EL__ != 1 || __AARCH64_CMODEL_SMALL__ != 1 || __AARCH64_SIMD__ != 1 || __APPLE__ != 1 || __MACH__ != 1
#error C++ AArch64 Darwin target identity macros are wrong
#endif
#if __APPLE_CC__ != 6000 || __DYNAMIC__ != 1 || __ARM_ACLE != 202420 || __FUNCTION_MULTI_VERSIONING_SUPPORT_LEVEL != 202430
#error C++ Apple and ARM ACLE version macros are wrong
#endif
#if __ARM_ACLE_VERSION(2024, 2, 0) != 202420 || __ARM_ACLE_VERSION(2025, 1, 7) != 202517
#error C++ ARM ACLE version encoder is wrong
#endif
#if defined(__STATIC__)
#error default C++ dynamic compilation must not define __STATIC__
#endif
#if __clang_major__ >= 23 && (!defined(__ARM_PREFETCH_RANGE) || __ARM_PREFETCH_RANGE != 1)
#error pinned C++ ARM prefetch-range macro is wrong
#endif
#if __ARM64_ARCH_8__ != 1 || __ARM_64BIT_STATE != 1 || __ARM_ALIGN_MAX_STACK_PWR != 4 || __ARM_ARCH != 8 || __ARM_ARCH_8_2__ != 1 || __ARM_ARCH_8_3__ != 1 || __ARM_ARCH_8_4__ != 1 || __ARM_ARCH_8_5__ != 1 || __ARM_ARCH_ISA_A64 != 1 || __ARM_ARCH_PROFILE != 'A'
#error C++ ARM architecture predefined macros are wrong
#endif
#if __ARM_FEATURE_CLZ != 1 || __ARM_FEATURE_DIV != 1 || __ARM_FEATURE_FMA != 1 || __ARM_FEATURE_IDIV != 1 || __ARM_FEATURE_UNALIGNED != 1 || __ARM_FEATURE_ATOMICS != 1
#error C++ baseline ARM feature macros are wrong
#endif
#if __ARM_FP != 0xE || __ARM_FP16_ARGS != 1 || __ARM_FP16_FORMAT_IEEE != 1 || __ARM_NEON != 1 || __ARM_NEON__ != 1 || __ARM_NEON_FP != 0xE || __ARM_PCS_AAPCS64 != 1 || __ARM_SIZEOF_MINIMAL_ENUM != 4 || __ARM_SIZEOF_WCHAR_T != 4
#error C++ ARM floating-point, NEON, and ABI macros are wrong
#endif
#if defined(__AARCH64EB__) || defined(__arm__) || defined(__arm) || defined(__AARCH64_CMODEL_TINY__) || defined(__AARCH64_CMODEL_LARGE__) || defined(__ARM_ARCH_ISA_ARM) || defined(__ARM_ARCH_ISA_THUMB) || defined(__ARM_PCS_VFP) || defined(__ARM_EABI__) || defined(__ARM_FEATURE_DSP) || defined(__ARM_FEATURE_MVE) || defined(__ARM_FEATURE_SVE)
#error incompatible C++ ARM target variant macros must remain undefined
#endif
#if __ARM_FEATURE_AES != 1 || __ARM_FEATURE_BTI != 1 || __ARM_FEATURE_COMPLEX != 1 || __ARM_FEATURE_CRC32 != 1 || __ARM_FEATURE_CRYPTO != 1 || __ARM_FEATURE_DIRECTED_ROUNDING != 1 || __ARM_FEATURE_DOTPROD != 1 || __ARM_FEATURE_FP16_FML != 1 || __ARM_FEATURE_FP16_SCALAR_ARITHMETIC != 1 || __ARM_FEATURE_FP16_VECTOR_ARITHMETIC != 1 || __ARM_FEATURE_FRINT != 1 || __ARM_FEATURE_JCVT != 1 || __ARM_FEATURE_LDREX != 0xF || __ARM_FEATURE_NUMERIC_MAXMIN != 1 || __ARM_FEATURE_PAUTH != 1 || __ARM_FEATURE_QRDMX != 1 || __ARM_FEATURE_RCPC != 1 || __ARM_FEATURE_SHA2 != 1 || __ARM_FEATURE_SHA3 != 1 || __ARM_FEATURE_SHA512 != 1 || __ARM_NEON_SVE_BRIDGE != 1 || __ARM_STATE_ZA != 1 || __ARM_STATE_ZT0 != 1
#error C++ advanced ARM feature and state macros are wrong
#endif
#if defined(__ARM_FEATURE_BF16) || defined(__ARM_FEATURE_SVE2) || defined(__ARM_FEATURE_SVE_BITS) || defined(__ARM_FEATURE_SM4) || defined(__ARM_FEATURE_I8MM) || defined(__ARM_FEATURE_MATMUL_INT8) || defined(__ARM_FEATURE_F32MM) || defined(__ARM_FEATURE_F64MM) || defined(__ARM_FEATURE_LS64) || defined(__ARM_FEATURE_MOPS) || defined(__ARM_FEATURE_CSSC) || defined(__ARM_FEATURE_SME) || defined(__ARM_FEATURE_SME2) || defined(__ARM_FEATURE_PAUTH_LR) || defined(__ARM_FEATURE_PAC_DEFAULT) || defined(__ARM_FEATURE_BTI_DEFAULT)
#error unsupported C++ advanced ARM feature macros must remain undefined
#endif
#if !defined(__llvm__) || __llvm__ != 1 || !defined(__clang__) || __clang__ != 1 || !defined(__clang_major__) || !defined(__clang_minor__) || !defined(__clang_patchlevel__) || !defined(__clang_version__) || !defined(__VERSION__) || !defined(__clang_literal_encoding__) || !defined(__clang_wide_literal_encoding__) || __CONSTANT_CFSTRINGS__ != 1 || __OBJC_BOOL_IS_BOOL != 1
#error C++ Clang frontend identification macros are missing
#endif
#if __PRAGMA_REDEFINE_EXTNAME != 1 || defined(__PRAGMA_REDEFINE_EXTNAME__)
#error C++ pragma redefine-extname macro spelling is wrong
#endif
#if __clang_major__ >= 23
#if __clang_major__ != 23 || __clang_minor__ != 1 || __clang_patchlevel__ != 8
#error pinned C++ Clang 23.1.8 identification macros are wrong
#endif
#endif
#if !defined(__GXX_WEAK__) || __GXX_WEAK__ != 1 || !defined(__private_extern__)
#error C++ GNU weak and private extern macros are wrong
#endif
#if __GNUC__ != 4 || __GNUC_MINOR__ != 2 || __GNUC_PATCHLEVEL__ != 1 || __GXX_ABI_VERSION != 1002 || __GCC_ASM_FLAG_OUTPUTS__ != 1 || __GCC_HAVE_DWARF2_CFI_ASM != 1 || __GCC_CONSTRUCTIVE_SIZE != 64 || __GCC_DESTRUCTIVE_SIZE != 256
#error GNU C++ compatibility predefined macros are wrong
#endif
#if __GNUG__ != 4 || __GNUC_GNU_INLINE__ != 1 || __GXX_RTTI != 1 || __GXX_EXPERIMENTAL_CXX0X__ != 1 || __DEPRECATED != 1 || __EXCEPTIONS != 1 || __STDCPP_THREADS__ != 1 || __STDCPP_DEFAULT_NEW_ALIGNMENT__ != 16UL || __GLIBCXX_BITSIZE_INT_N_0 != 128
#error baseline C++ predefined macros are wrong
#endif
#if defined(__GNUC_STDC_INLINE__) || defined(__GXX_WEAK)
#error unsupported C++ compatibility macros must remain undefined
#endif
#define GNU_CXX_CAT_INNER(a,b) a##b
#define GNU_CXX_CAT(a,b) GNU_CXX_CAT_INNER(a,b)
#define GNU_CXX_CHECK_16UL 1
#define GNU_CXX_CHECK___int128 1
#if GNU_CXX_CAT(GNU_CXX_CHECK_, __STDCPP_DEFAULT_NEW_ALIGNMENT__) != 1
#error C++ default new alignment must preserve the exact 16UL token
#endif
#if GNU_CXX_CAT(GNU_CXX_CHECK_, __GLIBCXX_TYPE_INT_N_0) != 1
#error C++ 128-bit integer type macro must preserve the exact __int128 token
#endif
#if __cpp_aggregate_bases != 201603L || __cpp_aggregate_nsdmi != 201304L || __cpp_alias_templates != 200704L || __cpp_aligned_new != 201606L || __cpp_attributes != 200809L || __cpp_binary_literals != 201304L || __cpp_capture_star_this != 201603L || __cpp_constexpr != 201603L || __cpp_constexpr_in_decltype != 201711L || __cpp_decltype != 200707L || __cpp_decltype_auto != 201304L || __cpp_deduction_guides != 201703L || __cpp_delegating_constructors != 200604L || __cpp_deleted_function != 202403L
#error C++ feature-test macros are wrong (group 1)
#endif
#if __cpp_digit_separators != 201309L || __cpp_enumerator_attributes != 201411L || __cpp_exceptions != 199711L || __cpp_fold_expressions != 201603L || __cpp_generic_lambdas != 201304L || __cpp_guaranteed_copy_elision != 201606L || __cpp_hex_float != 201603L || __cpp_if_constexpr != 201606L || __cpp_impl_destroying_delete != 201806L || __cpp_inheriting_constructors != 201511L || __cpp_init_captures != 201304L || __cpp_initializer_lists != 200806L || __cpp_inline_variables != 201606L || __cpp_lambdas != 200907L
#error C++ feature-test macros are wrong (group 2)
#endif
#if __cpp_namespace_attributes != 201411L || __cpp_nested_namespace_definitions != 201411L || __cpp_noexcept_function_type != 201510L || __cpp_nontype_template_args != 201411L || __cpp_nontype_template_parameter_auto != 201606L || __cpp_nsdmi != 200809L || __cpp_pack_indexing != 202311L || __cpp_placeholder_variables != 202306L || __cpp_range_based_for != 201603L || __cpp_raw_strings != 200710L || __cpp_ref_qualifiers != 200710L || __cpp_return_type_deduction != 201304L || __cpp_rtti != 199711L
#error C++ feature-test macros are wrong (group 3)
#endif
#if __clang_major__ >= 23
#if __cpp_named_character_escapes != 202606L
#error pinned C++ named-character escape feature value is wrong
#endif
#else
#if __cpp_named_character_escapes != 202207L
#error development-oracle named-character escape feature value is wrong
#endif
#endif
#if __cpp_rvalue_references != 200610L || __cpp_static_assert != 202306L || __cpp_static_call_operator != 202207L || __cpp_structured_bindings != 202411L || __cpp_template_auto != 201606L || __cpp_template_template_args != 201611L || __cpp_threadsafe_static_init != 200806L || __cpp_unicode_characters != 200704L || __cpp_unicode_literals != 200710L || __cpp_user_defined_literals != 200809L || __cpp_variable_templates != 201304L || __cpp_variadic_friend != 202403L || __cpp_variadic_templates != 200704L || __cpp_variadic_using != 201611L
#error C++ feature-test macros are wrong (group 4)
#endif
#if __clang_major__ >= 23 && __cpp_trivial_relocatability != 202502L
#error pinned C++ trivial-relocatability feature value is wrong
#endif
int main(){__INTPTR_TYPE__ ip=0; __UINTPTR_TYPE__ up=0; __SIZE_TYPE__ size=0; __PTRDIFF_TYPE__ diff=0; __INTMAX_TYPE__ im=__INTMAX_C(0); __UINTMAX_TYPE__ um=__UINTMAX_C(0); __WCHAR_TYPE__ wc=0; __WINT_TYPE__ wi=0; __CHAR16_TYPE__ c16=0; __CHAR32_TYPE__ c32=0; __INT_LEAST8_TYPE__ l8=0; __INT_LEAST16_TYPE__ l16=0; __INT_LEAST32_TYPE__ l32=0; __INT_LEAST64_TYPE__ l64=0; __UINT_LEAST8_TYPE__ u8=0; __UINT_LEAST16_TYPE__ u16=0; __UINT_LEAST32_TYPE__ u32=0; __UINT_LEAST64_TYPE__ u64=0; __INT_FAST8_TYPE__ f8=0; __INT_FAST16_TYPE__ f16=0; __INT_FAST32_TYPE__ f32=0; __INT_FAST64_TYPE__ f64=0; __UINT_FAST8_TYPE__ uf8=0; __UINT_FAST16_TYPE__ uf16=0; __UINT_FAST32_TYPE__ uf32=0; __UINT_FAST64_TYPE__ uf64=0; return __STDC__ + __STDC_HOSTED__ + ip + up + size + diff + im + um + wc + wi + c16 + c32 + l8 + l16 + l32 + l64 + u8 + u16 + u32 + u64 + f8 + f16 + f32 + f64 + uf8 + uf16 + uf32 + uf64 + 40;}
