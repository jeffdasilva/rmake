seed := $(shell touch -d @1600000002 all; touch -d @1600000000 input; touch -d @1600000006 newer)
all:: input
all:: ; @printf 'ran\000\377\n' > seen
all:: newer
