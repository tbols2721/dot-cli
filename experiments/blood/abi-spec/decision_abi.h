#ifndef DOTCLI_BLOOD_DECISION_ABI_H
#define DOTCLI_BLOOD_DECISION_ABI_H
#include <stdint.h>

/* Proposed value-only ABI probe. NOT a Blood implementation.
 * Uses provisional local vocabulary; not the existing assembly ABI.
 * A future actual Blood export must be verified against a generated header,
 * calling convention, architecture and the independently reviewed C gate.
 */
enum {
    DB_REJECT = 0, DB_DRAFT = 1, DB_SUBMIT = 2, DB_DENY = 3, DB_REPLY = 4
};
enum {
    DB_ACT_DRAFT = 1, DB_ACT_SUBMIT = 2, DB_ACT_DENY = 3, DB_ACT_REPLY = 4
};
enum {
    DB_HAS_DRAFT = UINT32_C(1), DB_HAS_DENIED = UINT32_C(2),
    DB_HAS_REQUEST = UINT32_C(4), DB_HAS_REPLY = UINT32_C(8),
    DB_CONFIRM = UINT32_C(16), DB_BODY = UINT32_C(32),
    DB_MATCH = UINT32_C(64), DB_EQUAL = UINT32_C(128)
};
typedef uint32_t (*db_decision_v1)(uint32_t action, uint32_t state, uint32_t proofs);

/* This synthetic probe authorizes NO real write. It only checks one proposed
 * allowed write plan. Read-only/replay/error UI and all real storage remain
 * unsupported. The stub gate rejects unexpected plan values and irrelevant
 * flags; no fallback turns a rejecting callback into a write.
 */
uint32_t db_probe_v1(db_decision_v1 callback, uint32_t action,
                     uint32_t state, uint32_t proofs);

#endif
