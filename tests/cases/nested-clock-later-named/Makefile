clocks := $(shell touch -d @1600000005 leaf && touch -d @1600000010 seed && touch -d @1600000020 out)
.SECONDARY: x y leaf
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
x y: leaf ; @echo middle=$@
leaf: seed ; @echo update=$@-$(scope)-$<
out: x ; @echo out
next: y ; @echo next
