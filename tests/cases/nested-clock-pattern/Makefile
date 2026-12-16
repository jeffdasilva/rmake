clocks := $(shell touch -d @1600000005 leaf && touch -d @1600000010 seed && touch -d @1600000020 out)
.SECONDARY:
out: left right
	@$(file >>effects,out):
left: scope = left
right: scope = right
left right: leaf
	@$(file >>effects,$@):
l%: seed
	@$(file >>effects,leaf:$(scope)):
