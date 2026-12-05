Makefile: ;
.SECONDEXPANSION:
ENABLE_IMPLICIT = $(eval MAKEFLAGS += --debug=i)
%.out: $$(ENABLE_IMPLICIT) %.in ; @$(file >$@,$<|$^|$*):
