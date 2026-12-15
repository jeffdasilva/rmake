VPATH := inc:inputs
GPATH := inc
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 inc/config.mk; touch -d @1550000000 inputs/config.in)
endif
-include config.mk
$(info read=[$(MAKE_RESTARTS)] mode=[$(MODE)] files=[$(MAKEFILE_LIST)])
config.mk:: config.in
	@$(info build=[$@] first=[$<] changed=[$?])printf kept > head
config.mk:: config.in
	@$(info tail=[$@])printf ran > tail
result: config.mk
	@+$(info result=[$<] changed=[$?] mode=[$(MODE)] disk=[$(file <inc/config.mk)] restarts=[$(MAKE_RESTARTS)])$(file >result,$(MODE) $<):
