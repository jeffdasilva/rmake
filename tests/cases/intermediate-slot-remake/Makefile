include generated.mk
ifeq ($(MAKE_RESTARTS),)
.SECONDEXPANSION:
topic.mid: < := named
%.out: first %.mid ; @:
%.mid: %.in $$(shell exit 7) ; @:
first: ; @$(eval topic.mid: OBS := $$(eval TRACE := $$@|$$<|$$*|$$(.SHELLSTATUS))):
topic.in: ; @:
generated.mk: topic.out ; @printf 'SAVED := %s\n' '$(TRACE)' > $@
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
