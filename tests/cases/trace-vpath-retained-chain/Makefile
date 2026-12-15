VPATH := cache
$(shell touch -d @1500000000 cache/item.dat; touch -d @1420000000 first.in; touch -d @1590000000 second.in; touch -d @1520000000 result; touch -d @1550000000 third.in)
item.dat:: first.in
	@cp -p $< $@
item.dat:: second.in
	@cp -p $< $@
item.dat:: third.in
	@cp -p $< $@
result: item.dat
	@cp -p $< $@
