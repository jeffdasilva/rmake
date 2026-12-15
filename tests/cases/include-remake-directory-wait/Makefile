include cfg/gen.mk
$(info read rst=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)] seed=[$(SEED)] flags=[$(firstword $(MAKEFLAGS))])
ifeq ($(MAKE_RESTARTS),)
cfg/gen.mk: held .WAIT release
	@$(info remake [$@] observed=[$(file <observed)])printf 'SEED := rebuilt\n' > $@; printf 'refresh [%s] flags=[%s]\n' '$@' '$(firstword $(MAKEFLAGS))' > refresh.txt
.PHONY: held release
held:
	@printf 'finished\n' > done
release:
	@$(file >observed,$(file <done)):
endif
.PHONY: out/result
out/result:
	@printf 'goal [%s] rst=[%s] flags=[%s]\n' '$@' '$(MAKE_RESTARTS)' '$(firstword $(MAKEFLAGS))' > goal.txt
