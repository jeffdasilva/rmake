VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
result.mk:
	@printf 'MODE := ready\n' >$@
else
caller: X := owned
override undefine X
X := root
one.out: export X := local
.SECONDEXPANSION:
CHANGE = $(eval include edit.mk)
caller: $$(CHANGE)
	@:
one.out peer.out &: early caller late
	@printf 'SAVED := [%s][%s][%s][%s]\n' '$(X)' '$(origin X)' '$(flavor X)' "$${X-absent}" >capture
early late: ; @$(file >>trace,$@=[$(X)|$(origin X)]):
endif
all: scan one.out
	@printf 'restart=[%s] mode=[%s]\n' '$(MAKE_RESTARTS)' '$(MODE)'
	@cat capture trace
