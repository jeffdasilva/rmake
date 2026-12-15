VPATH := cache:inputs
$(shell touch -d @1500000000 cache/item.dat; touch -d @1420000000 inputs/first.in; touch -d @1430000000 inputs/second.in; touch -d @1520000000 result)
order:
	@+touch -d @1640000000 cache/item.dat
item.dat:: first.in | order
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
$(shell touch -d @1600000000 reference)
observe: result
	@+$(info newer=[$(shell if test cache/item.dat -nt reference; then echo yes; else echo no; fi)] value=[$(file <result)]):
