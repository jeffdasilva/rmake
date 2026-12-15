F = base-$(1)$(eval build: F = $$(info new=[$$(1)])new-$$(1))
build: F += $(info original=[$(1)])old-$(1)
build: ; @$(info result=[$(call F,item)] raw=[$(value F)]):
