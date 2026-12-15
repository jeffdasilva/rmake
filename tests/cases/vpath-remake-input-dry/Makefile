vpath %.dat cache
vpath %.in inputs
GPATH := cache
-include settings.mk
$(info read=[$(MAKE_RESTARTS)] value=[$(VALUE)] files=[$(MAKEFILE_LIST)])
ifeq ($(MAKE_RESTARTS),)
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 inputs/first.in; touch -d @1590000000 inputs/second.in; touch -d @1580000000 inputs/extra.in)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: extra.in
	@$(info third=[$@] first=[$<] changed=[$?])cp -p $< $@
settings.mk: item.dat
	@$(info write=[$@] input=[$<] changed=[$?])printf 'VALUE := %s via %s\n' '$(file <$<)' '$<' > $@
endif
result:
	@+$(info result=[$(VALUE)] restarts=[$(MAKE_RESTARTS)])$(file >report,$(VALUE) $(MAKE_RESTARTS)):
