VPATH := inc:src
$(shell touch -d @1500000000 inc/config.mk original; touch -d @1450000000 src/config.in; touch -d @1560000000 result)
include config.mk
inc/config.mk:: config.in
	@+$(info run=[$@] first=[$<])cp -p $< $@
inc/config.mk:: config.in
	@+$(info later=[$@])printf later > later
result: config.mk
	@+$(info rebuild=[$<] changed=[$?])$(file >result,rebuilt):
check: result
	@+$(info newer=[$(shell if test inc/config.mk -nt original; then echo yes; else echo no; fi)] disk=[$(file <inc/config.mk)] result=[$(file <result)]):
