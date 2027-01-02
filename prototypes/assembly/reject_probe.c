/* Test-only alternate ABI. All plans reject; verifies no hidden C transition. */
#include "decision.h"
uint32_t dot_decide_v1(uint32_t action,uint32_t state,uint32_t proof_flags){
    (void)action;(void)state;(void)proof_flags;return DOT_REJECT_INVALID;
}
