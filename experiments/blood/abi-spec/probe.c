#include "decision_abi.h"
#include <stddef.h>

uint32_t db_probe_v1(db_decision_v1 callback, uint32_t action,
                     uint32_t state, uint32_t proofs)
{
    if (callback == NULL || (state & ~UINT32_C(15)) != 0 ||
        (proofs & ~UINT32_C(255)) != 0 ||
        (proofs & UINT32_C(15)) != state)
        return DB_REJECT;
    /* Independent C-side veto for proposed publication only. This is not a
     * full decision client: the callback must still independently authorize
     * the plan; existing-state read and replay are deliberately out of scope.
     */
    uint32_t allowed = DB_REJECT;
    if (action == DB_ACT_DRAFT && state == 0 && proofs == DB_BODY)
        allowed = DB_DRAFT;
    else if (action == DB_ACT_SUBMIT && state == DB_HAS_DRAFT &&
             proofs == (DB_HAS_DRAFT | DB_CONFIRM | DB_BODY | DB_MATCH))
        allowed = DB_SUBMIT;
    else if (action == DB_ACT_DENY && state == DB_HAS_DRAFT &&
             proofs == DB_HAS_DRAFT)
        allowed = DB_DENY;
    else if (action == DB_ACT_REPLY && state == (DB_HAS_DRAFT | DB_HAS_REQUEST) &&
             proofs == (DB_HAS_DRAFT | DB_HAS_REQUEST | DB_CONFIRM | DB_BODY | DB_MATCH))
        allowed = DB_REPLY;
    if (allowed == DB_REJECT) return DB_REJECT;
    return callback(action, state, proofs) == allowed ? allowed : DB_REJECT;
}
