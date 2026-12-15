VPATH := cache:inputs
GPATH := cache
$(shell touch -d @1500000000 cache/item.dat; touch -d @1420000000 inputs/first.in; touch -d @1560000000 inputs/second.in; touch -d @1520000000 result)
order:
	@+touch -d @1640000000 cache/item.dat
item.dat:: first.in | order
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
