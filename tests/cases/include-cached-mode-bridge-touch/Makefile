ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 payload.mk; touch -d @1600000005 trigger)
endif
include driver.mk
-include payload.mk
$(info read rst=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
driver.mk: bridge
	@printf "driver\n" >> seen; touch -d @1600000000 payload.mk
.PHONY: bridge
bridge: payload.mk
	@printf "bridge\n" >> seen
payload.mk: trigger
	@printf 'recipe [%s]\n' '$@' >> seen; printf "VALUE := new\n" > payload.mk; touch -d @1600000007 payload.mk
endif
result:
	@printf 'goal [%s] rst=[%s]\n' '$(VALUE)' '$(MAKE_RESTARTS)' > goal.txt
