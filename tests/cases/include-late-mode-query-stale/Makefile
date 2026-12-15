$(shell touch -d @1599999999 parent && touch -d @1600000000 inc.mk)
.PHONY: inc.mk
.SECONDEXPANSION:
parent: $$(let FRAME,on,$$(eval include nested.mk)) inc.mk
	@printf 'parent [%s] [%s] [%s]\n' '$@' '$<' '$?' > updated.txt
inc.mk:
	@printf 'source [%s]\n' '$@' > ran.txt
