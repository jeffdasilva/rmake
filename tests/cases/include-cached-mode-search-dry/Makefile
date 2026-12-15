ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 pkg/payload.mk; touch -d @1600000005 trigger)
endif
include driver.mk
-include payload.mk
$(info read rst=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
driver.mk: pkg/payload.mk
	@printf "driver\n" >> seen
pkg/payload.mk: trigger
	@printf 'recipe [%s]\n' '$@' >> seen; printf "VALUE := new\n" > pkg/payload.mk; touch -d @1600000007 pkg/payload.mk
endif
result:
	@printf 'goal [%s] rst=[%s]\n' '$(VALUE)' '$(MAKE_RESTARTS)' > goal.txt
