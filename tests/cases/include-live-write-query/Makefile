ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 settings.mk)
endif
-include settings.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
.SECONDEXPANSION:
settings.mk: $$(eval MAKEFLAGS += -q) force
	+@printf 'MODE := generated\n' > settings.mk
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] mode=[$(MODE)])echo $(MODE) > result
