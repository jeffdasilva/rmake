$(info reader restart=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)])
include generated.mk
ifeq ($(GEN),)
$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.PHONY: inc.mk
.SECONDEXPANSION:
generated.mk: $$(eval include inc.mk)$$(shell mv inc.mk saved.mk)$$(eval -include inc.mk)$$(shell mv saved.mk inc.mk)$$(eval include inc.mk) parent
	@printf 'GEN := ready\n' > $@
inc.mk:
	@printf 'owner [%s]\n' '$@'
parent: inc.mk
	@printf 'parent [%s]\n' '$<'
endif
.PHONY: all
all:
	@printf 'goal [%s] files=[%s]\n' '$(GEN)' '$(MAKEFILE_LIST)'
