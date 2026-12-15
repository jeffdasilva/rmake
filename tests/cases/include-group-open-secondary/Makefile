include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MODE),blue)
$(shell touch -d @1500000000 input; touch -d @1550000000 config.mk driver.mk peer.mk)
.PHONY: force
DISCOVER = $(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -d @1520000000 hint.mk)
.SECONDEXPANSION:
driver.mk: $$(DISCOVER) force
	@:
hint.mk peer.mk &: input
	@$(info refresh=[$@] newer=[$?])printf "HINT := refreshed\n" > hint.mk; touch -d @1650000000 hint.mk
config.mk: hint.mk
	@$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
endif
result:
	@$(info result=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] list=[$(MAKEFILE_LIST)])$(MAKE) -f child.mk CHOSEN=$(MODE) report
