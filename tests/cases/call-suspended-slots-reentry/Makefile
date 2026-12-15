2 := global
read = $(1)-$(if $(2),inherited,masked)
set = $(eval bridge: STEP := $$(eval owner: SAVED := $$$$(call read,inner)))
owner: child ; @$(info owner=[$(SAVED)]):
child: ; @$(call set,a,b):
