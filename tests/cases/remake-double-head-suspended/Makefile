include generated.mk
ifeq ($(MAKE_RESTARTS),)
.SECONDEXPANSION:
READ = $(eval generated.mk: SNAP := $$(shell exit 19)$$@|$$<|$$(.SHELLSTATUS))
generated.mk peer &:: first ; @$(shell exit 7):
generated.mk:: $$(info prepared) child
	@printf 'SAVED := %s\n' '$(SNAP) vs $(.SHELLSTATUS)' > $@
first: ; @:
child: ; @$(eval other: PROBE := $$(READ)):
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
