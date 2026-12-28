seed := $(shell touch -d @1600000002 all; touch -d @1600000000 input leaf)
.SECONDARY: input
all:: input
all:: ; @printf 'ran\000\377\n' > seen
input: leaf ; @printf rewritten > input; touch -d @1600000000 input
