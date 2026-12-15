include config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1550000000 config.mk peer.mk; touch -d @1540000000 recent; touch -d @1650000000 fresh)
$(eval -include hint.mk)
hint.mk peer.mk &: recent
	@$(info head=[$@] newer=[$?])cp -p fresh hint.mk
config.mk: peer.mk
	@+$(info update=[$@] newer=[$?])printf "MODE := green\n" > config.mk
else
-include hint.mk
endif
result:
	@+$(info final=[$(MAKE_RESTARTS)] mode=[$(MODE)] hint=[$(HINT)] disk=[$(file <hint.mk)])$(file >result,$(MODE) $(HINT)):
