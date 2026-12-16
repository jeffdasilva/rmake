include generated.mk
ifeq ($(MAKE_RESTARTS),)
owner: V := head
owner peer &:: first ; @$(shell exit 7):
owner:: child ; @printf 'SAVED := %s\n' '$(SNAP)' > payload
generated.mk: owner ; @cp payload $@
first: ; @:
child: ; @$(let V,masked,$(eval include adjust.mk)):
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
