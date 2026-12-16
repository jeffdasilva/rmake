include generated.mk
ifeq ($(MAKE_RESTARTS),)
generated.mk:: first ; @$(shell exit 7):
generated.mk:: child ; @cp payload $@
first: ; @:
child: export CAP = $(eval generated.mk: SNAP := $$@|$$<|$$(.SHELLSTATUS))[$(SNAP)]
child: ; @printf 'SAVED := %s\n' "$$CAP" > payload
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
