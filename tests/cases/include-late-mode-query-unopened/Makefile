$(shell touch -d @1600000001 parent && touch -d @1600000000 inc.mk)
.PHONY: inc.mk
.SECONDEXPANSION:
parent: $$(info unopened) inc.mk
	@printf 'parent [%s] [%s] [%s]\n' '$@' '$<' '$?' > updated.txt
inc.mk:
	@printf 'source [%s]\n' '$@' > ran.txt
