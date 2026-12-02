$(shell python3 setup.py)
$(info read=[$(MAKEFLAGS)] m=[$(MFLAGS)])
.PHONY: seed
seed: ; @$(eval MAKEFLAGS += --always-make)$(info recipe=[$(MAKEFLAGS)] m=[$(MFLAGS)]):
steady: older newer ; @$(info newer=[$?]):
