clocks := $(shell touch -d @1600000005 leaf && touch -d @1600000030 seed && touch -d @1600000020 out)
.SECONDARY: left right leaf
out: left right
	@$(file >>effects,out):
left: scope = left
right: scope = right
left right: leaf
	@$(file >>effects,$@):
leaf: seed
	@$(file >>effects,leaf:$(scope)):
