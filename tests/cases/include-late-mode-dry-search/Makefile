$(shell touch -d @1599999999 parent && touch -d @1600000000 inc.mk && touch -d @1600000000 pool/inc.mk)
VPATH := pool
GPATH := pool
.PHONY: inc.mk
.SECONDEXPANSION:
par%: $$(eval include inc.mk)$$(shell mv inc.mk before.mk) inc.mk
	@printf 'parent [%s] [%s] [%s]\n' '$@' '$<' '$?' > updated.txt
inc.mk:
	@printf 'source [%s]\n' '$@' > ran.txt
