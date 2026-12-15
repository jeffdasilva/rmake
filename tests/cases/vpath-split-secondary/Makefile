VPATH := cache
.SECONDEXPANSION:
$(shell touch -d @1500000000 cache/item.dat; touch -d @1600000000 first.in; touch -d @1600000000 second.in; touch -d @1400000000 third.in; touch -d @1600000000 fourth.in)
item.dat:: first.in
	@$(info write=[$@] from=[$<])cp -p $< $@
item.dat:: second.in
	@$(info write=[$@] from=[$<])cp -p $< $@
item.dat:: third.in
	@$(info write=[$@] from=[$<])cp -p $< $@
item.dat:: $$(info secondary=[$$@]) fourth.in
	@$(info write=[$@] from=[$<])cp -p $< $@
result: item.dat
	@$(info parent=[$<] local=[$(file <item.dat)] searched=[$(file <cache/item.dat)])cp -p $< $@
