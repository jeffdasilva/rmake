$(shell touch -d @1500000000 input; touch -d @1520000000 seed; touch -d @1550000000 peer.mk; touch -d @1650000000 fresh)
discover:
	@+$(eval -include hint.mk)$(file >hint.mk,HINT := seed)$(shell touch -r seed hint.mk)$(eval include hint.mk):
hint.mk peer.mk &:: input
	@+$(info head=[$@] newer=[$?])cp -p fresh hint.mk
hint.mk peer.mk &:: input
	@$(info tail=[$@] newer=[$?])echo tail > tail.log
result: discover .WAIT peer.mk
	@+$(info actual=[$(file <hint.mk)] touched=[$(shell for name in hint.mk peer.mk; do if test "$$name" -nt fresh; then echo "$$name"; fi; done)])$(file >result,$(file <hint.mk)):
