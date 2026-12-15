include cfg/gen.mk
$(info read rst=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)] seed=[$(SEED)])
.PHONY: force
cfg/gen.mk: force
	@printf 'SEED := refreshed\n' > $@
