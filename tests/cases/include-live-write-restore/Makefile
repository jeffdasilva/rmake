ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 settings.mk)
endif
include settings.mk other.mk settings.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
settings.mk: force
	+@$(eval MAKEFLAGS += -n)printf 'MODE := generated\n' > settings.mk
other.mk: force
	@touch -d @1550000000 settings.mk
endif
result:
	@$(info goal=[$(MAKE_RESTARTS)] mode=[$(MODE)])echo $(MODE) > result
