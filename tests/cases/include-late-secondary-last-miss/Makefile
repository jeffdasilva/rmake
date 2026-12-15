$(info reader restart=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.SECONDEXPANSION:
.PHONY: all
all: $$(eval include inc.mk)$$(shell mv inc.mk saved.mk)$$(eval -include inc.mk)$$(shell mv saved.mk inc.mk) parent
	@printf 'goal [%s] files=[%s]\n' '$(VALUE)' '$(MAKEFILE_LIST)'
inc.mk:
	@printf 'owner [%s]\n' '$@'
parent: inc.mk
	@printf 'parent [%s]\n' '$<'
