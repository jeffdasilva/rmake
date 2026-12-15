VPATH := inputs
GPATH := inputs
include result.mk
ifeq ($(MAKE_RESTARTS),)
actor other &:
	@printf 'generated\n' >inputs/$@
result.mk: actor
	@printf 'SAVED := %s\n' '$<' >$@
endif
all:
	@printf 'restart=[%s] saved=[%s]\n' '$(MAKE_RESTARTS)' '$(SAVED)'
