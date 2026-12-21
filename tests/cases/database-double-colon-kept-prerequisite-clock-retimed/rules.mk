seed := $(shell printf old > all; touch -d @1600000002 all)
all:: ; @printf 'new owner\n' > all; touch -d @1600000008 all
all:: missing ; @printf unexpected > tail-seen
