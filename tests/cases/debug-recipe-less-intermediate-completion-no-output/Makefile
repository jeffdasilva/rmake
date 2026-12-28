seed := $(shell touch -d @1600000001 all; touch -d @1600000002 leaf)
.INTERMEDIATE: node
all: node
node: leaf ; @printf 'ran:%s\n' '$@' > bytes
