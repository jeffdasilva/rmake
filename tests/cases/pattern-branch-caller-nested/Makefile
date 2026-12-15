X := file
REGISTER = $(eval %.next: X = $(1)-$$@)
caller: override X := local
caller:: ; @:
caller:: ;
caller:: ; @$(let label,example,$(call REGISTER,$(label))):
future.next:
	@$(info chosen=[$@|$(origin X)|$(flavor X)|$(X)]):
