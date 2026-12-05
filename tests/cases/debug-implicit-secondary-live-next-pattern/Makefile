Makefile: ;
.SECONDEXPANSION:
ENABLE = $(eval MAKEFLAGS += --debug=i)
%.out: $$(ENABLE) missing.in ; @$(file >$@,first-rule):
x.%: fixed.in ; @$(file >$@,$<|$^|$*):
