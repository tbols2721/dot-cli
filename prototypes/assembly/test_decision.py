#!/usr/bin/env python3
"""Independent declarative truth table for the value-only decision ABI."""
import ctypes as c
import pathlib
import sys
import unittest

ACTIONS=range(8)
DRAFT,DENIED,REQUEST,REPLY=1,2,4,8
CONFIRM,BODY,MATCH,EQUAL=16,32,64,128
STATES={1,3,5,13}

def oracle(action,state,proof):
    if action not in ACTIONS or proof & ~255 or proof & 15 != state:
        return 0
    extra=proof & 240
    if action==0:
        return 1 if (state,extra)==(0,0) else 0
    if action==1:
        return {0:18,BODY:2}.get(extra,0) if state==0 else 0
    if state not in STATES:
        return 0
    if action in (2,5):
        allowed=CONFIRM|BODY|MATCH|(EQUAL if action==5 else 0)
        if extra & ~allowed or (extra&MATCH and not extra&BODY):
            return 0
        if extra&EQUAL and (state!=13 or not extra&MATCH):
            return 0
        if not extra&CONFIRM:return 17
        if not extra&BODY:return 18
        if action==2:
            if state==3:return 20
            if not extra&MATCH:return 19
            return {1:3,5:4,13:5}[state]
        if state not in (5,13) or not extra&MATCH:return 22
        return 10 if state==5 else (11 if extra&EQUAL else 23)
    if extra:return 0
    if action==3:return {1:6,3:7,5:21,13:21}[state]
    if action==4:return {1:22,3:22,5:8,13:9}[state]
    if action==6:return {1:12,3:13,5:14,13:15}[state]
    if action==7:return {1:12,3:13,5:16,13:15}[state]
    raise AssertionError("unreachable oracle")

class Exact(unittest.TestCase):
    def test_exhaustive(self):
        count=0
        for action in range(10):
            for state in range(16):
                for proof in range(256):
                    got=decide(action,state,proof)
                    self.assertEqual(got,oracle(action,state,proof),(action,state,proof))
                    count+=1
        self.assertEqual(count,40960)
    def test_unknown_u32(self):
        for action,state,proof in [(0xffffffff,1,1),(0,0xffffffff,0),(6,1,0x10001),(0,0,0x80000000),(7,5,0xffffffff),(0x10000,0,0)]:
            self.assertEqual(decide(action,state,proof),0)
    def test_explicit_boundaries(self):
        self.assertEqual(decide(2,1,1|BODY|MATCH),17)
        self.assertEqual(decide(2,1,1|CONFIRM|BODY),19)
        self.assertEqual(decide(2,1,1|CONFIRM|BODY|MATCH),3)
        self.assertEqual(decide(5,13,13|CONFIRM|BODY|MATCH),23)
        self.assertEqual(decide(5,13,13|CONFIRM|BODY|MATCH|EQUAL),11)
        self.assertEqual(decide(7,5,5),16)
        self.assertEqual(decide(6,5,5),14)
        self.assertEqual(decide(6,13,5),0)
        self.assertEqual(decide(6,7,7),0)

if __name__=='__main__':
    library=pathlib.Path(sys.argv.pop(1)).resolve()
    decide=c.CDLL(str(library)).dot_decide_v1
    decide.argtypes=[c.c_uint32,c.c_uint32,c.c_uint32]
    decide.restype=c.c_uint32
    unittest.main()
