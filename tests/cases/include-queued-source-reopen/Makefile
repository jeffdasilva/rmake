include config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 input; touch -d @1520000000 seed; touch -d @1550000000 config.mk; touch -d @1540000000 recent; touch -d @1650000000 fresh)
$(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -r seed hint.mk)$(eval include hint.mk)
hint.mk:: input
	@$(info head=[$@] newer=[$?])cp -p fresh hint.mk
hint.mk:: recent
	@$(info tail=[$@] newer=[$?])echo tail > tail.log
config.mk: hint.mk
	@+$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
else
include hint.mk
endif
result:
	@+$(info final=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] disk=[$(file <hint.mk)])$(file >result,$(MODE) $(HINT)):
