#include "decision_abi.h"
#include <assert.h>
#include <stddef.h>
#include <stdio.h>

static uint32_t called, plan, received[3];

static uint32_t fake(uint32_t a, uint32_t s, uint32_t p)
{
    called++;
    received[0] = a;
    received[1] = s;
    received[2] = p;
    return plan;
}

int main(void)
{
    const uint32_t cases[][4] = {
        {DB_ACT_DRAFT, 0, DB_BODY, DB_DRAFT},
        {DB_ACT_SUBMIT, DB_HAS_DRAFT, DB_HAS_DRAFT|DB_BODY|DB_MATCH|DB_CONFIRM, DB_SUBMIT},
        {DB_ACT_DENY, DB_HAS_DRAFT, DB_HAS_DRAFT, DB_DENY},
        {DB_ACT_REPLY, DB_HAS_DRAFT|DB_HAS_REQUEST,
         DB_HAS_DRAFT|DB_HAS_REQUEST|DB_BODY|DB_MATCH|DB_CONFIRM, DB_REPLY}
    };
    unsigned accepted = 0, refused = 0;
    for(uint32_t a=0;a<8;a++)
        for(uint32_t s=0;s<32;s++)
            for(uint32_t p=0;p<512;p++) {
                uint32_t expected=DB_REJECT;
                for(size_t i=0;i<sizeof cases/sizeof cases[0];i++)
                    if(a==cases[i][0] && s==cases[i][1] && p==cases[i][2])
                        expected=cases[i][3];
                for(uint32_t output=0;output<8;output++) {
                    called=0; plan=output;
                    uint32_t result=db_probe_v1(fake,a,s,p);
                    assert(result==(expected==output?expected:DB_REJECT));
                    assert(called==(expected!=DB_REJECT));
                    if(called) assert(received[0]==a && received[1]==s && received[2]==p);
                    if(result) accepted++; else refused++;
                }
            }
    assert(db_probe_v1(NULL, DB_ACT_DRAFT, 0, DB_BODY)==DB_REJECT);
    assert(db_probe_v1(fake, UINT32_MAX, 0, DB_BODY)==DB_REJECT);
    assert(db_probe_v1(fake, DB_ACT_DRAFT, UINT32_MAX, DB_BODY)==DB_REJECT);
    assert(db_probe_v1(fake, DB_ACT_DRAFT, 0, UINT32_MAX)==DB_REJECT);
    plan=UINT32_MAX;
    assert(db_probe_v1(fake, DB_ACT_DRAFT, 0, DB_BODY)==DB_REJECT);
    assert(accepted==4);
    printf("C-only synthetic value gate: %u accepted, %u refused finite triples/plans; 5 explicit invalid cases. No filesystem or Blood compiler.\n",accepted,refused);
    return 0;
}
