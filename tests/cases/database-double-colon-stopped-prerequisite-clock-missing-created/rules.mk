seed := $(shell touch -d @1600000000 older)
all:: ; @printf 'head ran\000\377\n' > head-seen; printf 'new owner\n' > all; touch -d @1600000008 all
all:: missing
