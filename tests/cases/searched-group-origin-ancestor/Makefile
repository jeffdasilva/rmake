VPATH := inputs
inputs/scan:
include result.mk
ifeq ($(MAKE_RESTARTS),)
caller: X := owned
override undefine X
X := root
container: X := local
container sibling &: one.out
	@$(file >>trace,container=[$(X)|$(origin X)]):
one.out peer.out &: early caller late
	@printf 'SAVED := [%s][%s][%s][%s]\n' '$(X)' '$(origin X)' '$(flavor X)' "$${X-absent}" >capture
early late: ; @$(file >>trace,$@=[$(X)|$(origin X)]):
caller: ; @$(eval include edit.mk):
result.mk: scan container
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s restored=[%s|%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(X)' '$(origin X)'
	@cat trace
