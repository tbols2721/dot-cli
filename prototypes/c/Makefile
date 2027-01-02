CC ?= cc
CPPFLAGS ?= $(shell pkg-config --cflags jansson openssl)
CFLAGS ?= -std=c17 -O2 -g -Wall -Wextra -Wpedantic -Werror -Wformat=2 -Wconversion -Wshadow -fstack-protector-strong -fstack-clash-protection -fno-common -D_FORTIFY_SOURCE=3 -fPIE
LDFLAGS ?= -pie -Wl,-z,relro,-z,now,-z,noexecstack
LDLIBS ?= $(shell pkg-config --libs jansson openssl)
all: dot-cli-c
dot-cli-c: dot_local.c dot_mail_prepare.inc dot_mail_sent.inc dot_mail_reply.inc
	$(CC) $(CPPFLAGS) $(CFLAGS) $< $(LDFLAGS) $(LDLIBS) -o $@
.PHONY: all
