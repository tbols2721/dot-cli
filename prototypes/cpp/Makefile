CXX ?= c++
CPPFLAGS ?= $(shell pkg-config --cflags jansson openssl)
CXXFLAGS ?= -std=c++20 -O2 -g -Wall -Wextra -Wpedantic -Werror -Wformat=2 -Wconversion -Wshadow -fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=3 -fPIE
LDFLAGS ?= -pie -Wl,-z,relro,-z,now,-z,noexecstack
LDLIBS ?= $(shell pkg-config --libs jansson openssl)
all: dot-cli-cpp
dot-cli-cpp: dot_local.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $< $(LDFLAGS) $(LDLIBS) -o $@
.PHONY: all
