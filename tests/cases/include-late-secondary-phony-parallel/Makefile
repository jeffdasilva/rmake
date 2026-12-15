$(info reader restart=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.PHONY: inc.mk
.SECONDEXPANSION:
.PHONY: all
all: $$(let FRAME,local,$$(eval include inc.mk)) parent
	@printf 'goal [%s] files=[%s]\n' '$(VALUE)' '$(MAKEFILE_LIST)'
inc.mk:
	@printf 'owner [%s]\n' '$@'
parent: inc.mk
	@printf 'parent [%s]\n' '$<'
