ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 sample.mk; touch -d @1600000000 payload.mk; touch -d @1600000000 tail.mk; touch -d @1600000005 trigger; touch -d @1600000000 peer.mk)
endif
include driver.mk sample.mk
-include payload.mk ./payload.mk
include tail.mk
$(info read rst=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
driver.mk: payload.mk
	@printf 'driver\n' >> seen
sample.mk: trigger
	@$(shell i=0; until test -f written; do i=$$((i + 1)); test "$$i" -lt 200 || break; sleep 0.02; done)$(file >>seen,sample=$(file <written)):
tail.mk: trigger
	@$(file >release,yes):
payload.mk: trigger
	@printf 'VALUE := new\n' > payload.mk; touch -d @1600000008 payload.mk; printf 'ready\n' > written.tmp; mv written.tmp written; i=0; until test -f release; do i=$$((i + 1)); test "$$i" -lt 200 || break; sleep 0.02; done; touch -d @1600000008 payload.mk; if test -f release; then echo released; else echo serial; fi >> seen
endif
result:
	@printf 'goal [%s] rst=[%s]\n' '$(VALUE)' '$(MAKE_RESTARTS)' > goal.txt
