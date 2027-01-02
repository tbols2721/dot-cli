#include "decision.h"
/* AAPCS64 ABI: w0=action, w1=state, w2=proof; w0=plan.
 * Register-only leaf, no stack access, callees, or callee-saved registers. */
.text
.globl dot_decide_v1
.type dot_decide_v1,%function
.p2align 2
dot_decide_v1:
    hint #34 /* BTI c; compatible hint on earlier CPUs */
    cmp w0,#DOT_ACT_FOLLOW
    b.hi .Linvalid
    tst w2,#0xffffff00
    b.ne .Linvalid
    and w3,w2,#15
    cmp w3,w1
    b.ne .Linvalid
    and w3,w2,#240
    cbz w0,.Linit
    cmp w0,#DOT_ACT_DRAFT
    b.eq .Ldraft
    cmp w1,#DOT_STATE_DRAFT
    b.eq .Lactive
    cmp w1,#DOT_STATE_DENIED_DRAFT
    b.eq .Lactive
    cmp w1,#DOT_STATE_PENDING
    b.eq .Lactive
    cmp w1,#DOT_STATE_REPLIED
    b.ne .Linvalid
.Lactive:
    cmp w0,#DOT_ACT_SUBMIT
    b.eq .Lsubmit
    cmp w0,#DOT_ACT_REPLY
    b.eq .Lreply
    cbnz w3,.Linvalid
    cmp w0,#DOT_ACT_DENY
    b.eq .Ldeny
    cmp w0,#DOT_ACT_READ
    b.eq .Lread
    cmp w1,#DOT_STATE_DRAFT
    b.eq .Lshow_draft
    cmp w1,#DOT_STATE_DENIED_DRAFT
    b.eq .Lshow_denied
    cmp w1,#DOT_STATE_REPLIED
    b.eq .Lshow_replied
    cmp w0,#DOT_ACT_FOLLOW
    b.eq .Lfollow_wait
    mov w0,#DOT_PLAN_SHOW_PENDING
    ret
.Linit:
    orr w3,w1,w3
    cbnz w3,.Linvalid
    mov w0,#DOT_PLAN_INIT
    ret
.Ldraft:
    cbnz w1,.Linvalid
    /* For draft, only BODY is meaningful; compare to the two valid masks. */
    cbz w3,.Lbody
    cmp w3,#DOT_PROOF_BODY
    b.ne .Linvalid
    mov w0,#DOT_PLAN_DRAFT
    ret
.Lsubmit:
    tst w3,#DOT_PROOF_EQUAL
    b.ne .Linvalid
    tst w3,#DOT_PROOF_MATCH
    b.eq .Lsub_check
    tst w3,#DOT_PROOF_BODY
    b.eq .Linvalid
.Lsub_check:
    tst w3,#DOT_PROOF_CONFIRM
    b.eq .Lconfirm
    tst w3,#DOT_PROOF_BODY
    b.eq .Lbody
    cmp w1,#DOT_STATE_DENIED_DRAFT
    b.eq .Lrejected_denied
    tst w3,#DOT_PROOF_MATCH
    b.eq .Lmatch
    cmp w1,#DOT_STATE_DRAFT
    b.eq .Lsubmit_create
    cmp w1,#DOT_STATE_PENDING
    b.eq .Lsubmit_pending
    mov w0,#DOT_PLAN_SUBMIT_REPLIED
    ret
.Lreply:
    tst w3,#DOT_PROOF_EQUAL
    b.eq .Lreply_match
    cmp w1,#DOT_STATE_REPLIED
    b.ne .Linvalid
    tst w3,#DOT_PROOF_MATCH
    b.eq .Linvalid
.Lreply_match:
    tst w3,#DOT_PROOF_MATCH
    b.eq .Lreply_check
    tst w3,#DOT_PROOF_BODY
    b.eq .Linvalid
.Lreply_check:
    tst w3,#DOT_PROOF_CONFIRM
    b.eq .Lconfirm
    tst w3,#DOT_PROOF_BODY
    b.eq .Lbody
    tst w1,#DOT_STATE_REQUEST
    b.eq .Lno_request
    tst w3,#DOT_PROOF_MATCH
    b.eq .Lno_request
    cmp w1,#DOT_STATE_PENDING
    b.eq .Lreply_create
    tst w3,#DOT_PROOF_EQUAL
    b.eq .Lcollision
    mov w0,#DOT_PLAN_REPLY_REPLAY
    ret
.Ldeny:
    tst w1,#DOT_STATE_REQUEST
    b.ne .Lsubmitted
    cmp w1,#DOT_STATE_DENIED_DRAFT
    b.eq .Ldeny_replay
    mov w0,#DOT_PLAN_DENY_CREATE
    ret
.Lread:
    tst w1,#DOT_STATE_REQUEST
    b.eq .Lno_request
    cmp w1,#DOT_STATE_REPLIED
    b.eq .Lread_replied
    mov w0,#DOT_PLAN_READ_PENDING
    ret
.Lsubmit_create: mov w0,#DOT_PLAN_SUBMIT_CREATE; ret
.Lsubmit_pending: mov w0,#DOT_PLAN_SUBMIT_PENDING; ret
.Lreply_create: mov w0,#DOT_PLAN_REPLY_CREATE; ret
.Ldeny_replay: mov w0,#DOT_PLAN_DENY_REPLAY; ret
.Lread_replied: mov w0,#DOT_PLAN_READ_REPLIED; ret
.Lshow_draft: mov w0,#DOT_PLAN_SHOW_DRAFT; ret
.Lshow_denied: mov w0,#DOT_PLAN_SHOW_DENIED; ret
.Lshow_replied: mov w0,#DOT_PLAN_SHOW_REPLIED; ret
.Lfollow_wait: mov w0,#DOT_PLAN_FOLLOW_WAIT; ret
.Linvalid: mov w0,#DOT_REJECT_INVALID; ret
.Lconfirm: mov w0,#DOT_REJECT_CONFIRM; ret
.Lbody: mov w0,#DOT_REJECT_BODY; ret
.Lmatch: mov w0,#DOT_REJECT_MATCH; ret
.Lrejected_denied: mov w0,#DOT_REJECT_DENIED; ret
.Lsubmitted: mov w0,#DOT_REJECT_SUBMITTED; ret
.Lno_request: mov w0,#DOT_REJECT_NO_REQUEST; ret
.Lcollision: mov w0,#DOT_REJECT_COLLISION; ret
.size dot_decide_v1,.-dot_decide_v1
.section .note.GNU-stack,"",%progbits
