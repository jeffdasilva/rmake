seed := $(shell touch -d @1600000001 all; touch -d @1600000002 leaf)
.SECONDARY: node
all: node
node: leaf ; @printf 'payload\000\377\n' > node; touch -d @1600000001 node; cp -p node bytes
