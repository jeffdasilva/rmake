VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
caller: X := owned
override undefine X
X := root
%.out: X := pattern
one.out peer.out &: ; @$(file >>trace,initial=[$(X)|$(origin X)]):
caller: ; @$(eval include edit.mk):
inspect:
	@$(eval one.out: READ := $$(file >capture,SAVED := [$$(X)|$$(origin X)])):
result.mk: scan one.out caller inspect
	@cat capture >$@
endif
all:
	@printf 'restart=[%s] saved=%s restored=[%s|%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)' '$(X)' '$(origin X)'
	@cat trace
