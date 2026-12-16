include generated.mk
ifeq ($(MAKE_RESTARTS),)
generated.mk:: first | stamp ; @$(shell exit 7):
generated.mk:: second
	@$(eval generated.mk: SNAP := $$@|$$<|$$^|$$||$$(.SHELLSTATUS))printf 'SAVED := %s\n' '$(SNAP)' > $@
first second stamp: ; @:
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
