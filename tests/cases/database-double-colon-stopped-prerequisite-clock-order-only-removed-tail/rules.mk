seed := $(shell touch -d @1600000000 older; touch -d @1600000002 all)
all:: ; @printf 'head ran\000\377\n' > head-seen; rm -f all
all:: | missing ; @printf unexpected > tail-seen
all:: ; @printf unexpected > after-seen
