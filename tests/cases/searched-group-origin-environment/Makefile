VPATH := inputs
inputs/scan:
include result.mk
ifeq ($(MAKE_RESTARTS),)
X := promote
caller: X := owned
override undefine X
X := root
%.out: X := pattern
one.out peer.out &: early caller late
	@printf 'SAVED := [%s][%s][%s][%s]\n' '$(X)' '$(origin X)' '$(flavor X)' "$${X-absent}" >capture
early late: ; @$(file >>trace,$@=[$(X)|$(origin X)]):
caller: ; @$(eval include edit.mk):
result.mk: scan one.out
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s restored=[%s|%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(X)' '$(origin X)'
	@cat trace
