VPATH := cache
unused: cache/item.dat
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 first.in; touch -d @1590000000 second.in; touch -d @1520000000 result)
item.dat:: first.in
	@cp -p $< $@
item.dat:: second.in
	@cp -p $< $@
result: item.dat
	@cp -p $< $@
