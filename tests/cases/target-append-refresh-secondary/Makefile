.SECONDEXPANSION:
fn := F
F = base-$(1)$(eval build: F = next-$$(1))
build: F += old-$(1)
build: $$(info result=[$$(let arg,item,$$(call $$(fn),$$(arg)))])
	@$(info stored=[$(value F)]):
