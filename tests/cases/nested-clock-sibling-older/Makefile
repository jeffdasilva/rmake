clocks := $(shell mkdir -p src && touch -d @1600000010 h && touch -d @1600000005 seed && touch -d @1600000020 a && touch -d @1600000015 b && touch -d @1600000035 replacement)
vpath %.c src
.SECONDARY: stage-a stage-b h
stage-a stage-b: h ; @echo stage=$@
a: stage-a ; @echo a
b: stage-b ; @echo b
h: seed ; @echo h
writer: ; @touch -d @1600000001 h
