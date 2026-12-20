seed := $(shell touch -d @1600000002 all)
all: node
node: ; @printf 'payload\000\377\n' > node; touch -d @1600000000 node; cp -p node bytes
