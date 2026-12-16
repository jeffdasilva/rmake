include generated.mk
ifeq ($(MAKE_RESTARTS),)
peer: V := sibling
generated.mk peer &:: first ; @$(shell exit 7):
generated.mk peer &:: child ; @printf 'SAVED := yes\n' > $@
first: ; @:
child: ; @$(eval peer: SNAP := $$(info peer=[$$@|$$<|$$(.SHELLSTATUS)|$$(V)])):
endif
all: ; @$(info restart=[$(MAKE_RESTARTS)] saved=[$(SAVED)]):
