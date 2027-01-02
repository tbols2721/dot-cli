#include "decision.h"
/* SysV AMD64 ABI: edi=action, esi=state, edx=proof; eax=plan.
 * Leaf, register-only, no stack access or calls, volatile registers only. */
.text
.globl dot_decide_v1
.type dot_decide_v1,@function
dot_decide_v1:
    endbr64
    cmpl $DOT_ACT_FOLLOW,%edi
    ja .Linvalid
    testl $0xffffff00,%edx
    jnz .Linvalid
    movl %edx,%ecx
    andl $15,%ecx
    cmpl %esi,%ecx
    jne .Linvalid
    movl %edx,%ecx
    andl $240,%ecx
    testl %edi,%edi
    jz .Linit
    cmpl $DOT_ACT_DRAFT,%edi
    je .Ldraft
    cmpl $DOT_STATE_DRAFT,%esi
    je .Lactive
    cmpl $DOT_STATE_DENIED_DRAFT,%esi
    je .Lactive
    cmpl $DOT_STATE_PENDING,%esi
    je .Lactive
    cmpl $DOT_STATE_REPLIED,%esi
    jne .Linvalid
.Lactive:
    cmpl $DOT_ACT_SUBMIT,%edi
    je .Lsubmit
    cmpl $DOT_ACT_REPLY,%edi
    je .Lreply
    testl %ecx,%ecx
    jnz .Linvalid
    cmpl $DOT_ACT_DENY,%edi
    je .Ldeny
    cmpl $DOT_ACT_READ,%edi
    je .Lread
    /* Show and follow retain a distinct wait result for pending only. */
    cmpl $DOT_STATE_DRAFT,%esi
    je .Lshow_draft
    cmpl $DOT_STATE_DENIED_DRAFT,%esi
    je .Lshow_denied
    cmpl $DOT_STATE_REPLIED,%esi
    je .Lshow_replied
    cmpl $DOT_ACT_FOLLOW,%edi
    je .Lfollow_wait
    movl $DOT_PLAN_SHOW_PENDING,%eax
    ret
.Linit:
    orl %esi,%ecx
    jnz .Linvalid
    movl $DOT_PLAN_INIT,%eax
    ret
.Ldraft:
    testl %esi,%esi
    jnz .Linvalid
    testl $208,%ecx /* confirm/match/equal irrelevant */
    jnz .Linvalid
    testl $DOT_PROOF_BODY,%ecx
    jz .Lbody
    movl $DOT_PLAN_DRAFT,%eax
    ret
.Lsubmit:
    testl $DOT_PROOF_EQUAL,%ecx
    jnz .Linvalid
    testl $DOT_PROOF_MATCH,%ecx
    jz .Lsub_check
    testl $DOT_PROOF_BODY,%ecx
    jz .Linvalid
.Lsub_check:
    testl $DOT_PROOF_CONFIRM,%ecx
    jz .Lconfirm
    testl $DOT_PROOF_BODY,%ecx
    jz .Lbody
    cmpl $DOT_STATE_DENIED_DRAFT,%esi
    je .Lrejected_denied
    testl $DOT_PROOF_MATCH,%ecx
    jz .Lmatch
    cmpl $DOT_STATE_DRAFT,%esi
    je .Lsubmit_create
    cmpl $DOT_STATE_PENDING,%esi
    je .Lsubmit_pending
    movl $DOT_PLAN_SUBMIT_REPLIED,%eax
    ret
.Lreply:
    testl $DOT_PROOF_EQUAL,%ecx
    jz .Lreply_match
    cmpl $DOT_STATE_REPLIED,%esi
    jne .Linvalid
    testl $DOT_PROOF_MATCH,%ecx
    jz .Linvalid
.Lreply_match:
    testl $DOT_PROOF_MATCH,%ecx
    jz .Lreply_check
    testl $DOT_PROOF_BODY,%ecx
    jz .Linvalid
.Lreply_check:
    testl $DOT_PROOF_CONFIRM,%ecx
    jz .Lconfirm
    testl $DOT_PROOF_BODY,%ecx
    jz .Lbody
    testl $DOT_STATE_REQUEST,%esi
    jz .Lno_request
    testl $DOT_PROOF_MATCH,%ecx
    jz .Lno_request
    cmpl $DOT_STATE_PENDING,%esi
    je .Lreply_create
    testl $DOT_PROOF_EQUAL,%ecx
    jz .Lcollision
    movl $DOT_PLAN_REPLY_REPLAY,%eax
    ret
.Ldeny:
    testl $DOT_STATE_REQUEST,%esi
    jnz .Lsubmitted
    cmpl $DOT_STATE_DENIED_DRAFT,%esi
    je .Ldeny_replay
    movl $DOT_PLAN_DENY_CREATE,%eax
    ret
.Lread:
    testl $DOT_STATE_REQUEST,%esi
    jz .Lno_request
    cmpl $DOT_STATE_REPLIED,%esi
    je .Lread_replied
    movl $DOT_PLAN_READ_PENDING,%eax
    ret
.Lsubmit_create: movl $DOT_PLAN_SUBMIT_CREATE,%eax; ret
.Lsubmit_pending: movl $DOT_PLAN_SUBMIT_PENDING,%eax; ret
.Lreply_create: movl $DOT_PLAN_REPLY_CREATE,%eax; ret
.Ldeny_replay: movl $DOT_PLAN_DENY_REPLAY,%eax; ret
.Lread_replied: movl $DOT_PLAN_READ_REPLIED,%eax; ret
.Lshow_draft: movl $DOT_PLAN_SHOW_DRAFT,%eax; ret
.Lshow_denied: movl $DOT_PLAN_SHOW_DENIED,%eax; ret
.Lshow_replied: movl $DOT_PLAN_SHOW_REPLIED,%eax; ret
.Lfollow_wait: movl $DOT_PLAN_FOLLOW_WAIT,%eax; ret
.Linvalid: xorl %eax,%eax; ret
.Lconfirm: movl $DOT_REJECT_CONFIRM,%eax; ret
.Lbody: movl $DOT_REJECT_BODY,%eax; ret
.Lmatch: movl $DOT_REJECT_MATCH,%eax; ret
.Lrejected_denied: movl $DOT_REJECT_DENIED,%eax; ret
.Lsubmitted: movl $DOT_REJECT_SUBMITTED,%eax; ret
.Lno_request: movl $DOT_REJECT_NO_REQUEST,%eax; ret
.Lcollision: movl $DOT_REJECT_COLLISION,%eax; ret
.size dot_decide_v1,.-dot_decide_v1
.section .note.GNU-stack,"",@progbits
