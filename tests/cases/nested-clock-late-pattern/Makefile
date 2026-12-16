clocks := $(shell touch -d @1600000010 leaf && touch -d @1600000015 b && touch -d @1600000020 a)
.SECONDARY: middle leaf
a: middle
	@echo a
middle: leaf
	@echo middle
l%: trigger
	@echo ran > unexpected
writer:
	@echo ready > trigger
b: leaf writer
	@test ! -f unexpected && echo b
