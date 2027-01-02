#!/usr/bin/env python3
"""Prove actual adapter cannot publish around a refusing assembly decision.
The alternate ABI binary is test-only, never an installable client.
"""
import json,os,pathlib,subprocess,sys,tempfile
reference,refusing=map(lambda p:pathlib.Path(p).resolve(),sys.argv[1:])
with tempfile.TemporaryDirectory(prefix='dot-asm-gate-') as d:
    root=pathlib.Path(d);inbox=root/'inbox';body=b'synthetic exact reviewed body';reply=b'synthetic answer'
    env={'PATH':'/usr/bin:/bin','HOME':d,'XDG_STATE_HOME':d,'LC_ALL':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
    def call(bin,*args,data=b'',code=0):
        r=subprocess.run([str(bin),'--json','local','--inbox',str(inbox),*args],input=data,capture_output=True,env=env,cwd=root,timeout=8)
        assert r.returncode==code,(args,r.returncode,r.stderr[:300])
        return json.loads(r.stderr if code==1 else r.stdout)
    call(refusing,'init',code=1);assert not inbox.exists()
    call(reference,'init')
    call(refusing,'draft',data=body,code=1);assert not list(inbox.iterdir())
    rid=call(reference,'draft',data=body)['id']
    draft=inbox/(rid+'.draft.json');original=draft.read_bytes()
    call(refusing,'submit',rid,'--confirm',data=body,code=1)
    call(refusing,'deny',rid,code=1)
    assert set(p.name for p in inbox.iterdir())=={draft.name} and draft.read_bytes()==original
    digest=call(reference,'submit',rid,'--confirm',data=body)['request_digest']
    request=inbox/(rid+'.request.json');request_bytes=request.read_bytes()
    call(refusing,'read',rid,code=1)
    call(refusing,'reply',rid,'--request-digest',digest,'--confirm',data=reply,code=1)
    call(refusing,'show',rid,code=1);call(refusing,'follow',rid,'--seconds','0',code=1)
    assert set(p.name for p in inbox.iterdir())=={draft.name,request.name}
    assert draft.read_bytes()==original and request.read_bytes()==request_bytes
print('Refusing decision function prevents every actual local transition/receipt; no C fallback or publication.')
