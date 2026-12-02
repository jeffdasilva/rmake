VPATH := decoy
GPATH := decoy
.PHONY: inc.mk
after:
	@touch -d @1600000000.123456789 inc.mk && touch -d @1600000002.123456789 parent && touch -d @1600000008.123456789 decoy/inc.mk
	@$(eval -include inc.mk)$(file >>seen,opened=[$(MARK)])/bin/rm -f inc.mk
inc.mk:;@$(file >>seen,inc-recipe=[$@]):
parent: inc.mk;@$(file >>seen,parent-recipe=[$<]):
