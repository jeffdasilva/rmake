clocks := $(shell touch -d @1600000005 leaf && touch -d @1600000010 seed && touch -d @1600000020 out)
.SECONDARY: left right leaf
.SECONDEXPANSION:
out: left
	@$(file >>effects,out):
left: scope = left
right: scope = right
left right: leaf
	@$(file >>effects,$@):
leaf: $$(info read=$$(scope)) seed
	@$(file >>effects,leaf:$(scope)):
