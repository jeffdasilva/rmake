clocks := $(shell touch -d @1600000025 leaf && touch -d @1600000030 seed && touch -d @1600000020 out)
.SECONDARY: x y leaf
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
x y: leaf ; @echo middle=$@
l%: seed ; @echo update=$@-$(scope)-$<
out: x y ; @echo out
next: y ; @echo next
