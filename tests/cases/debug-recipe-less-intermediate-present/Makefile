seed := $(shell touch -d @1600000002 all; touch -d @1600000000 leaf; touch -d @1600000000 node)
.INTERMEDIATE: node
all: node
node: leaf ; @echo recipe ran; touch node
