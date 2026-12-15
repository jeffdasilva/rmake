item.dat: LABEL := local
VPATH := cache:inputs
$(shell touch -d @1500000000 cache/item.dat; touch -d @1420000000 inputs/first.in; touch -d @1590000000 inputs/second.in; touch -d @1520000000 result)
item.dat:: first.in
	@$(info head=[$@] first=[$<] changed=[$?])cp -p $< $@
item.dat:: second.in
	@$(info inherited=[$(LABEL)] dir=[$(@D)] file=[$(@F)])$(info tail=[$@] first=[$<] changed=[$?])cp -p $< $@
result: item.dat
	@+$(info result=[$<] changed=[$?] disk=[$(file <$<)])$(file >result,$(file <$<) via $<):
