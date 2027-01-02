#ifndef DOT_DECISION_V1_H
#define DOT_DECISION_V1_H
/* Value-only ABI. All arguments and the returned plan are uint32_t.
 * Unknown actions, presence bits, proof bits and impossible states reject.
 * Low proof bits correspond exactly to present, independently validated files.
 * No pointer, descriptor, memory ownership, syscall, crypto or I/O crosses ABI. */
#define DOT_ACT_INIT 0
#define DOT_ACT_DRAFT 1
#define DOT_ACT_SUBMIT 2
#define DOT_ACT_DENY 3
#define DOT_ACT_READ 4
#define DOT_ACT_REPLY 5
#define DOT_ACT_SHOW 6
#define DOT_ACT_FOLLOW 7
#define DOT_STATE_DRAFT 1
#define DOT_STATE_DENIED 2
#define DOT_STATE_REQUEST 4
#define DOT_STATE_REPLY 8
#define DOT_STATE_PENDING 5
#define DOT_STATE_DENIED_DRAFT 3
#define DOT_STATE_REPLIED 13
#define DOT_PROOF_CONFIRM 16
#define DOT_PROOF_BODY 32
#define DOT_PROOF_MATCH 64
#define DOT_PROOF_EQUAL 128
#define DOT_REJECT_INVALID 0
#define DOT_PLAN_INIT 1
#define DOT_PLAN_DRAFT 2
#define DOT_PLAN_SUBMIT_CREATE 3
#define DOT_PLAN_SUBMIT_PENDING 4
#define DOT_PLAN_SUBMIT_REPLIED 5
#define DOT_PLAN_DENY_CREATE 6
#define DOT_PLAN_DENY_REPLAY 7
#define DOT_PLAN_READ_PENDING 8
#define DOT_PLAN_READ_REPLIED 9
#define DOT_PLAN_REPLY_CREATE 10
#define DOT_PLAN_REPLY_REPLAY 11
#define DOT_PLAN_SHOW_DRAFT 12
#define DOT_PLAN_SHOW_DENIED 13
#define DOT_PLAN_SHOW_PENDING 14
#define DOT_PLAN_SHOW_REPLIED 15
#define DOT_PLAN_FOLLOW_WAIT 16
#define DOT_REJECT_CONFIRM 17
#define DOT_REJECT_BODY 18
#define DOT_REJECT_MATCH 19
#define DOT_REJECT_DENIED 20
#define DOT_REJECT_SUBMITTED 21
#define DOT_REJECT_NO_REQUEST 22
#define DOT_REJECT_COLLISION 23
#ifndef __ASSEMBLER__
#include <stdint.h>
uint32_t dot_decide_v1(uint32_t action,uint32_t state,uint32_t proof_flags);
#endif
#endif
