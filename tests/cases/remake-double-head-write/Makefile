include generated.mk
ifeq ($(MAKE_RESTARTS),)
.SECONDEXPANSION:
generated.mk:: first ; @$(shell exit 7):
generated.mk peer &:: $$(shell exit 13) child
	@printf 'SAVED := %s\n' '$(SNAP) vs $(.SHELLSTATUS)' > $@
first: ; @:
child: ; @$(eval generated.mk: SNAP := $$(shell exit 19)$$@|$$<|$$(.SHELLSTATUS)):
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
