F = base-$(1)$(eval other: F := elsewhere)
build: F += here-$(1)
build: ; @$(info result=[$(call F,arg)]):
other: ; @$(info other=[$(F)]):
