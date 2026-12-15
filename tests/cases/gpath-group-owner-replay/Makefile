VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
result.mk:
	@printf 'MODE := ready\n' >$@
else
actor other &:
	@printf 'generated\n' >inputs/$@
endif
all: actor
	@printf 'restart=[%s] mode=[%s] input=[%s]\n' '$(MAKE_RESTARTS)' '$(MODE)' '$<'
