VPATH := cache:inputs
GPATH := cache
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 inputs/first.in; touch -d @1590000000 inputs/second.in; touch -d @1520000000 result; touch -d @1580000000 inputs/extra.in)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: extra.in
	@$(info third=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
