CC ?= cc
ARCH := $(shell uname -m)
ifeq ($(ARCH),x86_64)
ASM := decision_x86_64.S
else ifeq ($(ARCH),aarch64)
ASM := decision_aarch64.S
else
$(error unsupported native architecture $(ARCH))
endif
CPPFLAGS ?= $(shell pkg-config --cflags jansson openssl)
CFLAGS ?= -std=c17 -O2 -g -Wall -Wextra -Wpedantic -Werror -Wformat=2 -Wconversion -Wshadow -fstack-protector-strong -D_FORTIFY_SOURCE=3 -fPIE
LDFLAGS ?= -pie -Wl,-z,relro,-z,now,-z,noexecstack
LDLIBS ?= $(shell pkg-config --libs jansson openssl)
all: dot-cli-asm decision-test.so
dot-cli-asm: adapter.c decision.h $(ASM)
	$(CC) $(CPPFLAGS) $(CFLAGS) adapter.c $(ASM) $(LDFLAGS) $(LDLIBS) -o $@
decision-test.so: decision.h $(ASM)
	$(CC) -fPIC -shared -Wl,-z,relro,-z,now,-z,noexecstack $(ASM) -o $@
reject-probe: adapter.c decision.h reject_probe.c
	$(CC) $(CPPFLAGS) $(CFLAGS) adapter.c reject_probe.c $(LDFLAGS) $(LDLIBS) -o $@
test: decision-test.so
	python3 -B test_decision.py ./decision-test.so -v
.PHONY: all test
