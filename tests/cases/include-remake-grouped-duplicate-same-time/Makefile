ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1599999999 driver.mk; touch -d @1600000000 payload.mk; touch -d @1600000000 peer.mk)
endif
include driver.mk
-include payload.mk ./payload.mk
$(info read rst=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
driver.mk: payload.mk
	@printf "driver\n" >> seen
.PHONY: left right
left:
	@printf "left\n" >> seen
right:
	@printf "right\n" >> seen
payload.mk peer.mk &: left .WAIT right
	@printf 'recipe [%s]\n' '$@' >> seen; printf "VALUE := new\n" > payload.mk; touch -d @1600000000 payload.mk
endif
result:
	@printf 'goal [%s] rst=[%s]\n' '$(VALUE)' '$(MAKE_RESTARTS)' > goal.txt
