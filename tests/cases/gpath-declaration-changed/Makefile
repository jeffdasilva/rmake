vpath %.dat cache
vpath %.in inputs
GPATH := cache
$(shell touch -d @1500000000 cache/item.dat; touch -d @1560000000 inputs/first.in; touch -d @1530000000 inputs/second.in; touch -d @1400000000 result; touch -d @1590000000 inputs/late.in)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in late.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
