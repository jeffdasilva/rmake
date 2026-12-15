VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
scan: X := owned
override undefine X
X := root
one.out: X := local
.PHONY: force
force: ; @:
one.out peer.out &: early scan late
	@printf 'SAVED := [%s][%s][%s][%s]\n' '$(X)' '$(origin X)' '$(flavor X)' "$${X-absent}" >capture
early late: ; @$(file >>trace,$@=[$(X)|$(origin X)]):
scan: force ; @$(eval include edit.mk):
result.mk: one.out
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s restored=[%s|%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(X)' '$(origin X)'
	@cat trace
