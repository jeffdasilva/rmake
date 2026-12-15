caller: override X := local
caller:: ; @:
caller:: ; @$(eval %.next: X ?= $$(file >>seen,suffix)unused):
future.next:
	@$(info chosen=[$@|$(origin X)|$(flavor X)|$(X)]):
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p X=command caller future.next) && printf '%s\n' "$$report" | awk '/^# X [:=]|^chosen=/'
