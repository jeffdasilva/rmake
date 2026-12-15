include outer.mk
$(info read rst=[$(MAKE_RESTARTS)] files=[$(MAKEFILE_LIST)] seed=[$(SEED)] flags=[$(firstword $(MAKEFLAGS))])
ifeq ($(MAKE_RESTARTS),)
cfg/sub/gen.mk: held | release
	@$(info remake [$@] observed=[$(file <observed)])printf 'SEED := rebuilt\n' > $@; printf 'refresh [%s] flags=[%s]\n' '$@' '$(firstword $(MAKEFLAGS))' > refresh.txt
.PHONY: held release
held:
	@printf 'started\n' > started; attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || break; sleep 0.02; done; if test -f ready; then echo parallel; else echo serial; fi > observed
release:
	@attempt=0; until test -f started; do attempt=$$((attempt + 1)); test "$$attempt" -lt 200 || exit 1; sleep 0.02; done; printf 'ready\n' > ready
endif
.PHONY: out/result
out/result:
	@printf 'goal [%s] rst=[%s] flags=[%s]\n' '$@' '$(MAKE_RESTARTS)' '$(firstword $(MAKEFLAGS))' > goal.txt
