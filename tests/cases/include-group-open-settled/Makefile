result: peer.mk .WAIT inspect .WAIT hint.mk
	@$(info result=[$?] list=[$(MAKEFILE_LIST)])echo done > result
.PHONY: force
peer.mk hint.mk &:: force
	@$(info update=[$@])echo update >> effects
inspect:
	@$(eval -include hint.mk)$(file >hint.mk,LOADED := yes):
