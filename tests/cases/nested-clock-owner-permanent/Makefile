clocks := $(shell mkdir -p src && touch -d @1600000025 src/leaf && touch -d @1600000030 seed && touch -d @1600000020 out)
VPATH = src
GPATH = src
.SECONDARY: x y leaf
x: scope = X
y: scope = Y
out: x y ; @:
x y: leaf ; @:
leaf: seed ; @echo leaf=$@-$(scope)
