include driver.mk config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 input; touch -d @1520000000 seed; touch -d @1550000000 config.mk driver.mk peer.mk; touch -d @1650000000 fresh)
.PHONY: force
driver.mk: force
	@$(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -r seed hint.mk)$(eval include hint.mk):
hint.mk peer.mk &:: input
	@$(info head=[$@] newer=[$?])cp -p fresh hint.mk
hint.mk peer.mk &:: input
	@$(info tail=[$@] newer=[$?])echo tail > tail.log
config.mk: hint.mk
	@+$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
else
include hint.mk
endif
result:
	@+$(info final=[$(file <config.mk)] restarts=[$(MAKE_RESTARTS)] loaded=[$(MODE)] hint=[$(HINT)] marker=[$(wildcard written)]):
