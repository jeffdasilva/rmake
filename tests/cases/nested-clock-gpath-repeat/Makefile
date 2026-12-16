clocks := $(shell mkdir -p src && touch -d @1600000015 src/leaf && touch -d @1600000010 seed && touch -d @1600000020 out && touch -d @1600000012 next)
VPATH := src
GPATH := src
.SECONDARY: x y leaf
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
x y: leaf ; @echo middle=$@
leaf: $$(info expanded=$$@-$$(scope)) seed ; @echo update=$@-$(scope)-$<
out: x ; @echo out
next: y ; @echo next
