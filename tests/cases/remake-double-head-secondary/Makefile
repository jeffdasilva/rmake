include generated.mk
ifeq ($(MAKE_RESTARTS),)
.SECONDEXPANSION:
READ = $(eval generated.mk: SNAP := $$@|$$<|$$(.SHELLSTATUS))
generated.mk:: first ; @$(shell exit 7):
generated.mk:: $$(shell exit 13) $$(READ) second
	@printf 'SAVED := %s\n' '$(SNAP) vs $@|$<|$(.SHELLSTATUS)' > $@
first second: ; @:
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
