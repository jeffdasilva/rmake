VPATH := cache:inputs
GPATH := cache
include settings.mk
$(info read=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 inputs/first.in; touch -d @1530000000 inputs/second.in; touch -d @1540000000 settings.mk)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
settings.mk: item.dat
	@$(info write=[$@] input=[$<] changed=[$?])printf 'VALUE := %s via %s\n' '$(file <$<)' '$<' > $@
endif
result:
	@+$(info result=[$(VALUE)] restarts=[$(MAKE_RESTARTS)])$(file >report,$(VALUE) $(MAKE_RESTARTS)):
	@$(MAKE) --no-print-directory -f Reader.mk read
