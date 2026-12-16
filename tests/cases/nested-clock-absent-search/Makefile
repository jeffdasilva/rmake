paths := $(shell mkdir -p src)
VPATH := src
clocks := $(shell touch -d @1600000005 leaf && touch -d @1600000026 seed && touch -d @1600000020 first && touch -d @1600000017 next)
.INTERMEDIATE: common leaf
first next: common
	@echo build=$@
common: leaf
	@echo middle=$@
leaf: seed
	@echo leaf=$@
