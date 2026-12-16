include topic.mk
ifeq ($(MAKE_RESTARTS),)
.SECONDEXPANSION:
EDIT = $(eval topic.mk: * += $$(eval TRACE := $$@|$$<|$$*)tail)
BRIDGE = $(eval bridge: INNER := $$(EDIT))
%.mk %.peer &: %.in $$(BRIDGE)
	@printf 'SAVED := %s\n' '$(TRACE)' > $@ && : > topic.peer
topic.in: ; @:
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
