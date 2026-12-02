.PHONY: inc.mk
after:
	@touch -d @1600000000 inc.mk parent && touch -d @1600000001 newer
	@$(eval -include inc.mk)$(file >>seen,opened=[$(MARK)]):
inc.mk: newer;@$(file >>seen,inc-recipe):
parent: inc.mk;@$(file >>seen,parent-recipe):
