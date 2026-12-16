clocks := $(shell mkdir -p src && touch -d @1600000005 src/leaf && touch -d @1600000010 seed && touch -d @1600000020 first && touch -d @1600000008 second)
vpath %eaf src
.SECONDARY: left right leaf
left: scope = LEFT
right: scope = RIGHT
first: left left ; @:
second: right ; @:
left right: leaf ; @:
leaf: seed ; @$(info leaf=$@-$(scope)):
