VPATH := cache:inputs
GPATH := cache
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 inputs/first.in; touch -d @1430000000 inputs/second.in; touch -d @1400000000 result)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp $< $@; touch -d @1410000000 $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
